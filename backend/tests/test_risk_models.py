"""Phase 8 risk models on synthetic hourly weather."""
from datetime import date, datetime, timedelta

import pytest

from app.risk_engine.models import (Hour, assess, blast_night, dsv, generic, jhulsacast, spec_for, spray_windows,
                                    tomcast)

T0 = datetime(2026, 11, 10, 0, 0)


def series(days, temp=20.0, rh=80.0, rain=0.0, wind=5.0, start=T0, prob=None):
    """Hourly series; each argument may be a constant or a function of the datetime."""
    f = lambda v, t: v(t) if callable(v) else v
    return [Hour(t, f(temp, t), f(rh, t), f(rain, t), f(wind, t), None if prob is None else f(prob, t))
            for t in (start + timedelta(hours=i) for i in range(int(days * 24)))]


def end_of(hs):
    return hs[-1].t


# ---------- TOM-CAST table (UC IPM) ----------
@pytest.mark.parametrize("wet,temp,expected", [
    (6, 15, 0), (7, 15, 1), (16, 15, 2), (21, 15, 3), (24, 15, 3),      # 13–17 °C: no DSV 4
    (3, 19, 0), (4, 19, 1), (9, 19, 2), (16, 19, 3), (23, 19, 4),       # 18–20
    (2, 23, 0), (3, 23, 1), (6, 23, 2), (13, 23, 3), (21, 23, 4),       # 21–25
    (8, 27, 1), (9, 27, 2), (23, 28.4, 4),                              # 26–29
    (24, 12, 0), (24, 30, 0), (0, 22, 0),                               # outside the table / dry
])
def test_dsv_table(wet, temp, expected):
    assert dsv(wet, temp) == expected


def test_tomcast_accumulates_and_resets_after_spray():
    hs = series(5, temp=22, rh=95)                       # wet all day at 22 °C → DSV 4/day
    r = tomcast(hs, end_of(hs))
    assert r.metrics["dsv_total"] == 20 and r.level == "high"
    r = tomcast(hs, end_of(hs), reset_on=date(2026, 11, 12))   # sprayed on day 3 → only days 4–5 count
    assert r.metrics["dsv_total"] == 8 and r.level == "low" and r.metrics["reset_by_spray"]
    dry = series(5, temp=22, rh=60)
    assert tomcast(dry, end_of(dry)).metrics["dsv_total"] == 0


def test_tomcast_rain_counts_as_wet():
    hs = series(4, temp=24, rh=70, rain=lambda t: 0.5 if t.hour < 14 else 0)   # 14 wet h/day at 24 °C → DSV 3
    assert tomcast(hs, end_of(hs)).metrics["dsv_total"] == 12


# ---------- JHULSACAST ----------
def test_jhulsacast_levels():
    cool_wet = series(7, temp=18, rh=92)
    r = jhulsacast(cool_wet, end_of(cool_wet))
    assert r.level == "high" and r.metrics == {"humid_hours": 168, "mild_hours": 168, "hours": 168}
    # humid only 14 h/day = 98 h, but too hot by day: mild 12 h/day = 84 h → not both thresholds
    mixed = series(7, temp=lambda t: 18 if t.hour < 12 else 30, rh=lambda t: 92 if t.hour < 14 else 70)
    r = jhulsacast(mixed, end_of(mixed))
    assert (r.metrics["humid_hours"], r.metrics["mild_hours"]) == (98, 84) and r.level == "elevated"
    dry = series(7, temp=18, rh=70)
    assert jhulsacast(dry, end_of(dry)).level == "low"


def test_jhulsacast_uses_only_last_7_days():
    hs = series(3, temp=18, rh=95) + series(7, temp=18, rh=60, start=T0 + timedelta(days=3))
    assert jhulsacast(hs, end_of(hs)).metrics["humid_hours"] == 0


# ---------- rice blast nights ----------
def test_blast_nights():
    cool_humid_nights = series(8, temp=lambda t: 19 if (t.hour >= 18 or t.hour < 6) else 29,
                               rh=lambda t: 95 if (t.hour >= 18 or t.hour < 6) else 65)
    r = blast_night(cool_humid_nights, end_of(cool_humid_nights))
    assert r.metrics["nights"] == 7 and r.metrics["favourable_nights"] == 7 and r.level == "high"
    warm_nights = series(8, temp=26, rh=95)
    assert blast_night(warm_nights, end_of(warm_nights)).level == "low"
    dry_nights = series(8, temp=19, rh=80)
    assert blast_night(dry_nights, end_of(dry_nights)).level == "low"


def test_blast_ignores_unfinished_night():
    hs = series(8, temp=19, rh=95)
    evening = datetime(2026, 11, 17, 23, 0)              # night of the 17th has not ended at 23:00
    r = blast_night(hs, evening)
    assert r.metrics["nights"] == 7                       # nights of 10th–16th


# ---------- generic + BLB storm ----------
ANTHRACNOSE = {"id": "chilli_anthracnose", "crop_id": "chilli", "is_healthy": False,
               "rule_hints": {"temp_c_min": 25, "temp_c_max": 31, "rh_pct_min": 95, "needs_leaf_wetness": True}}
