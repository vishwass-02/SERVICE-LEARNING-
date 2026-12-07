from datetime import datetime, timedelta, timezone
import logging
from typing import Annotated
import uuid
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile
from psycopg.types.json import Jsonb

from app.auth import CurrentUser, CurrentUserDep
from app.config import get_settings
from app.database.db import user_tx
from app.errors import ApiError, not_found
from app.inference.classifier import get_classifier
from app.inference.segmenter import band_for, get_segmenter, overlay_jpeg
from app.schemas.models import CropId, FeedbackIn, Scan
from app.services.images import clean_image
from app.services.storage import storage

router = APIRouter(prefix="/api", tags=["scans"])
log = logging.getLogger("plant_health.scans")

SCAN_SELECT = """select s.id::text, s.crop_id, s.plant_id::text, s.thumb_path, s.status::text, s.top_disease_id,
                        s.top_confidence::float, s.predictions, m.name as model_version, s.is_demo, s.captured_at, s.user_feedback,
                        s.severity_pct::float, s.severity_band, s.severity_provisional, s.overlay_path, sm.name as severity_model,
                        sm.is_demo as severity_is_demo
                 from scans s left join model_versions m on m.id = s.model_version_id
                 left join model_versions sm on sm.id = s.severity_model_version_id"""


def to_scan(r: dict) -> Scan:
    return Scan(
        id=r["id"], crop_id=r["crop_id"], plant_id=r["plant_id"],
        thumb=storage().signed_url(r["thumb_path"]) if r["thumb_path"] else None,
        status=r["status"], top_disease_id=r["top_disease_id"], top_confidence=r["top_confidence"],
        predictions=r["predictions"] or [], model_version=r["model_version"], is_demo=r["is_demo"],
        captured_at=r["captured_at"], feedback=r["user_feedback"],
        severity_pct=r["severity_pct"], severity_band=r["severity_band"],
        severity_provisional=r["severity_provisional"], severity_model=r["severity_model"],
        severity_is_demo=r["severity_is_demo"],
        overlay=storage().signed_url(r["overlay_path"]) if r["overlay_path"] else None,
    )


