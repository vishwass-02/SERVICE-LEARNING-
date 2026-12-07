"""Phase 8: risk API shape, forecast alerts, spray reset from treatment logs, scheduled job, privacy."""
from datetime import date, timedelta

import httpx
import pytest

from tests.weather_fixtures import open_meteo_body


@pytest.fixture
def scenario(monkeypatch):
    from app.services import weather
    state = {"name": "cool_wet", "calls": 0}

    def handler(request):
        state["calls"] += 1
        return httpx.Response(200, json=open_meteo_body(state["name"]))
    monkeypatch.setattr(weather, "transport", httpx.MockTransport(handler))
    weather._cache.clear()

    def use(name):
        state["name"] = name
        weather._cache.clear()
    use.state = state
    return use


def _farm(client, h, crops=("potato",)):
    farm = client.post("/api/farms", headers=h, json={"name": "F", "latitude": 13.0, "longitude": 77.6}).json()
    plants = [client.post("/api/plants", headers=h, json={"crop_id": c, "label": c, "farm_id": farm["id"]}).json()
              for c in crops]
    return farm, plants


def test_risk_shape_and_vector_notes(client, login, scenario):
    h = login()
    farm, _ = _farm(client, h, crops=("tomato",))
    r = client.get(f"/api/risk/{farm['id']}", headers=h).json()
    assert set(r) >= {"farm_id", "items", "notes", "generated_at", "data_through", "observed_through"}
    item = next(i for i in r["items"] if i["disease_id"] == "tomato_late_blight")
    assert item["model"] == "jhulsacast" and item["provisional"] is True and len(item["outlook"]) == 7
    assert item["metrics"]["humid_hours"] == 168 and item["thresholds"] == {"humid_hours": 90, "mild_hours": 115}
    assert [n["disease_id"] for n in r["notes"]] == ["tomato_yellow_leaf_curl"]     # vector-borne: no weather model
    assert {i["crop_id"] for i in r["items"]} == {"tomato"}


def test_forecast_alert_then_dry_weather(client, login, scenario):
    h = login()
    farm, _ = _farm(client, h)
    scenario("wet_from_tomorrow")
    r = client.get(f"/api/risk/{farm['id']}", headers=h).json()
    lb = next(i for i in r["items"] if i["disease_id"] == "potato_late_blight")
    assert lb["level"] == "low" and lb["first_high_on"] is not None
    alerts = client.get("/api/alerts", headers=h).json()
    if date.fromisoformat(lb["first_high_on"]) <= date.fromisoformat(r["observed_through"][:10]) + timedelta(days=3):
        assert alerts and alerts[0]["reason"]["kind"] == "forecast" and alerts[0]["reason"]["expected_on"] == lb["first_high_on"]
    else:
        assert alerts == []

    scenario("dry")
    r = client.get(f"/api/risk/{farm['id']}", headers=h).json()
    assert all(i["level"] == "low" and i["peak_level"] == "low" for i in r["items"])


def test_forecast_alert_becomes_now(client, login, scenario):
    h = login()
    farm, _ = _farm(client, h)
    from app.database.db import service_tx
    from app.services import risk
    scenario("wet_from_tomorrow")
    client.get(f"/api/risk/{farm['id']}", headers=h)
    with service_tx() as c:   # ensure a forecast alert exists regardless of where in the day the test runs
        c.execute("delete from alerts where farm_id=%s", (farm["id"],))
        risk.write_alerts(c, farm["id"], {"items": [{"disease_id": "potato_late_blight", "level": "low", "model": "jhulsacast",
                                                     "provisional": False, "metrics": {}, "thresholds": {},
                                                     "first_high_on": date.today().isoformat()}]})
    a = client.get("/api/alerts", headers=h).json()
    assert len(a) == 1 and a[0]["reason"]["kind"] == "forecast"
    scenario("cool_wet")
    client.get(f"/api/risk/{farm['id']}", headers=h)
    a2 = [x for x in client.get("/api/alerts", headers=h).json() if x["disease_id"] == "potato_late_blight"]
    assert len(a2) == 1 and a2[0]["id"] == a[0]["id"] and a2[0]["reason"]["kind"] == "now"


def test_spray_log_resets_tomcast(client, login, scenario):
    h = login()
    farm, (plant,) = _farm(client, h, crops=("tomato",))
    scenario("warm_wet_mornings")
    eb = lambda: next(i for i in client.get(f"/api/risk/{farm['id']}", headers=h).json()["items"]
                      if i["disease_id"] == "tomato_early_blight")
    before = eb()
    assert before["model"] == "tomcast" and before["level"] == "high" and not before["metrics"]["reset_by_spray"]
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.post(f"/api/plants/{plant['id']}/logs", headers=h, json={
        "kind": "treatment", "treatment_category": "biological", "product": "Trichoderma", "applied_on": yesterday})
    assert r.status_code == 201, r.text
    after = eb()
    assert after["metrics"]["reset_by_spray"] and after["metrics"]["since"] == date.today().isoformat()
    if after["level"] != "high" and not after["first_high_on"]:     # the spray cleared the risk → its alert closes
        assert not [a for a in client.get("/api/alerts", headers=h).json() if a["active"] and a["disease_id"] == "tomato_early_blight"]
    assert after["metrics"]["dsv_total"] < before["metrics"]["dsv_total"]
    # a 'cultural' practice is not a spray and doesn't reset
    farm2, (p2,) = _farm(client, h, crops=("tomato",))
    client.post(f"/api/plants/{p2['id']}/logs", headers=h, json={
        "kind": "treatment", "treatment_category": "cultural", "product": "removed leaves", "applied_on": yesterday})
    assert not next(i for i in client.get(f"/api/risk/{farm2['id']}", headers=h).json()["items"]
                    if i["disease_id"] == "tomato_early_blight")["metrics"]["reset_by_spray"]


