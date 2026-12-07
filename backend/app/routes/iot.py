"""IoT-ready ingestion (SRS FR-33–36). Devices authenticate with a per-device bearer token;
only its SHA-256 hash is stored."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from uuid import UUID

from fastapi import APIRouter, Header
from psycopg.errors import UniqueViolation

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import service_tx, user_tx
from app.errors import ApiError
from app.routes.farms import get_owned_farm
from app.schemas.models import DeviceRegistered, DeviceRegisterIn, SensorReadingIn

router = APIRouter(prefix="/api", tags=["iot"])
STALE_AFTER = timedelta(minutes=30)
OFFLINE_AFTER = timedelta(hours=6)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def live_status(stored: str, last_seen: datetime | None) -> str:
    if last_seen is None:
        return "OFFLINE"
    age = datetime.now(timezone.utc) - last_seen
    if age > OFFLINE_AFTER:
        return "OFFLINE"
    if age > STALE_AFTER:
        return "STALE"
    return stored


@router.post("/devices/register", response_model=DeviceRegistered, status_code=201)
def register_device(body: DeviceRegisterIn, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        get_owned_farm(c, UUID(body.farm_id))
    token = secrets.token_urlsafe(32)
    try:
        with service_tx() as c:
            c.execute("insert into devices (id, farm_id, secret_hash, status) values (%s,%s,%s,'OFFLINE')",
                      (body.device_id, body.farm_id, _hash(token)))
    except UniqueViolation as e:
        raise ApiError(409, "DEVICE_EXISTS", "A device with this id is already registered") from e
    return DeviceRegistered(device_id=body.device_id, farm_id=body.farm_id, device_token=token)


@router.get("/devices")
def list_devices(farm_id: UUID | None = None, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        rows = c.execute(
            """select d.id, d.farm_id::text, d.status::text, d.last_seen_at,
                      r.temperature_c::float, r.humidity_pct::float, r.soil_moisture_pct::float, r.leaf_wetness,
                      r.rainfall_mm::float, r.source::text
               from devices d
               left join lateral (select * from sensor_readings sr where sr.device_id = d.id order by recorded_at desc limit 1) r on true"""
            + (" where d.farm_id = %s" if farm_id else "") + " order by d.id",
            (str(farm_id),) if farm_id else (),
        ).fetchall()
    return [{
        "id": r["id"], "farm_id": r["farm_id"], "status": live_status(r["status"], r["last_seen_at"]),
        "last_seen_at": r["last_seen_at"],
        "reading": None if r["source"] is None else {
            "temperature_c": r["temperature_c"], "humidity_pct": r["humidity_pct"], "soil_moisture_pct": r["soil_moisture_pct"],
            "leaf_wetness": r["leaf_wetness"], "rainfall_mm": r["rainfall_mm"], "source": r["source"]},
    } for r in rows]


@router.post("/sensors/readings", status_code=201)
def ingest_reading(body: SensorReadingIn, authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "DEVICE_UNAUTHORIZED", "Device token required")
    token = authorization.split(" ", 1)[1].strip()
    now = datetime.now(timezone.utc)
    if body.timestamp > now + timedelta(minutes=5) or body.timestamp < now - timedelta(days=7):
        raise ApiError(400, "TIMESTAMP_OUT_OF_RANGE", "timestamp must be within the last 7 days and not in the future")

    with service_tx() as c:
        dev = c.execute("select farm_id::text, secret_hash from devices where id = %s", (body.device_id,)).fetchone()
        if not dev or not hmac.compare_digest(dev["secret_hash"], _hash(token)):
            raise ApiError(401, "DEVICE_UNAUTHORIZED", "Unknown device or wrong token")
        if dev["farm_id"] != body.farm_id:
            raise ApiError(403, "FARM_MISMATCH", "Device is registered to a different farm")
    try:
        with service_tx() as c:
            c.execute(
                """insert into sensor_readings (device_id, farm_id, recorded_at, temperature_c, humidity_pct,
                       soil_moisture_pct, leaf_wetness, rainfall_mm, source) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (body.device_id, body.farm_id, body.timestamp, body.temperature_c, body.humidity_pct,
                 body.soil_moisture_pct, body.leaf_wetness, body.rainfall_mm, body.source),
            )
            c.execute("update devices set last_seen_at = greatest(coalesce(last_seen_at, %s), %s), status = %s where id = %s",
                      (body.timestamp, body.timestamp, "LIVE" if body.source == "LIVE_SENSOR" else "SIMULATED", body.device_id))
    except UniqueViolation as e:
        raise ApiError(409, "DUPLICATE_READING", "A reading with this timestamp already exists") from e
    return {"accepted": True}