@router.post("/predict", response_model=Scan, status_code=201)
def predict(
    image: Annotated[UploadFile, File(description="Leaf photo (JPEG/PNG/WebP)")],
    crop_id: Annotated[CropId, Form()],
    plant_id: Annotated[UUID | None, Form()] = None,
    captured_at: Annotated[datetime | None, Form(description="When the photo was taken (offline queue)")] = None,
    client_id: Annotated[str | None, Form(max_length=64, description="Idempotency key for retried uploads")] = None,
    user: CurrentUser = CurrentUserDep,
):
    s = get_settings()
    now = datetime.now(timezone.utc)
    if captured_at is not None:
        if captured_at.tzinfo is None:
            captured_at = captured_at.replace(tzinfo=timezone.utc)
        if captured_at > now + timedelta(minutes=5) or captured_at < now - timedelta(days=30):
            raise ApiError(400, "CAPTURED_AT_INVALID", "captured_at must be within the last 30 days")

    with user_tx(user.id) as c:
        # Idempotency: an offline scan retried after a dropped connection must not be stored twice.
        if client_id:
            existing = c.execute(SCAN_SELECT + " where s.client_id = %s", (client_id,)).fetchone()
            if existing:
                return to_scan(existing)

        recent = c.execute("select count(*) as n from scans where created_at > now() - interval '1 hour'").fetchone()["n"]
        if recent >= s.predict_rate_per_hour:
            raise ApiError(429, "RATE_LIMITED", f"Limit of {s.predict_rate_per_hour} scans per hour reached. Try again later.")

        if plant_id is not None:
            plant = c.execute("select crop_id from plants where id = %s", (str(plant_id),)).fetchone()
            if not plant:
                raise ApiError(400, "PLANT_NOT_FOUND", "Plant not found")
            if plant["crop_id"] != crop_id:
                raise ApiError(400, "CROP_MISMATCH", "Selected crop does not match this plant")

        model = c.execute("""select id, name, artifact_path, confidence_threshold::float as thr
                             from model_versions where is_active and kind = 'classifier'""").fetchone()
        if not model:
            raise ApiError(503, "NO_ACTIVE_MODEL", "No model is active")
        class_ids = [r["id"] for r in c.execute("select id from diseases where crop_id = %s order by id", (crop_id,)).fetchall()]
        seg_model = c.execute("select id, name, artifact_path from model_versions where is_active and kind = 'segmenter'").fetchone()

    img = clean_image(image.file.read(s.max_upload_bytes + 1))
    try:
        clf = get_classifier(model)
        preds = clf.predict(img.image, class_ids)
    except Exception as e:                           # missing/corrupt model file, runtime not installed, …
        log.exception("inference failed for model %s", model["name"])
        raise ApiError(503, "MODEL_UNAVAILABLE", "The disease model is not available right now. Try again later.") from e
    top = preds[0]
    uncertain = top.p < model["thr"]                  # FR-11: no disease name when unsure

    scan_id = str(uuid.uuid4())
    image_path, thumb_path = f"{user.id}/{scan_id}.jpg", f"{user.id}/{scan_id}_t.jpg"
    st = storage()
    st.put(image_path, img.jpeg, "image/jpeg")
    st.put(thumb_path, img.thumb, "image/jpeg")

    # Severity (Phase 6): only for a confidently named disease, and never allowed to break the scan.
    sev_pct = sev_band = sev_prov = overlay_path = sev_model_id = None
    if seg_model and not uncertain:
        with user_tx(user.id) as c:
            d = c.execute("select is_healthy, severity_bands from diseases where id = %s", (top.disease_id,)).fetchone()
        if d and not d["is_healthy"]:
            try:
                res = get_segmenter(seg_model).segment(img.image)
                sev_model_id = seg_model["id"]
                if res.pct is not None:
                    sev_pct = res.pct
                    sev_band, sev_prov = band_for(res.pct, d["severity_bands"])
                    overlay_path = f"{user.id}/{scan_id}_sev.jpg"
                    st.put(overlay_path, overlay_jpeg(img.image, res.mask), "image/jpeg")
            except Exception:
                log.exception("severity failed for model %s", seg_model["name"])
                sev_model_id = None

    with user_tx(user.id) as c:
        c.execute(
            """insert into scans (id, owner_id, plant_id, crop_id, image_path, thumb_path, status, model_version_id,
                   top_disease_id, top_confidence, predictions, is_demo, captured_at, client_id,
                   severity_pct, severity_band, severity_provisional, overlay_path, severity_model_version_id)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (scan_id, user.id, str(plant_id) if plant_id else None, crop_id, image_path, thumb_path,
             "uncertain" if uncertain else "completed", model["id"], None if uncertain else top.disease_id, top.p,
             Jsonb([{"disease_id": p.disease_id, "p": p.p} for p in preds]), clf.is_demo, captured_at or now, client_id,
             sev_pct, sev_band, sev_prov, overlay_path, sev_model_id),
        )
        if plant_id is not None:
            c.execute("insert into plant_health_logs (plant_id, scan_id, kind) values (%s,%s,'scan')", (str(plant_id), scan_id))
        row = c.execute(SCAN_SELECT + " where s.id = %s", (scan_id,)).fetchone()
    return to_scan(row)


@router.get("/scans", response_model=list[Scan])
def list_scans(limit: int = 50, before: datetime | None = None, plant_id: UUID | None = None, user: CurrentUser = CurrentUserDep):
    limit = max(1, min(limit, 100))
    where, args = ["true"], []
    if before:
        where.append("s.captured_at < %s"); args.append(before)
    if plant_id:
        where.append("s.plant_id = %s"); args.append(str(plant_id))
    with user_tx(user.id) as c:
        rows = c.execute(SCAN_SELECT + f" where {' and '.join(where)} order by s.captured_at desc limit %s", (*args, limit)).fetchall()
    return [to_scan(r) for r in rows]


@router.get("/scans/{scan_id}", response_model=Scan)
def get_scan(scan_id: UUID, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        r = c.execute(SCAN_SELECT + " where s.id = %s", (str(scan_id),)).fetchone()
    if not r:
        raise not_found("Scan")
    return to_scan(r)


@router.post("/scans/{scan_id}/feedback", status_code=204)
def scan_feedback(scan_id: UUID, body: FeedbackIn, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        r = c.execute("update scans set user_feedback = %s where id = %s returning id", (body.feedback, str(scan_id))).fetchone()
    if not r:
        raise not_found("Scan")
