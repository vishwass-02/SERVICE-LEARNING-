"""Weather, disease risk and alerts (SRS FR-29–32). Models: app/risk_engine/models.py."""
from uuid import UUID

from fastapi import APIRouter

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import service_tx, user_tx
from app.errors import ApiError
from app.routes.farms import get_owned_farm
from app.services import risk, weather as wx

router = APIRouter(prefix="/api", tags=["environment"])


def _farm_with_location(user_id: str, farm_id: UUID) -> dict:
    with user_tx(user_id) as c:
        f = get_owned_farm(c, farm_id)
    if f["latitude"] is None or f["longitude"] is None:
        raise ApiError(400, "FARM_LOCATION_MISSING", "Add the farm location to get weather")
    return f


@router.get("/weather")
def get_weather(farm_id: UUID, user: CurrentUser = CurrentUserDep):
    f = _farm_with_location(user.id, farm_id)
    return wx.snapshot(wx.get_weather(f["id"], f["latitude"], f["longitude"]))


@router.get("/risk/{farm_id}")
def get_risk(farm_id: UUID, user: CurrentUser = CurrentUserDep):
    """Risk per disease for the farm's crops: current level, 7-day outlook, and the numbers behind it.
    Also raises alerts (high now, or high expected within 3 days)."""
    f = _farm_with_location(user.id, farm_id)
    data = wx.get_weather(f["id"], f["latitude"], f["longitude"])
    with user_tx(user.id) as c:
        diseases, resets = risk.farm_context(c, f["id"])
    result = risk.evaluate(data, diseases, resets)
    with service_tx() as c:
        risk.write_alerts(c, f["id"], result)
    return {"farm_id": f["id"], **result}


@router.get("/alerts")
def list_alerts(unread_only: bool = False, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        return c.execute(
            """select a.id::text, a.farm_id::text, a.disease_id, d.crop_id, a.level::text, a.reason, a.valid_from, a.valid_to,
                      a.read_at, a.valid_to > now() as active
               from alerts a left join diseases d on d.id = a.disease_id where a.valid_to > now() - interval '7 days'""" + (" and a.read_at is null and a.valid_to > now()" if unread_only else "")
            + " order by active desc, a.valid_from desc limit 100"
        ).fetchall()


@router.post("/alerts/{alert_id}/read", status_code=204)
def mark_read(alert_id: UUID, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        c.execute("update alerts set read_at = now() where id = %s and read_at is null", (str(alert_id),))