BLB = {"id": "rice_bacterial_leaf_blight", "crop_id": "rice", "is_healthy": False,
       "rule_hints": {"temp_c_min": 25, "temp_c_max": 30, "rh_pct_min": 80, "needs_leaf_wetness": True}}
CURL = {"id": "chilli_leaf_curl", "crop_id": "chilli", "is_healthy": False,
        "rule_hints": {"temp_c_min": 25, "temp_c_max": 35, "rh_pct_min": None}}


def test_generic_counts_favourable_days():
    hs = series(7, temp=28, rh=lambda t: 96 if t.hour < 10 else 70)       # 10 h/day favourable
    r = generic(hs, end_of(hs), ANTHRACNOSE["rule_hints"])
    assert r.metrics["favourable_days"] == 7 and r.level == "high"
    hs = series(7, temp=28, rh=lambda t: 96 if t.hour < 6 else 70)        # only 6 h/day
    assert generic(hs, end_of(hs), ANTHRACNOSE["rule_hints"]).level == "low"


def test_blb_storm_steps_up_one_level():
    calm = series(7, temp=27, rh=70)
    assert generic(calm, end_of(calm), BLB["rule_hints"], storm_trigger=True).level == "low"
    storm = series(7, temp=27, rh=70, rain=lambda t: 3 if t.date() == date(2026, 11, 14) and t.hour < 10 else 0,
                   wind=lambda t: 30 if t.date() == date(2026, 11, 14) else 5)
    r = generic(storm, end_of(storm), BLB["rule_hints"], storm_trigger=True)
    assert r.metrics["storm"] is True and r.level == "elevated"


def test_specs_and_vector_notes():
    assert spec_for({"id": "potato_late_blight", "rule_hints": {"rh_pct_min": 85}}).model == "jhulsacast"
    assert spec_for({"id": "tomato_late_blight", "rule_hints": {"rh_pct_min": 85}}).provisional is True
    assert spec_for(ANTHRACNOSE).model == "generic" and spec_for(ANTHRACNOSE).provisional
    assert spec_for(CURL) is None
    out = assess([ANTHRACNOSE, CURL, {"id": "chilli_healthy", "is_healthy": True}], series(7), T0 + timedelta(days=6))
    assert [n["disease_id"] for n in out["notes"]] == ["chilli_leaf_curl"]
    assert [i["disease_id"] for i in out["items"]] == ["chilli_anthracnose"]


# ---------- outlook / forecast ----------
def test_outlook_sees_risk_coming():
    now = T0 + timedelta(days=7, hours=10)               # 7 dry past days, then a wet spell in the forecast
    hs = series(14, temp=18, rh=lambda t: 95 if t >= now + timedelta(days=1) else 60)
    pl = {"id": "potato_late_blight", "crop_id": "potato", "is_healthy": False, "rule_hints": {"rh_pct_min": 85}}
    item = assess([pl], hs, now)["items"][0]
    assert item["level"] == "low"
    assert [o["level"] for o in item["outlook"]][:6] == ["low", "low", "low", "elevated", "elevated", "high"]
    # humid hours by end of each day: 0, 13, 37, 61, 85, 109 → elevated from 61 (≥ 60), high from 109 (≥ 90)
    assert item["first_high_on"] == (now.date() + timedelta(days=5)).isoformat() and item["peak_level"] == "high"


def test_outlook_stops_at_end_of_data():
    hs = series(9)
    item = assess([ANTHRACNOSE], hs, T0 + timedelta(days=7, hours=5))["items"][0]
    assert [o["date"] for o in item["outlook"]] == ["2026-11-17", "2026-11-18"]


# ---------- spray windows ----------
def test_spray_windows_respect_rain_wind_and_daylight():
    now = datetime(2026, 11, 20, 5, 30)
    hs = series(3, start=datetime(2026, 11, 20), temp=26,
                rain=lambda t: 2.0 if (t.day == 20 and t.hour == 15) else 0,
                wind=lambda t: 22 if (t.day == 21 and 6 <= t.hour < 12) else 6)
    w = spray_windows(hs, now, days=2)
    assert w[0] == {"date": "2026-11-20", "start": "06:00", "end": "11:00"}   # 10:00 is last: 11–15 h include rain at 15
    assert {"date": "2026-11-20", "start": "16:00", "end": "18:00"} in w
    assert {"date": "2026-11-21", "start": "12:00", "end": "18:00"} in w       # windy morning excluded


def test_spray_windows_use_rain_probability():
    hs = series(2, start=datetime(2026, 11, 20), temp=26, prob=lambda t: 70 if t.hour >= 12 else 10)
    w = spray_windows(hs, datetime(2026, 11, 20, 6), days=1)
    assert w == [{"date": "2026-11-20", "start": "06:00", "end": "08:00"}]


def test_model_sources_exist_in_knowledge_base():
    import json
    from pathlib import Path
    from app.risk_engine.models import SPECS
    refs = {r["id"] for r in json.loads((Path(__file__).parents[2] / "knowledge_base/references.json").read_text())["references"]}
    missing = {s for spec in SPECS.values() for s in spec.sources} - refs
    assert not missing, missing
