"""Plant health status from a plant's scan history (SRS FR-24/26).

Rules (kept identical in frontend/src/lib/health.ts for the offline/demo mode):
  not_checked      no scans yet
  needs_attention  latest confident result is a disease but there is no earlier severity to compare with
  worsening        latest severity is >= CHANGE_PTS higher than the previous measurement
  improving        latest severity is >= CHANGE_PTS lower than the previous measurement
  stable           change smaller than CHANGE_PTS
  healthy          latest confident result is the crop's healthy class
"Not sure" scans are skipped: they say nothing about the plant. Severity is compared only between scans of the same
disease, because a change of disease is not a change of severity.
"""
from __future__ import annotations

CHANGE_PTS = 5.0


def plant_status(scans: list[dict]) -> dict:
    """scans: oldest first; each has status, top_disease_id, is_healthy, severity_pct."""
    confident = [s for s in scans if s["status"] == "completed" and s["top_disease_id"]]
    if not scans:
        return {"status": "not_checked", "change_pts": None}
    if not confident:
        return {"status": "needs_attention", "change_pts": None}
    latest = confident[-1]
    if latest["is_healthy"]:
        return {"status": "healthy", "change_pts": None}
    same = [s for s in confident if s["top_disease_id"] == latest["top_disease_id"] and s["severity_pct"] is not None]
    if len(same) < 2 or latest["severity_pct"] is None:
        return {"status": "needs_attention", "change_pts": None}
    change = round(same[-1]["severity_pct"] - same[-2]["severity_pct"], 1)
    if change >= CHANGE_PTS:
        status = "worsening"
    elif change <= -CHANGE_PTS:
        status = "improving"
    else:
        status = "stable"
    return {"status": status, "change_pts": change}
