"""Model information and admin model management (SRS FR-37: activate / roll back)."""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from PIL import Image

from app.config import get_settings
from app.inference.tflite_classifier import ModelLoadError, load_metadata

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import service_tx, user_tx
from app.errors import ApiError, not_found
from app.inference.classifier import get_classifier
from app.inference.register_model import activate_model, deactivate_kind
from app.inference.segmenter import get_segmenter

router = APIRouter(prefix="/api", tags=["models"])

PUBLIC_COLS = """name, kind, is_demo, confidence_threshold::float as confidence_threshold, temperature::float as temperature,
                 input_size, metrics, created_at, activated_at"""
CLASSIFIER_METRICS = ("controlled_macro_f1", "field_macro_f1", "unsupported_rejected", "ece_val")
SEGMENTER_METRICS = ("lesion_iou", "mean_iou", "severity_mae_pts")


def _public(m: dict | None, keys: tuple[str, ...]) -> dict | None:
    if not m:
        return None
    metrics = m.pop("metrics") or {}
    m["metrics"] = {k: metrics.get(k) for k in keys}
    return m


@router.get("/model")
def active_model(user: CurrentUser = CurrentUserDep):
    """Active disease classifier, plus the active severity model (or null)."""
    with user_tx(user.id) as c:
        clf = c.execute(f"select {PUBLIC_COLS} from model_versions where is_active and kind = 'classifier'").fetchone()
        seg = c.execute(f"select {PUBLIC_COLS} from model_versions where is_active and kind = 'segmenter'").fetchone()
    if not clf:
        raise not_found("Active model")
    out = _public(clf, CLASSIFIER_METRICS)
    out["severity_model"] = _public(seg, SEGMENTER_METRICS)
    return out


ONDEVICE_FILE = "model_fp16.tflite"
ONDEVICE_META_KEYS = ("name", "classes", "input", "output", "temperature", "confidence_threshold",
                      "restrict_to_selected_crop", "is_demo", "class_map_hash")


def _active_classifier_dir(c) -> tuple[dict, Path]:
    row = c.execute("select name, artifact_path from model_versions where is_active and kind = 'classifier'").fetchone()
    if not row or not row["artifact_path"]:
        raise not_found("On-device model")      # the built-in demo classifier has no file to download
    d = (get_settings().models_dir / row["artifact_path"]).resolve()
    if not (d / ONDEVICE_FILE).is_file():
        raise not_found("On-device model")
    return row, d


@router.get("/model/ondevice")
def ondevice_manifest(user: CurrentUser = CurrentUserDep):
    """What the phone needs to run the active classifier offline (Phase 9, FR-15): the same .tflite file the
    server runs, its checksum, and the metadata that controls preprocessing, calibration and the 'Not sure' rule."""
    with user_tx(user.id) as c:
        row, d = _active_classifier_dir(c)
    try:
        meta = load_metadata(d)
    except ModelLoadError as e:
        raise ApiError(503, "MODEL_UNAVAILABLE", str(e)) from e
    f = d / ONDEVICE_FILE
    return {
        "name": row["name"],
        "bytes": f.stat().st_size,
        "sha256": meta.get("files", {}).get(ONDEVICE_FILE),
        "model_path": f"/api/model/ondevice/{row['name']}/{ONDEVICE_FILE}",
        "metadata": {k: meta.get(k) for k in ONDEVICE_META_KEYS},
    }


@router.get("/model/ondevice/{name}/" + ONDEVICE_FILE)
def ondevice_file(name: str, user: CurrentUser = CurrentUserDep):
    """Only the active model is served; the URL carries its name so a phone can cache it forever."""
    with user_tx(user.id) as c:
        row, d = _active_classifier_dir(c)
    if row["name"] != name:
        raise not_found("On-device model")
    return FileResponse(d / ONDEVICE_FILE, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, max-age=31536000, immutable"})


def require_admin(user: CurrentUser) -> None:
    with user_tx(user.id) as c:
        r = c.execute("select is_admin from users where id = %s", (user.id,)).fetchone()
    if not r or not r["is_admin"]:
        raise ApiError(403, "FORBIDDEN", "Admin only")


@router.get("/admin/models")
def list_models(user: CurrentUser = CurrentUserDep):
    require_admin(user)
    with service_tx() as c:
        return c.execute(f"select {PUBLIC_COLS}, is_active, artifact_path, notes from model_versions order by kind, created_at desc").fetchall()


@router.post("/admin/models/{name}/activate")
def activate(name: str, user: CurrentUser = CurrentUserDep):
    """Switch the live model of that kind. It is loaded and test-run first, so a broken file can't go live."""
    require_admin(user)
    with service_tx() as c:
        row = c.execute("select name, kind, artifact_path from model_versions where name = %s", (name,)).fetchone()
        if not row:
            raise not_found("Model")
        try:
            test = Image.new("RGB", (400, 300), (80, 140, 70))
            if row["kind"] == "segmenter":
                get_segmenter(row).segment(test)
            else:
                ids = [r["id"] for r in c.execute("select id from diseases where crop_id = 'tomato'").fetchall()]
                get_classifier(row).predict(test, ids)
        except Exception as e:
            raise ApiError(422, "MODEL_LOAD_FAILED", f"Model could not be loaded: {e}") from e
        activate_model(c, name)
    return {"active": name, "kind": row["kind"]}


@router.post("/admin/models/severity/deactivate")
def deactivate_severity(user: CurrentUser = CurrentUserDep):
    """Turn severity estimation off (scans keep working without it)."""
    require_admin(user)
    with service_tx() as c:
        deactivate_kind(c, "segmenter")
    return {"severity_model": None}
