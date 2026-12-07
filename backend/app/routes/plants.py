"""Plants: registration, QR lookup, structured health logs, status and trend (SRS FR-22–26)."""
from collections import defaultdict
from datetime import date
from uuid import UUID

from fastapi import APIRouter

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import user_tx
from app.errors import ApiError, not_found
from app.schemas.models import HealthLog, LogIn, Plant, PlantIn, PlantSummary, PlantUpdate, Reminder
from app.services.health import plant_status
from app.services.storage import storage

router = APIRouter(prefix="/api/plants", tags=["plants"])
reminders_router = APIRouter(prefix="/api", tags=["plants"])
COLS = "id::text, crop_id, label, planted_on, farm_id::text, qr_token, created_at, archived_at"
LOG_COLS = """id::text, plant_id::text, scan_id::text, kind, note, treatment_category, treatment_applied as product, dose,
              applied_on, reassess_on, reassess_done_at, created_at"""
HIST_SQL = """select s.id::text as scan_id, s.plant_id::text, s.captured_at, s.status::text, s.top_disease_id,
                     s.severity_pct::float, coalesce(d.is_healthy, false) as is_healthy, s.image_path, s.overlay_path
              from scans s left join diseases d on d.id = s.top_disease_id
              where s.plant_id = any(%s) order by s.captured_at"""


def _enrich(c, plants: list[dict]) -> list[dict]:
    """Attach status, last scan and next check date to each plant (one query each, not one per plant)."""
    if not plants:
        return plants
    ids = [p["id"] for p in plants]
    hist: dict[str, list[dict]] = defaultdict(list)
    for r in c.execute(HIST_SQL, (ids,)).fetchall():
        hist[r["plant_id"]].append(r)
    nxt = {r["plant_id"]: r["d"] for r in c.execute(
        """select plant_id::text, min(reassess_on) as d from plant_health_logs
           where plant_id = any(%s) and reassess_on is not null and reassess_done_at is null group by plant_id""", (ids,)).fetchall()}
    for p in plants:
        h = hist.get(p["id"], [])
        st = plant_status(h)
        last = h[-1] if h else None
        p.update(status=st["status"], change_pts=st["change_pts"], next_check_on=nxt.get(p["id"]),
                 last_scan_at=last["captured_at"] if last else None,
                 last_disease_id=last["top_disease_id"] if last else None,
                 last_severity_pct=last["severity_pct"] if last else None)
    return plants


def _owned(c, plant_id: UUID) -> dict:
    p = c.execute(f"select {COLS} from plants where id = %s", (str(plant_id),)).fetchone()
    if not p:
        raise not_found("Plant")
    return p


