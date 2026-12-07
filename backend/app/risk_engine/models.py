"""Phase 8 disease-risk models over hourly weather (SRS FR-29–32).

What a level means: the weather has (or is forecast to have) favoured infection. It is not a diagnosis.
  low      – conditions not favourable
  elevated – conditions building (partly met)
  high     – the model's threshold is met

Models
------
jhulsacast  Late blight (Phytophthora infestans). ICAR-CPRI JHULSACAST, Punjab calibration:
            7-day moving sum of hours RH > 85% ≥ 90 h AND hours at 7.2–26.6 °C ≥ 115 h → late blight
            expected within ~10 days. 'elevated' = both sums ≥ 2/3 of threshold (our choice, not CPRI's).
            Calibrated for north-Indian plains; uncalibrated for Karnataka and for tomato (flagged provisional).
tomcast     Early blight (Alternaria solani). TOM-CAST daily disease severity values (DSV 0–4) from hours of
            leaf wetness and mean temperature during wetness (UC IPM table, after Madden et al. 1978 FAST).
            DSVs accumulate since the last recorded spray (max 14 days); ≥ 15 → high (spray threshold),
            ≥ 10 → elevated. Leaf wetness is not measured: an hour counts as wet if RH ≥ 90% or rain ≥ 0.1 mm.
blast_night Rice blast (Magnaporthe oryzae). CRRI (Padmanabhan et al.): low night temperature (≤ 24 °C)
            coinciding with RH ≥ 90% over about a week precedes outbreaks. A night (18:00–06:00) is favourable
            if its minimum is 15–24 °C and it has ≥ 6 h at RH ≥ 90%. Over 7 nights: ≥ 5 → high, ≥ 3 → elevated.
generic     Everything else with rule_hints: a day is favourable if it has ≥ 8 h with temperature in the
            disease's range and RH ≥ its minimum (and wet, if it needs leaf wetness). Over 7 days: ≥ 4 → high,
            ≥ 2 → elevated. Thresholds are ours — always flagged provisional.
            Bacterial leaf blight additionally steps up one level after a storm day (≥ 20 mm rain with wind
            ≥ 25 km/h), since wind-and-rain wounding is a known trigger.
Vector-borne viruses (rh_pct_min = null) get no weather model: returned as notes, not risks.

The frontend has a line-for-line port (frontend/src/lib/risk.ts); tests/test_risk_parity.py keeps them equal.
"""
from __future__ import annotations

import math

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

Level = Literal["low", "elevated", "high"]
RANK = {"low": 0, "elevated": 1, "high": 2}

WET_RH = 90.0
WET_RAIN_MM = 0.1


@dataclass(frozen=True)
class Hour:
    t: datetime          # naive local (IST) time
    temp: float
    rh: float
    rain: float = 0.0
    wind: float = 0.0
    rain_prob: float | None = None

    @property
    def wet(self) -> bool:
        return self.rh >= WET_RH or self.rain >= WET_RAIN_MM


@dataclass
class Result:
    level: Level
    metrics: dict
    thresholds: dict


@dataclass
class ModelSpec:
    model: str
    provisional: bool
    sources: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- helpers
def window(hours: list[Hour], end: datetime, days: int) -> list[Hour]:
    start = end - timedelta(days=days)
    return [h for h in hours if start < h.t <= end]


def by_day(hours: list[Hour]) -> dict[date, list[Hour]]:
    out: dict[date, list[Hour]] = {}
    for h in hours:
        out.setdefault(h.t.date(), []).append(h)
    return out


# ---------------------------------------------------------------- JHULSACAST
JH_HUMID_H, JH_MILD_H = 90, 115


def jhulsacast(hours: list[Hour], end: datetime) -> Result:
    w = window(hours, end, 7)
    humid = sum(1 for h in w if h.rh > 85)
    mild = sum(1 for h in w if 7.2 <= h.temp <= 26.6)
    if humid >= JH_HUMID_H and mild >= JH_MILD_H:
        level: Level = "high"
    elif humid >= JH_HUMID_H * 2 / 3 and mild >= JH_MILD_H * 2 / 3:
        level = "elevated"
    else:
        level = "low"
    return Result(level, {"humid_hours": humid, "mild_hours": mild, "hours": len(w)},
                  {"humid_hours": JH_HUMID_H, "mild_hours": JH_MILD_H})


# ---------------------------------------------------------------- TOM-CAST
# (temperature band lower, upper) → wet-hour lower bounds for DSV 1, 2, 3, 4 (None = not reachable)
DSV_TABLE: list[tuple[float, float, tuple[int | None, ...]]] = [
    (13, 18, (7, 16, 21, None)),
    (18, 21, (4, 9, 16, 23)),
    (21, 26, (3, 6, 13, 21)),
    (26, 30, (4, 9, 16, 23)),
]
TC_HIGH, TC_ELEVATED, TC_MAX_DAYS = 15, 10, 14


