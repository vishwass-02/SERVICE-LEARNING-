from datetime import datetime, timedelta, timezone
import io

import httpx
import pytest
from PIL import Image

from tests.conftest import leaf_jpeg


def predict(client, h, crop="tomato", seed=1, **form):
    return client.post("/api/predict", headers=h, data={"crop_id": crop, **form},
                       files={"image": ("leaf.jpg", leaf_jpeg(seed), "image/jpeg")})


# ---------- auth ----------

def test_requires_auth(client):
    r = client.get("/api/scans")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"


def test_rejects_bad_token(client):
    r = client.get("/api/scans", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_TOKEN"


def test_dev_login_validates_phone(client):
    assert client.post("/api/dev/login", json={"phone": "12345678901"}).status_code == 400


def test_me_profile(client, login):
    h = login("Asha")
    me = client.get("/api/me", headers=h).json()
    assert me["full_name"] == "Asha" and me["language"] == "kn"
    assert client.patch("/api/me", headers=h, json={"language": "en"}).json()["language"] == "en"


# ---------- predict ----------

def test_predict_happy_path(client, login):
    h = login()
    r = predict(client, h)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["is_demo"] is True and s["model_version"] == "demo-mock-0"
    assert s["status"] in ("completed", "uncertain")
    assert len(s["predictions"]) == 3 and all(p["disease_id"].startswith("tomato_") for p in s["predictions"])
    if s["status"] == "uncertain":
        assert s["top_disease_id"] is None            # FR-11
    thumb = client.get(s["thumb"].replace("http://testserver", ""))
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"


def test_predict_is_deterministic_and_crop_restricted(client, login):
    h = login()
    a, b = predict(client, h, "rice", seed=7).json(), predict(client, h, "rice", seed=7).json()
    assert a["predictions"] == b["predictions"]
    assert all(p["disease_id"].startswith("rice_") for p in a["predictions"])


def test_uncertain_hides_disease_name(client, login):
    h = login()
    seen = {predict(client, h, seed=s).json()["status"] for s in range(1, 15)}
    assert "uncertain" in seen and "completed" in seen
    for s in client.get("/api/scans", headers=h).json():
        if s["status"] == "uncertain":
            assert s["top_disease_id"] is None


@pytest.mark.parametrize("payload,code", [
    (b"not an image at all", "IMAGE_INVALID"),
    (leaf_jpeg(size=(150, 150)), "IMAGE_TOO_SMALL"),
    (b"", "IMAGE_EMPTY"),
])
def test_predict_rejects_bad_images(client, login, payload, code):
    r = client.post("/api/predict", headers=login(), data={"crop_id": "tomato"}, files={"image": ("x.jpg", payload, "image/jpeg")})
    assert r.status_code in (400, 415) and r.json()["error"]["code"] == code


def test_predict_rejects_unsupported_format(client, login):
    buf = io.BytesIO(); Image.new("RGB", (400, 400)).save(buf, "BMP")
    r = client.post("/api/predict", headers=login(), data={"crop_id": "tomato"}, files={"image": ("x.bmp", buf.getvalue(), "image/bmp")})
    assert r.status_code == 415


def test_predict_rejects_unknown_crop(client, login):
    assert predict(client, login(), crop="banana").status_code == 422


def test_exif_gps_is_stripped(client, login, tmp_path):
    im = Image.new("RGB", (600, 600), (60, 140, 60))
    exif = Image.Exif(); exif[0x8825] = {2: (12.0, 58.0, 0.0)}   # GPSInfo
    buf = io.BytesIO(); im.save(buf, "JPEG", exif=exif.tobytes())
    r = client.post("/api/predict", headers=login(), data={"crop_id": "tomato"}, files={"image": ("g.jpg", buf.getvalue(), "image/jpeg")})
    from app.config import get_settings
    stored = next(get_settings().local_storage_dir.rglob(f"{r.json()['id']}.jpg"))
    assert not Image.open(stored).getexif()


def test_client_id_makes_retries_idempotent(client, login):
    h = login()
    a = predict(client, h, client_id="offline-abc").json()
    b = predict(client, h, client_id="offline-abc").json()
    assert a["id"] == b["id"]
    assert len(client.get("/api/scans", headers=h).json()) == 1


def test_captured_at_kept_and_validated(client, login):
    h = login()
    t = datetime.now(timezone.utc) - timedelta(hours=3)
    got = datetime.fromisoformat(predict(client, h, captured_at=t.isoformat()).json()["captured_at"])
    assert abs((got - t).total_seconds()) < 1
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert predict(client, h, captured_at=future).json()["error"]["code"] == "CAPTURED_AT_INVALID"


def test_rate_limit(client, login, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "predict_rate_per_hour", 3)
    h = login()
    codes = [predict(client, h, seed=i).status_code for i in range(4)]
    assert codes == [201, 201, 201, 429]


def test_feedback(client, login):
    h = login()
    s = predict(client, h).json()
    assert client.post(f"/api/scans/{s['id']}/feedback", headers=h, json={"feedback": "wrong"}).status_code == 204
    assert client.get(f"/api/scans/{s['id']}", headers=h).json()["feedback"] == "wrong"


# ---------- plants ----------

def test_plant_flow_links_scans(client, login):
    h = login()
    p = client.post("/api/plants", headers=h, json={"crop_id": "chilli", "label": "Row 1"}).json()
    assert client.get(f"/api/plants/qr/{p['qr_token']}", headers=h).json()["id"] == p["id"]
    assert predict(client, h, "tomato", plant_id=p["id"]).json()["error"]["code"] == "CROP_MISMATCH"
    s = predict(client, h, "chilli", plant_id=p["id"]).json()
    assert s["plant_id"] == p["id"]
    client.post(f"/api/plants/{p['id']}/logs", headers=h, json={"note": "Sprayed neem", "reassess_on": "2030-01-01"})
    logs = client.get(f"/api/plants/{p['id']}/logs", headers=h).json()
    assert {l["scan_id"] is not None for l in logs} == {True, False}
    assert [x["id"] for x in client.get(f"/api/scans?plant_id={p['id']}", headers=h).json()] == [s["id"]]


def test_plant_rejects_future_date(client, login):
    r = client.post("/api/plants", headers=login(), json={"crop_id": "rice", "label": "x", "planted_on": "2999-01-01"})
    assert r.status_code == 422


# ---------- isolation between users (NFR-11) ----------

def test_users_cannot_see_each_others_data(client, login):
    a, b = login("A"), login("B")
    scan = predict(client, a).json()
    plant = client.post("/api/plants", headers=a, json={"crop_id": "maize", "label": "A's maize"}).json()
    farm = client.post("/api/farms", headers=a, json={"name": "A farm", "latitude": 12.9, "longitude": 77.6}).json()

    assert client.get(f"/api/scans/{scan['id']}", headers=b).status_code == 404
    assert client.get(f"/api/plants/{plant['id']}", headers=b).status_code == 404
    assert client.get(f"/api/plants/qr/{plant['qr_token']}", headers=b).status_code == 404
    assert client.get(f"/api/plants/{plant['id']}/logs", headers=b).status_code == 404
    assert client.post(f"/api/plants/{plant['id']}/logs", headers=b, json={"note": "x"}).status_code == 404
    assert client.post(f"/api/scans/{scan['id']}/feedback", headers=b, json={"feedback": "correct"}).status_code == 404
    assert client.get("/api/scans", headers=b).json() == []
    assert client.get("/api/plants", headers=b).json() == []
    assert client.get("/api/farms", headers=b).json() == []
    assert client.get(f"/api/weather?farm_id={farm['id']}", headers=b).status_code == 404
    assert predict(client, b, "maize", plant_id=plant["id"]).json()["error"]["code"] == "PLANT_NOT_FOUND"
    assert client.post("/api/devices/register", headers=b, json={"device_id": "EVIL_1", "farm_id": farm["id"]}).status_code == 404


def test_image_links_are_signed(client, login):
    s = predict(client, login()).json()
    url = s["thumb"].replace("http://testserver", "")
    assert client.get(url.split("&sig=")[0] + "&sig=" + "0" * 64).status_code == 403
    assert client.get(url.split("?")[0] + "?exp=1&sig=x").status_code == 403


# ---------- knowledge base ----------

def test_treatment_hides_unapproved_chemicals(client, login):
    t = client.get("/api/treatments/rice_blast", headers=login()).json()
    assert t["chemical"] == [] and t["chemical_visible"] is False and t["cultural"]


def test_disease_lookup(client, login):
    h = login()
    assert client.get("/api/diseases/rice_blast", headers=h).json()["pathogen_name"].startswith("Magnaporthe")
    assert len(client.get("/api/diseases?crop_id=potato", headers=h).json()) == 3
    assert client.get("/api/diseases/nope", headers=h).status_code == 404


# ---------- weather / risk / alerts ----------

def _fake_open_meteo(request: httpx.Request) -> httpx.Response:
    from tests.weather_fixtures import open_meteo_body
    return httpx.Response(200, json=open_meteo_body("cool_wet"))


def test_weather_risk_alerts(client, login, monkeypatch):
    from app.services import weather
    monkeypatch.setattr(weather, "transport", httpx.MockTransport(_fake_open_meteo))
    weather._cache.clear()
    h = login()
    farm = client.post("/api/farms", headers=h, json={"name": "Hoskote", "latitude": 13.07, "longitude": 77.79}).json()
    client.post("/api/plants", headers=h, json={"crop_id": "potato", "label": "P1", "farm_id": farm["id"]})

    w = client.get(f"/api/weather?farm_id={farm['id']}", headers=h).json()
    assert w["source"] == "WEATHER_API" and w["is_demo"] is False and len(w["days"]) == 7
    assert "spray_windows" in w

    risk = client.get(f"/api/risk/{farm['id']}", headers=h).json()
    by = {r["disease_id"]: r["level"] for r in risk["items"]}
    assert set(by) == {"potato_early_blight", "potato_late_blight"}   # only crops on this farm
    assert by["potato_late_blight"] == "high"                          # cool + 95% RH every hour

    alerts = client.get("/api/alerts", headers=h).json()
    # wet every hour at ~21 °C also maxes out TOM-CAST, so early blight is flagged too
    assert sorted(a["disease_id"] for a in alerts) == ["potato_early_blight", "potato_late_blight"]
    assert all(a["reason"]["kind"] == "now" for a in alerts)
    client.get(f"/api/risk/{farm['id']}", headers=h)                   # no duplicate alerts
    assert len(client.get("/api/alerts", headers=h).json()) == 2
    for a in alerts:
        client.post(f"/api/alerts/{a['id']}/read", headers=h)
    assert client.get("/api/alerts?unread_only=true", headers=h).json() == []


def test_weather_needs_location_and_handles_outage(client, login, monkeypatch):
    from app.services import weather
    h = login()
    nofix = client.post("/api/farms", headers=h, json={"name": "No GPS"}).json()
    assert client.get(f"/api/weather?farm_id={nofix['id']}", headers=h).json()["error"]["code"] == "FARM_LOCATION_MISSING"
    monkeypatch.setattr(weather, "transport", httpx.MockTransport(lambda r: httpx.Response(500)))
    weather._cache.clear()
    farm = client.post("/api/farms", headers=h, json={"name": "F", "latitude": 12.0, "longitude": 77.0}).json()
    r = client.get(f"/api/weather?farm_id={farm['id']}", headers=h)
    assert r.status_code == 503 and r.json()["error"]["code"] == "WEATHER_UNAVAILABLE"


# ---------- IoT ----------

@pytest.fixture
def device(client, login):
    h = login()
    farm = client.post("/api/farms", headers=h, json={"name": "IoT farm"}).json()
    import uuid
    dev_id = "ESP32_" + uuid.uuid4().hex[:6]
    reg = client.post("/api/devices/register", headers=h, json={"device_id": dev_id, "farm_id": farm["id"]}).json()
    return h, farm, reg


def reading(dev, farm, **kw):
    body = {"device_id": dev["device_id"], "farm_id": farm["id"], "temperature_c": 28.5, "humidity_pct": 82,
            "soil_moisture_pct": 43, "leaf_wetness": True, "rainfall_mm": 4.2,
            "timestamp": datetime.now(timezone.utc).isoformat(), "source": "SIMULATED"}
    body.update(kw)
    return body


def test_sensor_ingestion(client, device):
    h, farm, dev = device
    auth = {"Authorization": f"Bearer {dev['device_token']}"}
    body = reading(dev, farm)
    assert client.post("/api/sensors/readings", headers=auth, json=body).status_code == 201
    assert client.post("/api/sensors/readings", headers=auth, json=body).status_code == 409          # duplicate
    listed = client.get(f"/api/devices?farm_id={farm['id']}", headers=h).json()
    assert listed[0]["status"] == "SIMULATED" and listed[0]["reading"]["humidity_pct"] == 82


@pytest.mark.parametrize("override,status", [
    ({"humidity_pct": 140}, 422),
    ({"temperature_c": -50}, 422),
    ({"timestamp": "2026-11-24T04:10:00"}, 422),                                        # no timezone
    ({"source": "WEATHER_API"}, 422),                                                   # devices can't claim API data
])
def test_sensor_validation(client, device, override, status):
    _, farm, dev = device
    r = client.post("/api/sensors/readings", headers={"Authorization": f"Bearer {dev['device_token']}"},
                    json=reading(dev, farm, **override))
    assert r.status_code == status


def test_sensor_timestamp_window_and_auth(client, device):
    _, farm, dev = device
    good = {"Authorization": f"Bearer {dev['device_token']}"}
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert client.post("/api/sensors/readings", headers=good, json=reading(dev, farm, timestamp=future)).status_code == 400
    assert client.post("/api/sensors/readings", headers={"Authorization": "Bearer wrong"}, json=reading(dev, farm)).status_code == 401
    assert client.post("/api/sensors/readings", json=reading(dev, farm)).status_code == 401
    import uuid
    assert client.post("/api/sensors/readings", headers=good, json=reading(dev, farm, farm_id=str(uuid.uuid4()))).status_code == 403


def test_device_ids_unique(client, device):
    h, farm, dev = device
    r = client.post("/api/devices/register", headers=h, json={"device_id": dev["device_id"], "farm_id": farm["id"]})
    assert r.status_code == 409
