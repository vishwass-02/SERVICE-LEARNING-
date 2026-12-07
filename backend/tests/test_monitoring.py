"""Phase 7: plant status/trend, structured treatment logs, reminders, archive."""
from datetime import date, timedelta
import uuid

import pytest

from app.database.db import service_tx
from app.services.health import plant_status
from tests.conftest import leaf_jpeg


def s(status="completed", disease="tomato_early_blight", healthy=False, sev=None):
    return {"status": status, "top_disease_id": disease if status == "completed" else None, "is_healthy": healthy, "severity_pct": sev}


@pytest.mark.parametrize("hist,expected", [
    ([], "not_checked"),
    ([s("uncertain")], "needs_attention"),
    ([s(sev=12)], "needs_attention"),                                        # nothing to compare with yet
    ([s(sev=30), s(sev=12)], "improving"),
    ([s(sev=10), s(sev=22)], "worsening"),
    ([s(sev=10), s(sev=13)], "stable"),
    ([s(sev=10), s(sev=25), s("uncertain")], "worsening"),                   # "Not sure" scans are skipped
    ([s(sev=40), s(disease="tomato_healthy", healthy=True)], "healthy"),
    ([s(sev=40), s(disease="tomato_late_blight", sev=5)], "needs_attention"),  # different disease: no comparison
])
def test_status_rules(hist, expected):
    assert plant_status(hist)["status"] == expected


def test_change_pts_reported():
    assert plant_status([s(sev=30), s(sev=12.5)])["change_pts"] == -17.5


def _scan_row(plant_id, owner, days_ago, sev, disease="tomato_early_blight", status="completed"):
    """Insert a scan directly (the demo classifier can't be told what to predict)."""
    with service_tx() as c:
        mid = c.execute("select id from model_versions where name = 'demo-mock-0'").fetchone()["id"]
        sid = str(uuid.uuid4())
        c.execute(
            """insert into scans (id, owner_id, plant_id, crop_id, image_path, thumb_path, status, model_version_id,
                   top_disease_id, top_confidence, predictions, is_demo, captured_at, severity_pct)
               values (%s,%s,%s,'tomato',%s,%s,%s,%s,%s,0.9,'[]',true, now() - %s * interval '1 day', %s)""",
            (sid, owner, plant_id, f"{owner}/{sid}.jpg", f"{owner}/{sid}_t.jpg", status, mid,
             disease if status == "completed" else None, days_ago, sev))
        c.execute("insert into plant_health_logs (plant_id, scan_id, kind) values (%s,%s,'scan')", (plant_id, sid))
    return sid


@pytest.fixture
def plant(client, login):
    h = login()
    p = client.post("/api/plants", headers=h, json={"crop_id": "tomato", "label": "Row 3"}).json()
    owner = client.get("/api/me", headers=h).json()["id"]
    return h, p, owner


def test_new_plant_is_not_checked(client, plant):
    h, p, _ = plant
    assert p["status"] == "not_checked" and p["last_scan_at"] is None


def test_summary_trend_and_status(client, plant):
    h, p, owner = plant
    _scan_row(p["id"], owner, 14, 32.0)
    _scan_row(p["id"], owner, 7, None, status="uncertain")
    _scan_row(p["id"], owner, 1, 9.5)
    summ = client.get(f"/api/plants/{p['id']}/summary", headers=h).json()
    assert summ["status"] == "improving" and summ["change_pts"] == -22.5
    assert [t["severity_pct"] for t in summ["trend"]] == [32.0, None, 9.5]          # oldest first, incl. "Not sure"
    assert summ["first_scan"]["severity_pct"] == 32.0 and summ["latest_scan"]["severity_pct"] == 9.5
    assert summ["latest_scan"]["image"].startswith("http")
    listed = {x["id"]: x for x in client.get("/api/plants", headers=h).json()}[p["id"]]
    assert listed["status"] == "improving" and listed["last_severity_pct"] == 9.5


def test_first_vs_latest_needs_two_confident_scans(client, plant):
    h, p, owner = plant
    _scan_row(p["id"], owner, 2, 15.0)
    summ = client.get(f"/api/plants/{p['id']}/summary", headers=h).json()
    assert summ["first_scan"] is None and summ["latest_scan"] is not None


