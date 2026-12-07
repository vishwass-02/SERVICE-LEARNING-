"""Phase 9: records written offline are replayed later — idempotently, with the time they were written."""
import uuid
from datetime import date, datetime, timedelta, timezone


def _plant(client, h):
    return client.post("/api/plants", headers=h, json={"crop_id": "tomato", "label": "T"}).json()


def test_replay_is_idempotent(client, login):
    h = login(); p = _plant(client, h)
    body = {"kind": "note", "note": "spots on lower leaves", "client_id": str(uuid.uuid4())}
    a = client.post(f"/api/plants/{p['id']}/logs", headers=h, json=body)
    b = client.post(f"/api/plants/{p['id']}/logs", headers=h, json=body)   # retry after a dropped connection
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert len([l for l in client.get(f"/api/plants/{p['id']}/logs", headers=h).json() if l["kind"] == "note"]) == 1


def test_recorded_at_keeps_original_time_and_allows_past_reminder(client, login):
    h = login(); p = _plant(client, h)
    written = datetime.now(timezone.utc) - timedelta(days=4)
    r = client.post(f"/api/plants/{p['id']}/logs", headers=h, json={
        "kind": "treatment", "treatment_category": "organic", "product": "Neem oil", "client_id": str(uuid.uuid4()),
        "recorded_at": written.isoformat(), "reassess_on": (date.today() - timedelta(days=1)).isoformat()})
    assert r.status_code == 201, r.text
    log = r.json()
    assert log["created_at"][:10] == written.date().isoformat()
    assert log["applied_on"] == written.date().isoformat()             # defaults to the day it was written
    # the reminder that came due while the phone was offline shows as overdue
    assert any(x["log_id"] == log["id"] and x["overdue_days"] == 1 for x in client.get("/api/reminders", headers=h).json())


def test_recorded_at_limits(client, login):
    h = login(); p = _plant(client, h)
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    assert client.post(f"/api/plants/{p['id']}/logs", headers=h, json={"kind": "note", "note": "x", "recorded_at": old}).status_code == 422
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert client.post(f"/api/plants/{p['id']}/logs", headers=h, json={"kind": "note", "note": "x", "recorded_at": future}).status_code == 422
    # without recorded_at, a past reminder is still refused
    assert client.post(f"/api/plants/{p['id']}/logs", headers=h, json={
        "kind": "note", "note": "x", "reassess_on": (date.today() - timedelta(days=1)).isoformat()}).status_code == 422


def test_client_id_scoped_to_plant(client, login):
    h = login(); p1 = _plant(client, h); p2 = _plant(client, h)
    cid = str(uuid.uuid4())
    a = client.post(f"/api/plants/{p1['id']}/logs", headers=h, json={"kind": "note", "note": "a", "client_id": cid}).json()
    b = client.post(f"/api/plants/{p2['id']}/logs", headers=h, json={"kind": "note", "note": "b", "client_id": cid}).json()
    assert a["id"] != b["id"]
