"""Scheduled risk scan: evaluate every farm with a location and at least one active plant, raise alerts.

Run every 3 hours (Render cron, see render.yaml):  python -m app.jobs.risk_scan
Farmers who never open the Alerts screen still get alerts waiting for them on Home.
"""
import logging
import sys

from app.database.db import service_tx
from app.errors import ApiError
from app.services import risk, weather as wx

log = logging.getLogger("risk_scan")


def main() -> dict:
    with service_tx() as c:
        farms = c.execute(
            """select f.id::text, f.latitude, f.longitude from farms f
               where f.latitude is not null and f.longitude is not null
                 and exists (select 1 from plants p where p.farm_id = f.id and p.archived_at is null)""").fetchall()
    stats = {"farms": len(farms), "evaluated": 0, "alerts": 0, "weather_errors": 0}
    for f in farms:
        try:
            data = wx.get_weather(f["id"], f["latitude"], f["longitude"])
        except ApiError:
            stats["weather_errors"] += 1
            continue
        with service_tx() as c:
            diseases, resets = risk.farm_context(c, f["id"])
            result = risk.evaluate(data, diseases, resets)
            stats["alerts"] += risk.write_alerts(c, f["id"], result)
        stats["evaluated"] += 1
    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = main()
    log.info("risk scan: %s", s)
    sys.exit(1 if s["farms"] and s["weather_errors"] == s["farms"] else 0)
