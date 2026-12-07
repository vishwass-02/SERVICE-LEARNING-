"""Open-Meteo client + cache into weather_readings (source = WEATHER_API, SRS FR-29/31).

One request per farm per 30 min fetches 14 past days (TOM-CAST accumulates up to 14 days) and a 7-day hourly
forecast. Past hours are stored in weather_readings; forecast hours are only used in memory.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import time
from zoneinfo import ZoneInfo

import httpx

from app.config import get_settings
from app.database.db import service_tx
from app.errors import ApiError
from app.risk_engine.models import Hour, spray_windows

IST = ZoneInfo("Asia/Kolkata")
PAST_DAYS, FORECAST_DAYS = 14, 7
_CACHE_TTL_S = 30 * 60
_cache: dict[str, tuple[float, dict]] = {}
transport: httpx.BaseTransport | None = None   # tests inject a MockTransport here
HOURLY = "temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,wind_speed_10m"


def now_local() -> datetime:
    """Current IST wall-clock time, naive (Open-Meteo returns naive local times for timezone=Asia/Kolkata)."""
    return datetime.now(IST).replace(tzinfo=None)


def _fetch(lat: float, lon: float) -> dict:
    params = {
        "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata",
        "past_days": PAST_DAYS, "forecast_days": FORECAST_DAYS, "hourly": HOURLY,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
    }
    try:
        with httpx.Client(timeout=10, transport=transport) as c:
            r = c.get(get_settings().open_meteo_url, params=params)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError as e:
        raise ApiError(503, "WEATHER_UNAVAILABLE", "Weather service is not reachable right now") from e


def hours(data: dict) -> list[Hour]:
    h = data["hourly"]
    n = len(h["time"])
    prob = h.get("precipitation_probability") or [None] * n
    wind = h.get("wind_speed_10m") or [0] * n
    out = []
    for t, temp, rh, rain, w, p in zip(h["time"], h["temperature_2m"], h["relative_humidity_2m"], h["precipitation"], wind, prob):
        if temp is None or rh is None:
            continue
        out.append(Hour(datetime.fromisoformat(t), float(temp), float(rh), float(rain or 0), float(w or 0),
                        None if p is None else float(p)))
    return out


def _store(farm_id: str, data: dict) -> None:
    now = now_local()
    rows = [(farm_id, h.t.replace(tzinfo=IST), h.temp, h.rh, h.rain, h.wind) for h in hours(data) if h.t <= now]
    with service_tx() as c:
        with c.cursor() as cur:
            cur.executemany(
                """insert into weather_readings (farm_id, observed_at, temperature_c, humidity_pct, rainfall_mm, wind_kmh, source)
                   values (%s,%s,%s,%s,%s,%s,'WEATHER_API')
                   on conflict (farm_id, observed_at, source) do update set temperature_c=excluded.temperature_c,
                     humidity_pct=excluded.humidity_pct, rainfall_mm=excluded.rainfall_mm, wind_kmh=excluded.wind_kmh""",
                rows,
            )


def get_weather(farm_id: str, lat: float, lon: float) -> dict:
    hit = _cache.get(farm_id)
    if hit and time.time() - hit[0] < _CACHE_TTL_S:
        return hit[1]
    data = _fetch(lat, lon)
    _store(farm_id, data)
    _cache[farm_id] = (time.time(), data)
    return data


def daily(hs: list[Hour]) -> list[dict]:
    by: dict[str, list[Hour]] = defaultdict(list)
    for h in hs:
        by[h.t.date().isoformat()].append(h)
    out = []
    for d, v in sorted(by.items()):
        probs = [h.rain_prob for h in v if h.rain_prob is not None]
        out.append({"date": d, "tmax": round(max(h.temp for h in v)), "tmin": round(min(h.temp for h in v)),
                    "rain_mm": round(sum(h.rain for h in v), 1), "rh_mean": round(sum(h.rh for h in v) / len(v)),
                    "rain_prob_max": round(max(probs)) if probs else None,
                    "wind_max": round(max(h.wind for h in v)), "wet_hours": sum(1 for h in v if h.wet)})
    return out


def snapshot(data: dict) -> dict:
    cur = data.get("current", {})
    hs = hours(data)
    now = now_local()
    rain_24h = sum(h.rain for h in hs if now - timedelta(hours=24) <= h.t <= now)
    today = now.date().isoformat()
    return {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "temperature_c": cur.get("temperature_2m"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "rainfall_mm_24h": round(rain_24h, 1),
        "wind_kmh": cur.get("wind_speed_10m"),
        "source": "WEATHER_API",
        "is_demo": False,
        "days": [d for d in daily(hs) if d["date"] >= today],        # past days feed the models, not the forecast
        "spray_windows": spray_windows(hs, now),
    }