def test_weather_days_and_spray_windows(client, login, scenario):
    h = login()
    farm, _ = _farm(client, h)
    scenario("dry")
    w = client.get(f"/api/weather?farm_id={farm['id']}", headers=h).json()
    assert len(w["days"]) == 7 and {"rain_prob_max", "wind_max", "wet_hours"} <= set(w["days"][0])
    assert all(x["start"] >= "06:00" and x["end"] <= "18:00" for x in w["spray_windows"])
    scenario("cool_wet")         # drizzle every hour → never a dry 5-hour stretch
    assert client.get(f"/api/weather?farm_id={farm['id']}", headers=h).json()["spray_windows"] == []


def test_archived_plants_drop_out_of_risk(client, login, scenario):
    h = login()
    farm, (pot,) = _farm(client, h, crops=("potato",))
    _, (rice,) = (None, [client.post("/api/plants", headers=h, json={"crop_id": "rice", "label": "r", "farm_id": farm["id"]}).json()])
    crops = lambda: {i["crop_id"] for i in client.get(f"/api/risk/{farm['id']}", headers=h).json()["items"]}
    assert crops() == {"potato", "rice"}
    client.patch(f"/api/plants/{rice['id']}", headers=h, json={"archived": True})
    assert crops() == {"potato"}


def test_alerts_are_private(client, login, scenario):
    a, b = login(), login()
    farm, _ = _farm(client, a)
    client.get(f"/api/risk/{farm['id']}", headers=a)
    assert client.get("/api/alerts", headers=a).json()
    assert client.get("/api/alerts", headers=b).json() == []
    assert client.get(f"/api/risk/{farm['id']}", headers=b).status_code == 404
    aid = client.get("/api/alerts", headers=a).json()[0]["id"]
    client.post(f"/api/alerts/{aid}/read", headers=b)
    assert client.get("/api/alerts?unread_only=true", headers=a).json()      # b couldn't mark a's alert


def test_risk_scan_job(client, login, scenario):
    from app.jobs import risk_scan
    h = login()
    farm, _ = _farm(client, h)
    client.post("/api/farms", headers=h, json={"name": "empty", "latitude": 12.0, "longitude": 77.0})   # no plants → skipped
    scenario("cool_wet")
    calls0 = scenario.state["calls"]
    s = risk_scan.main()
    assert s["evaluated"] >= 1 and s["weather_errors"] == 0
    assert any(a["disease_id"] == "potato_late_blight" for a in client.get("/api/alerts", headers=h).json())
    assert scenario.state["calls"] - calls0 == s["evaluated"]      # only farms with plants hit the weather API
    assert risk_scan.main()["alerts"] == 0                          # idempotent


def test_plants_added_before_location_are_covered(client, login, scenario):
    """Real first-run order: add plants, then share location. Risk must cover those plants' crops."""
    h = login()
    pl = client.post("/api/plants", headers=h, json={"crop_id": "tomato", "label": "T"}).json()
    assert pl["farm_id"] is None                                   # no farm yet
    farm = client.post("/api/farms", headers=h, json={"name": "My farm"}).json()     # farm without location
    p2 = client.post("/api/plants", headers=h, json={"crop_id": "rice", "label": "R"}).json()
    assert p2["farm_id"] == farm["id"]                             # new plants join the farm
    r = client.patch(f"/api/farms/{farm['id']}", headers=h, json={"latitude": 13.07, "longitude": 77.79})
    assert r.status_code == 200 and r.json()["latitude"] == 13.07
    assert len(client.get("/api/farms", headers=h).json()) == 1    # updated, not duplicated
    crops = {i["crop_id"] for i in client.get(f"/api/risk/{farm['id']}", headers=h).json()["items"]}
    assert crops == {"tomato", "rice"}


def test_farm_patch_is_private(client, login):
    a, b = login(), login()
    farm = client.post("/api/farms", headers=a, json={"name": "A"}).json()
    assert client.patch(f"/api/farms/{farm['id']}", headers=b, json={"latitude": 1.0}).status_code == 404


def test_alerts_for_crops_no_longer_grown_are_closed(client, login, scenario):
    """Location shared before any plant → every crop assessed and alerted; once the farm grows only tomato,
    the other crops' alerts must go."""
    h = login()
    farm = client.post("/api/farms", headers=h, json={"name": "F", "latitude": 13.0, "longitude": 77.6}).json()
    scenario("cool_wet")
    client.get(f"/api/risk/{farm['id']}", headers=h)
    before = {a["crop_id"] for a in client.get("/api/alerts", headers=h).json() if a["active"]}
    assert len(before) > 1                                            # no plants yet → all crops
    client.post("/api/plants", headers=h, json={"crop_id": "tomato", "label": "T", "farm_id": farm["id"]})
    client.get(f"/api/risk/{farm['id']}", headers=h)
    after = {a["crop_id"] for a in client.get("/api/alerts", headers=h).json() if a["active"]}
    assert after == {"tomato"}
    assert client.get("/api/alerts?unread_only=true", headers=h).json() and \
        all(a["crop_id"] == "tomato" for a in client.get("/api/alerts?unread_only=true", headers=h).json())