def dsv(wet_hours: int, mean_temp: float | None) -> int:
    if not wet_hours or mean_temp is None:
        return 0
    t = math.floor(mean_temp + 0.5)   # whole degrees, half up (13–17, 18–20, 21–25, 26–29); same as JS Math.round
    for lo, hi, bounds in DSV_TABLE:
        if lo <= t < hi:
            v = 0
            for i, b in enumerate(bounds):
                if b is not None and wet_hours >= b:
                    v = i + 1
            return v
    return 0


def tomcast(hours: list[Hour], end: datetime, reset_on: date | None = None) -> Result:
    start_day = (end - timedelta(days=TC_MAX_DAYS - 1)).date()
    if reset_on and reset_on > start_day:
        start_day = reset_on + timedelta(days=1)     # DSVs accumulate from the day after the spray
    days = by_day([h for h in hours if h.t <= end and h.t.date() >= start_day])
    total, daily = 0, []
    for d in sorted(days):
        wet = [h for h in days[d] if h.wet]
        v = dsv(len(wet), sum(h.temp for h in wet) / len(wet) if wet else None)
        daily.append(v); total += v
    level: Level = "high" if total >= TC_HIGH else "elevated" if total >= TC_ELEVATED else "low"
    reset = bool(reset_on and start_day == reset_on + timedelta(days=1))
    return Result(level, {"dsv_total": total, "days": len(daily), "since": start_day.isoformat(), "reset_by_spray": reset},
                  {"dsv_total": TC_HIGH})


# ---------------------------------------------------------------- rice blast (nights)
BN_TMIN, BN_TMAX, BN_HUMID_H, BN_HIGH, BN_ELEVATED = 15.0, 24.0, 6, 5, 3


def blast_night(hours: list[Hour], end: datetime) -> Result:
    fav = nights = 0
    last_evening = (end - timedelta(hours=30)).date()     # most recent night (18:00→06:00) fully ended by `end`
    for k in range(7):
        ev = datetime.combine(last_evening - timedelta(days=k), datetime.min.time()) + timedelta(hours=18)
        night = [h for h in hours if ev <= h.t < ev + timedelta(hours=12) and h.t <= end]
        if len(night) < 9:          # not enough data for this night
            continue
        nights += 1
        nmin = min(h.temp for h in night)
        humid = sum(1 for h in night if h.rh >= 90)
        if BN_TMIN <= nmin <= BN_TMAX and humid >= BN_HUMID_H:
            fav += 1
    level: Level = "high" if fav >= BN_HIGH else "elevated" if fav >= BN_ELEVATED else "low"
    return Result(level, {"favourable_nights": fav, "nights": nights}, {"favourable_nights": BN_HIGH})


# ---------------------------------------------------------------- generic (provisional)
GEN_HOURS, GEN_HIGH, GEN_ELEVATED = 8, 4, 2
STORM_RAIN_MM, STORM_WIND_KMH = 20.0, 25.0


def generic(hours: list[Hour], end: datetime, hints: dict, storm_trigger: bool = False) -> Result:
    days = by_day(window(hours, end, 7))
    fav = 0
    storm = False
    for d, hs in days.items():
        n = sum(1 for h in hs if hints["temp_c_min"] <= h.temp <= hints["temp_c_max"] and h.rh >= hints["rh_pct_min"]
                and (h.wet or not hints.get("needs_leaf_wetness")))
        if n >= GEN_HOURS:
            fav += 1
        if sum(h.rain for h in hs) >= STORM_RAIN_MM and max(h.wind for h in hs) >= STORM_WIND_KMH:
            storm = True
    level: Level = "high" if fav >= GEN_HIGH else "elevated" if fav >= GEN_ELEVATED else "low"
    if storm_trigger and storm and level != "high":
        level = "elevated" if level == "low" else "high"
    m = {"favourable_days": fav, "days": len(days)}
    if storm_trigger:
        m["storm"] = storm
    return Result(level, m, {"favourable_days": GEN_HIGH})


# ---------------------------------------------------------------- dispatch
SPECS: dict[str, ModelSpec] = {
    "potato_late_blight": ModelSpec("jhulsacast", False, ["cpri_jhulsacast_punjab", "cpri_late_blight_forecasting"]),
    "tomato_late_blight": ModelSpec("jhulsacast", True, ["cpri_jhulsacast_punjab"]),
    "tomato_early_blight": ModelSpec("tomcast", False, ["ucipm_dsv_table", "madden_1978_fast"]),
    "potato_early_blight": ModelSpec("tomcast", True, ["ucipm_dsv_table", "tomcast_potato_china_2023"]),
    "rice_blast": ModelSpec("blast_night", True, ["crri_rice_forecasting_1971", "uasb_blast_weather_2022"]),
}


