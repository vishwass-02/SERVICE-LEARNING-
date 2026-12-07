"""Farm-level risk evaluation shared by the API route and the scheduled job (app/jobs/risk_scan.py)."""
from datetime import date, datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from app.risk_engine.models import RANK, assess
from app.services import weather as wx

ALERT_LOOKAHEAD_DAYS = 3
SPRAY_CATEGORIES = ("chemical", "biological", "organic")


def farm_context(c, farm_id: str) -> tuple[list[dict], dict[str, date]]:
    """Diseases to assess (crops planted on the farm, else all V1 crops) and last spray date per crop."""
    crops = [r["crop_id"] for r in c.execute(
        "select distinct crop_id from plants where farm_id = %s and archived_at is null", (farm_id,)).fetchall()]
    if not crops:
        crops = [r["id"] for r in c.execute("select id from crops where v1_supported").fetchall()]
    diseases = c.execute("select id, crop_id, is_healthy, rule_hints from diseases where crop_id = any(%s) order by id",
                         (crops,)).fetchall()
    resets = {r["crop_id"]: r["applied_on"] for r in c.execute(
        """select p.crop_id, max(l.applied_on) as applied_on from plant_health_logs l join plants p on p.id = l.plant_id
           where p.farm_id = %s and l.kind = 'treatment' and l.treatment_category = any(%s) and l.applied_on is not null
           group by p.crop_id""", (farm_id, list(SPRAY_CATEGORIES))).fetchall()}
    return diseases, resets


def evaluate(data: dict, diseases: list[dict], resets: dict[str, date]) -> dict:
    hours = wx.hours(data)
    now = wx.now_local()
    out = assess(diseases, hours, now, resets)
    out["generated_at"] = datetime.now(timezone.utc).isoformat()
    out["data_through"] = max(h.t for h in hours).isoformat() if hours else None
    out["observed_through"] = now.replace(minute=0, second=0, microsecond=0).isoformat()
    return out


def write_alerts(c, farm_id: str, result: dict) -> int:
    """One active alert per (farm, disease). 'now' when the current level is high; 'forecast' when high is
    expected within ALERT_LOOKAHEAD_DAYS. Runs on a service connection: farmers can only read/mark alerts."""
    now = datetime.now(timezone.utc)
    today = wx.now_local().date()
    n = 0
    # crops change (first plant added, plant archived): close alerts for diseases this farm no longer grows
    current = [r["disease_id"] for r in result["items"]]
    c.execute("update alerts set valid_to = now() where farm_id = %s and valid_to > now() and not (disease_id = any(%s))",
              (farm_id, current))
    # risk has passed (weather changed, or a spray restarted TOM-CAST): close the alert rather than leave it for 24 h
    cleared = [r["disease_id"] for r in result["items"] if r["level"] != "high" and not r["first_high_on"]]
    if cleared:
        c.execute("update alerts set valid_to = now() where farm_id = %s and valid_to > now() and disease_id = any(%s)",
                  (farm_id, cleared))
    for r in result["items"]:
        kind = expected = None
        if r["level"] == "high":
            kind, valid_to = "now", now + timedelta(hours=24)
        elif r["first_high_on"] and date.fromisoformat(r["first_high_on"]) <= today + timedelta(days=ALERT_LOOKAHEAD_DAYS):
            kind, expected = "forecast", r["first_high_on"]
            valid_to = datetime.combine(date.fromisoformat(expected) + timedelta(days=1), datetime.min.time(),
                                        tzinfo=wx.IST)
        if not kind:
            continue
        active = c.execute("select id, reason from alerts where farm_id=%s and disease_id=%s and valid_to > now()",
                           (farm_id, r["disease_id"])).fetchone()
        reason = Jsonb({"kind": kind, "model": r["model"], "provisional": r["provisional"], "metrics": r["metrics"],
                        "thresholds": r["thresholds"], "expected_on": expected})
        if active:
            # a forecast alert that has come true becomes a 'now' alert (stays unread-state as is)
            if active["reason"].get("kind") == "forecast" and kind == "now":
                c.execute("update alerts set reason=%s, valid_to=%s where id=%s", (reason, valid_to, active["id"]))
            continue
        c.execute("""insert into alerts (farm_id, disease_id, level, reason, valid_from, valid_to)
                     values (%s,%s,'high',%s,%s,%s)""", (farm_id, r["disease_id"], reason, now, valid_to))
        n += 1
    return n


def rank(level: str) -> int:
    return RANK[level]
