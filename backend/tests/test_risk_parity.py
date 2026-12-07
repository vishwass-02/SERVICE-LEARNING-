"""The demo's TypeScript risk engine (frontend/src/lib/risk.ts) must give exactly the backend's results."""
import json
import random
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.risk_engine.models import Hour, assess, spray_windows

ROOT = Path(__file__).parents[2]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

RUNNER = """
import { assess, sprayWindows } from "%s";
import { readFileSync } from "node:fs";
const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
const out = cases.map((c) => ({ risk: assess(c.diseases, c.hours, c.now, c.resets), spray: sprayWindows(c.hours, c.now) }));
process.stdout.write(JSON.stringify(out));
"""


def weather(seed: int, start: datetime, days: int = 21) -> list[Hour]:
    rng = random.Random(seed)
    base_t, base_rh, wet_bias = rng.uniform(15, 27), rng.uniform(60, 92), rng.uniform(0, 0.35)
    calm = seed % 2 == 1                                   # half the cases calm and mostly dry → spray windows exist
    if calm:
        wet_bias /= 10
    out = []
    for i in range(days * 24):
        t = start + timedelta(hours=i)
        diurnal = -4 * (1 if (t.hour < 7 or t.hour >= 20) else -1)
        spell = 8 if (i // 72) % 2 == 0 else -6            # 3-day wet/dry spells
        rain = round(rng.uniform(0.1, 6), 1) if rng.random() < wet_bias else 0.0
        out.append(Hour(t, round(base_t + diurnal / 2 + rng.uniform(-2.5, 2.5), 1),
                        round(min(100, max(25, base_rh + spell - diurnal * 2 + rng.uniform(-6, 6))), 0),
                        rain, round(rng.uniform(2, 12 if calm else 30), 1),
                        (round(rng.uniform(0, 35 if calm else 100)) if rng.random() < 0.9 else None)))
    return out


def test_ts_engine_matches_python(tmp_path):
    diseases = json.loads((ROOT / "knowledge_base/diseases.json").read_text())["diseases"]
    diseases = [{"id": d["id"], "crop_id": d["crop_id"], "is_healthy": d["is_healthy"], "rule_hints": d.get("rule_hints")}
                for d in diseases]
    start = datetime(2026, 11, 1)
    cases, expected = [], []
    for seed in range(40):
        hs = weather(seed, start)
        now = start + timedelta(days=14, hours=(seed * 5) % 24, minutes=(seed * 7) % 60)
        resets = {"tomato": (date(2026, 11, 1) + timedelta(days=seed % 16)).isoformat()} if seed % 3 == 0 else {}
        res = assess(diseases, hs, now, {k: date.fromisoformat(v) for k, v in resets.items()})
        expected.append({"risk": res, "spray": spray_windows(hs, now)})
        cases.append({"diseases": diseases, "now": now.strftime("%Y-%m-%dT%H:%M"), "resets": resets,
                      "hours": [{"t": h.t.strftime("%Y-%m-%dT%H:%M"), "temp": h.temp, "rh": h.rh, "rain": h.rain,
                                 "wind": h.wind, "rain_prob": h.rain_prob} for h in hs]})
    (tmp_path / "cases.json").write_text(json.dumps(cases))
    (tmp_path / "run.mts").write_text(RUNNER % (ROOT / "frontend/src/lib/risk.ts").as_posix())
    p = subprocess.run([NODE, "--experimental-strip-types", "--no-warnings", str(tmp_path / "run.mts"), str(tmp_path / "cases.json")],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    exp = json.loads(json.dumps(expected))           # tuples/dates → JSON types
    levels = {lvl for e in exp for i in e["risk"]["items"] for lvl in (i["level"], i["peak_level"])}
    assert levels == {"low", "elevated", "high"}, "cases should exercise every level"
    assert any(e["spray"] for e in exp) and any(not e["spray"] for e in exp)
    for k, (g, e) in enumerate(zip(got, exp)):
        assert g == e, f"case {k} differs"
