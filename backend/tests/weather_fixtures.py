"""Open-Meteo-shaped responses (14 past days + 7 forecast days, hourly, IST) for named weather scenarios."""
from datetime import datetime, timedelta

from app.services.weather import FORECAST_DAYS, PAST_DAYS, now_local


def _night(t):
    return t.hour >= 18 or t.hour < 6


SCENARIOS = {
    # every hour cool and saturated → late blight high now
    "cool_wet": lambda t, now: (18 + (t.hour % 24) / 4, 95, 0.5, 5),
    # dry past, wet spell from tomorrow 10:00 → late blight 'forecast' alert
    "wet_from_tomorrow": lambda t, now: (18, 95 if t >= now.replace(hour=10, minute=0) + timedelta(days=1) else 60, 0, 5),
    # warm and dry, light wind → nothing favourable, lots of spray time
    "dry": lambda t, now: (30 if 10 <= t.hour < 17 else 22, 45, 0, 6),
    # Bengaluru-area late-monsoon pattern: cool humid nights, warm afternoons, showers for a few days around today
    "showery_spell": lambda t, now: (
        22.5 + 5.5 * __import__("math").sin((t.hour - 9) / 24 * 6.2832) - (1.5 if -4 <= (t.date() - now.date()).days <= 1 else 0),
        min(99, max(40, 80 - 20 * __import__("math").sin((t.hour - 9) / 24 * 6.2832) + (10 if -4 <= (t.date() - now.date()).days <= 1 else -4))),
        3.2 if (-4 <= (t.date() - now.date()).days <= 1 and t.hour in (15, 16)) else 0,
        6 + 5 * max(0, __import__("math").sin((t.hour - 9) / 24 * 6.2832)) + (14 if (t.date() - now.date()).days == 2 else 0)),
    # warm, wet mornings (early blight / TOM-CAST territory), afternoon showers
    "warm_wet_mornings": lambda t, now: (23, 96 if t.hour < 14 else 70, 2.0 if t.hour == 16 else 0, 8),
}


def open_meteo_body(scenario: str) -> dict:
    now = now_local()
    start = (now - timedelta(days=PAST_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    times = [start + timedelta(hours=i) for i in range(24 * (PAST_DAYS + FORECAST_DAYS))]
    rows = [SCENARIOS[scenario](t, now) for t in times]
    return {
        "current": {"temperature_2m": rows[PAST_DAYS * 24][0], "relative_humidity_2m": rows[PAST_DAYS * 24][1],
                    "precipitation": 0, "wind_speed_10m": 6},
        "hourly": {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times],
                   "temperature_2m": [r[0] for r in rows], "relative_humidity_2m": [r[1] for r in rows],
                   "precipitation": [r[2] for r in rows], "precipitation_probability": [80 if r[2] else 5 for r in rows],
                   "wind_speed_10m": [r[3] for r in rows]},
    }


if __name__ == "__main__":      # used by tests/e2e/fake_open_meteo.py
    import json, sys
    print(json.dumps(open_meteo_body(sys.argv[1] if len(sys.argv) > 1 else "cool_wet")))