@router.post("", response_model=Plant, status_code=201)
def create_plant(body: PlantIn, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        if body.farm_id and not c.execute("select 1 from farms where id = %s", (body.farm_id,)).fetchone():
            raise ApiError(400, "FARM_NOT_FOUND", "Farm not found")
        if not body.farm_id:   # V1: one farm per farmer → new plants join it (risk is evaluated per farm)
            f = c.execute("select id::text from farms order by (latitude is null), created_at limit 1").fetchone()
            body.farm_id = f["id"] if f else None
        p = c.execute(
            f"insert into plants (owner_id, crop_id, label, planted_on, farm_id) values (%s,%s,%s,%s,%s) returning {COLS}",
            (user.id, body.crop_id, body.label, body.planted_on, body.farm_id),
        ).fetchone()
        return _enrich(c, [p])[0]


@router.get("", response_model=list[Plant])
def list_plants(include_archived: bool = False, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        rows = c.execute(f"select {COLS} from plants" + ("" if include_archived else " where archived_at is null")
                         + " order by created_at desc").fetchall()
        return _enrich(c, rows)


@router.get("/qr/{token}", response_model=Plant)
def plant_by_qr(token: str, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        p = c.execute(f"select {COLS} from plants where qr_token = %s", (token,)).fetchone()
        if not p:
            raise not_found("Plant")
        return _enrich(c, [p])[0]


@router.get("/{plant_id}", response_model=Plant)
def get_plant(plant_id: UUID, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        return _enrich(c, [_owned(c, plant_id)])[0]


@router.patch("/{plant_id}", response_model=Plant)
def update_plant(plant_id: UUID, body: PlantUpdate, user: CurrentUser = CurrentUserDep):
    if body.planted_on and body.planted_on > date.today():
        raise ApiError(422, "VALIDATION_ERROR", "planted_on cannot be in the future")
    with user_tx(user.id) as c:
        _owned(c, plant_id)
        sets, args = [], []
        if body.label is not None:
            sets.append("label = %s"); args.append(body.label)
        if "planted_on" in body.model_fields_set:
            sets.append("planted_on = %s"); args.append(body.planted_on)
        if body.archived is not None:
            sets.append("archived_at = " + ("now()" if body.archived else "null"))
        if sets:
            c.execute(f"update plants set {', '.join(sets)} where id = %s", (*args, str(plant_id)))
        return _enrich(c, [_owned(c, plant_id)])[0]


@router.get("/{plant_id}/summary", response_model=PlantSummary)
def plant_summary(plant_id: UUID, user: CurrentUser = CurrentUserDep):
    """Everything the plant page and the health report need in one call."""
    with user_tx(user.id) as c:
        p = _enrich(c, [_owned(c, plant_id)])[0]
        hist = c.execute(HIST_SQL, ([p["id"]],)).fetchall()
        treatments = c.execute(f"select {LOG_COLS} from plant_health_logs where plant_id = %s and kind = 'treatment' "
                               "order by coalesce(applied_on, created_at::date) desc, created_at desc", (p["id"],)).fetchall()
    st = storage()

    def photo(s: dict | None) -> dict | None:
        if not s:
            return None
        return {"scan_id": s["scan_id"], "captured_at": s["captured_at"], "disease_id": s["top_disease_id"],
                "severity_pct": s["severity_pct"], "image": st.signed_url(s["image_path"]),
                "overlay": st.signed_url(s["overlay_path"]) if s["overlay_path"] else None}

    confident = [s for s in hist if s["status"] == "completed"]
    return PlantSummary(
        plant=p, status=p["status"], change_pts=p["change_pts"], next_check_on=p["next_check_on"],
        trend=[{"scan_id": s["scan_id"], "captured_at": s["captured_at"], "status": s["status"],
                "disease_id": s["top_disease_id"], "severity_pct": s["severity_pct"]} for s in hist],
        first_scan=photo(confident[0]) if len(confident) >= 2 else None,
        latest_scan=photo(confident[-1]) if confident else None,
        treatments=treatments,
    )


@router.get("/{plant_id}/logs", response_model=list[HealthLog])
def list_logs(plant_id: UUID, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        _owned(c, plant_id)
        return c.execute(f"select {LOG_COLS} from plant_health_logs where plant_id = %s order by created_at desc",
                         (str(plant_id),)).fetchall()


@router.post("/{plant_id}/logs", response_model=HealthLog, status_code=201)
def add_log(plant_id: UUID, body: LogIn, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        _owned(c, plant_id)
        cid = str(body.client_id) if body.client_id else None
        if cid:   # replay of an offline record that already arrived → return it unchanged
            prev = c.execute(f"select {LOG_COLS} from plant_health_logs where plant_id=%s and client_id=%s",
                             (str(plant_id), cid)).fetchone()
            if prev:
                return prev
        rec_day = body.recorded_at.date() if body.recorded_at else date.today()
        return c.execute(
            f"""insert into plant_health_logs (plant_id, kind, note, treatment_category, treatment_applied, dose, applied_on,
                                               reassess_on, client_id, created_at)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s, coalesce(%s, now())) returning {LOG_COLS}""",
            (str(plant_id), body.kind, (body.note or "").strip() or None, body.treatment_category,
             (body.product or "").strip() or None, (body.dose or "").strip() or None,
             body.applied_on or (rec_day if body.kind == "treatment" else None), body.reassess_on, cid, body.recorded_at),
        ).fetchone()


@router.post("/{plant_id}/logs/{log_id}/checked", response_model=HealthLog)
def mark_checked(plant_id: UUID, log_id: UUID, user: CurrentUser = CurrentUserDep):
    """The farmer re-checked the plant: the reminder is done."""
    with user_tx(user.id) as c:
        _owned(c, plant_id)
        r = c.execute(f"update plant_health_logs set reassess_done_at = coalesce(reassess_done_at, now()) "
                      f"where id = %s and plant_id = %s returning {LOG_COLS}", (str(log_id), str(plant_id))).fetchone()
    if not r:
        raise not_found("Log")
    return r


@reminders_router.get("/reminders", response_model=list[Reminder])
def reminders(days_ahead: int = 3, user: CurrentUser = CurrentUserDep):
    """Re-checks that are overdue or due within `days_ahead` days, most urgent first."""
    days_ahead = max(0, min(days_ahead, 30))
    with user_tx(user.id) as c:
        rows = c.execute(
            """select l.id::text as log_id, p.id::text as plant_id, p.label as plant_label, p.crop_id, l.reassess_on,
                      (current_date - l.reassess_on) as overdue_days, l.note
               from plant_health_logs l join plants p on p.id = l.plant_id
               where l.reassess_on is not null and l.reassess_done_at is null and p.archived_at is null
                 and l.reassess_on <= current_date + %s
               order by l.reassess_on, p.label""", (days_ahead,)).fetchall()
    return rows