def spec_for(disease: dict) -> ModelSpec | None:
    h = disease.get("rule_hints") or {}
    if disease.get("is_healthy") or h.get("rh_pct_min") is None:
        return None
    return SPECS.get(disease["id"], ModelSpec("generic", True))


def run(disease: dict, hours: list[Hour], end: datetime, reset_on: date | None = None) -> Result:
    m = spec_for(disease).model
    if m == "jhulsacast":
        return jhulsacast(hours, end)
    if m == "tomcast":
        return tomcast(hours, end, reset_on)
    if m == "blast_night":
        return blast_night(hours, end)
    return generic(hours, end, disease["rule_hints"], storm_trigger=disease["id"] == "rice_bacterial_leaf_blight")


def assess(diseases: list[dict], hours: list[Hour], now: datetime, resets: dict[str, date] | None = None,
           outlook_days: int = 7) -> dict:
    """Current level per disease (window ending `now`) plus a daily outlook (window ending each day's 23:00)."""
    resets = resets or {}
    last_t = max((h.t for h in hours), default=now)
    items, notes = [], []
    for d in diseases:
        spec = spec_for(d)
        if spec is None:
            if not d.get("is_healthy"):
                notes.append({"disease_id": d["id"], "crop_id": d.get("crop_id"), "reason": "vector_borne"})
            continue
        reset = resets.get(d.get("crop_id", ""))
        cur = run(d, hours, now, reset)
        outlook = []
        for k in range(outlook_days):
            day_end = datetime.combine(now.date() + timedelta(days=k), datetime.min.time()) + timedelta(hours=23)
            if day_end > last_t + timedelta(hours=1):
                break
            outlook.append({"date": day_end.date().isoformat(), "level": run(d, hours, day_end, reset).level})
        peak = max(outlook, key=lambda o: RANK[o["level"]], default=None)
        first_high = next((o["date"] for o in outlook if o["level"] == "high"), None)
        items.append({
            "disease_id": d["id"], "crop_id": d.get("crop_id"), "model": spec.model, "provisional": spec.provisional,
            "sources": spec.sources, "level": cur.level, "metrics": cur.metrics, "thresholds": cur.thresholds,
            "outlook": outlook, "peak_level": peak["level"] if peak else cur.level, "first_high_on": first_high,
        })
    items.sort(key=lambda r: (-RANK[r["level"]], -RANK[r["peak_level"]], r["disease_id"]))
    return {"items": items, "notes": notes}


# ---------------------------------------------------------------- spray windows
SPRAY_WIND_KMH, SPRAY_MAX_TEMP, SPRAY_DRY_AFTER_H, SPRAY_RAIN_PROB = 15.0, 32.0, 4, 40.0


def spray_windows(hours: list[Hour], now: datetime, days: int = 3, min_len: int = 2) -> list[dict]:
    """Daylight hours (06–18) with no rain in that hour or the next 4, wind < 15 km/h, temp < 32 °C.
    General guidance only; the product label's rain-fast time and wind limit take precedence."""
    hs = sorted((h for h in hours if h.t >= now.replace(minute=0, second=0, microsecond=0)), key=lambda h: h.t)
    idx = {h.t: h for h in hs}
    horizon = now + timedelta(days=days)
    ok: list[datetime] = []
    for h in hs:
        if h.t > horizon or not (6 <= h.t.hour < 18):
            continue
        nxt = [idx.get(h.t + timedelta(hours=i)) for i in range(SPRAY_DRY_AFTER_H + 1)]
        if any(x is None for x in nxt):
            continue
        dry = all(x.rain < WET_RAIN_MM and (x.rain_prob is None or x.rain_prob < SPRAY_RAIN_PROB) for x in nxt)
        if dry and h.wind < SPRAY_WIND_KMH and h.temp < SPRAY_MAX_TEMP:
            ok.append(h.t)
    out, run_start, prev = [], None, None
    for t in ok + [None]:
        if t is not None and prev is not None and t - prev == timedelta(hours=1) and t.date() == prev.date():
            prev = t; continue
        if run_start is not None and prev is not None and (prev - run_start).seconds // 3600 + 1 >= min_len:
            out.append({"date": run_start.date().isoformat(), "start": run_start.strftime("%H:%M"),
                        "end": (prev + timedelta(hours=1)).strftime("%H:%M")})
        run_start = prev = t
    return out