def test_treatment_log_and_validation(client, plant):
    h, p, _ = plant
    ok = client.post(f"/api/plants/{p['id']}/logs", headers=h, json={
        "kind": "treatment", "treatment_category": "biological", "product": "Trichoderma viride", "dose": "4 g/kg seed",
        "reassess_on": (date.today() + timedelta(days=7)).isoformat()})
    assert ok.status_code == 201, ok.text
    t = ok.json()
    assert t["kind"] == "treatment" and t["product"] == "Trichoderma viride" and t["applied_on"] == date.today().isoformat()
    bad = [
        {"kind": "treatment", "product": "x"},                                       # no category
        {"kind": "treatment", "treatment_category": "chemical"},                     # nothing applied
        {"kind": "note", "note": "  "},
        {"kind": "note", "note": "x", "reassess_on": "2000-01-01"},
        {"kind": "treatment", "treatment_category": "cultural", "product": "x", "applied_on": "2999-01-01"},
    ]
    for body in bad:
        assert client.post(f"/api/plants/{p['id']}/logs", headers=h, json=body).status_code == 422, body
    summ = client.get(f"/api/plants/{p['id']}/summary", headers=h).json()
    assert [x["product"] for x in summ["treatments"]] == ["Trichoderma viride"]
    assert summ["next_check_on"] == (date.today() + timedelta(days=7)).isoformat()


def test_reminders_due_overdue_and_checked(client, plant):
    h, p, _ = plant
    log = client.post(f"/api/plants/{p['id']}/logs", headers=h,
                      json={"kind": "note", "note": "spots on lower leaves", "reassess_on": date.today().isoformat()}).json()
    far = client.post(f"/api/plants/{p['id']}/logs", headers=h,
                      json={"kind": "note", "note": "later", "reassess_on": (date.today() + timedelta(days=20)).isoformat()}).json()
    with service_tx() as c:                                    # make one overdue (API refuses past dates by design)
        c.execute("update plant_health_logs set reassess_on = current_date - 2 where id = %s", (log["id"],))
    rem = client.get("/api/reminders", headers=h).json()
    assert [r["log_id"] for r in rem] == [log["id"]] and rem[0]["overdue_days"] == 2
    assert far["id"] in [r["log_id"] for r in client.get("/api/reminders?days_ahead=30", headers=h).json()]
    done = client.post(f"/api/plants/{p['id']}/logs/{log['id']}/checked", headers=h).json()
    assert done["reassess_done_at"] is not None
    assert client.get("/api/reminders", headers=h).json() == []


def test_archive_hides_plant_and_its_reminders(client, plant):
    h, p, _ = plant
    client.post(f"/api/plants/{p['id']}/logs", headers=h, json={"kind": "note", "note": "x", "reassess_on": date.today().isoformat()})
    r = client.patch(f"/api/plants/{p['id']}", headers=h, json={"archived": True, "label": "Row 3 (old)"})
    assert r.json()["archived_at"] is not None and r.json()["label"] == "Row 3 (old)"
    assert p["id"] not in [x["id"] for x in client.get("/api/plants", headers=h).json()]
    assert p["id"] in [x["id"] for x in client.get("/api/plants?include_archived=true", headers=h).json()]
    assert client.get("/api/reminders", headers=h).json() == []
    assert client.patch(f"/api/plants/{p['id']}", headers=h, json={"archived": False}).json()["archived_at"] is None


def test_monitoring_is_private(client, login, plant):
    h, p, _ = plant
    other = login("Other")
    assert client.get(f"/api/plants/{p['id']}/summary", headers=other).status_code == 404
    assert client.patch(f"/api/plants/{p['id']}", headers=other, json={"label": "mine"}).status_code == 404
    log = client.post(f"/api/plants/{p['id']}/logs", headers=h, json={"kind": "note", "note": "x", "reassess_on": date.today().isoformat()}).json()
    assert client.post(f"/api/plants/{p['id']}/logs/{log['id']}/checked", headers=other).status_code == 404
    assert client.get("/api/reminders", headers=other).json() == []


def test_scan_from_app_appears_in_trend(client, plant):
    h, p, _ = plant
    r = client.post("/api/predict", headers=h, data={"crop_id": "tomato", "plant_id": p["id"]},
                    files={"image": ("l.jpg", leaf_jpeg(3), "image/jpeg")})
    assert r.status_code == 201
    summ = client.get(f"/api/plants/{p['id']}/summary", headers=h).json()
    assert [t["scan_id"] for t in summ["trend"]] == [r.json()["id"]]
    assert {l["kind"] for l in client.get(f"/api/plants/{p['id']}/logs", headers=h).json()} == {"scan"}
