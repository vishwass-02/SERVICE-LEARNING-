"""Record an expert's review in the knowledge base (SRS FR-20: editor + timestamp for every change).

The JSON files stay the single source of truth; each review appends to `review_log`, and git history is the audit trail.

    # mark a disease entry as checked by a plant pathologist
    python record_review.py disease tomato_early_blight --reviewer "Dr. A. Rao, Plant Pathology, UAS Bangalore"

    # approve chemical advice for a disease (pre-harvest interval in days required for every entry)
    python record_review.py chemical potato_late_blight --status approved --reviewer "Dr. A. Rao" --phi 7

    # reject chemical advice, with the reason
    python record_review.py chemical rice_blast --status rejected --reviewer "Dr. A. Rao" --notes "Use state POP instead"

Afterwards: python validate_kb.py, commit, and re-seed the database (python -m app.database.seed in backend/).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def save(name: str, data: dict) -> None:
    (HERE / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def review_disease(disease_id: str, reviewer: str, notes: str | None) -> None:
    d = load("diseases.json")
    entry = next((x for x in d["diseases"] if x["id"] == disease_id), None)
    if not entry:
        sys.exit(f"unknown disease {disease_id}")
    today = date.today().isoformat()
    v = entry["verification"]
    v.update({"status": "expert_verified", "reviewed_by": reviewer, "reviewed_at": today})
    v.setdefault("review_log", []).append({"date": today, "reviewer": reviewer, "action": "verified_disease_entry", "notes": notes})
    save("diseases.json", d)
    print(f"{disease_id}: expert_verified by {reviewer}")


def review_chemical(disease_id: str, status: str, reviewer: str, phi: list[int] | None, notes: str | None) -> None:
    t = load("treatments.json")
    entry = next((x for x in t["treatments"] if x["disease_id"] == disease_id), None)
    if not entry:
        sys.exit(f"unknown disease {disease_id}")
    items = entry.get("chemical", [])
    if status == "approved":
        if not items:
            sys.exit("nothing to approve: no chemical entries")
        if not phi or len(phi) not in (1, len(items)):
            sys.exit(f"--phi needs 1 value (applies to all) or {len(items)} values (one per entry, in order)")
        values = phi * len(items) if len(phi) == 1 else phi
        for item, days in zip(items, values):
            if days < 0:
                sys.exit("pre-harvest interval cannot be negative")
            item["pre_harvest_interval_days"] = days
    elif not notes:
        sys.exit("--notes is required when rejecting (say why)")
    today = date.today().isoformat()
    cr = entry["chemical_review"]
    cr.update({"status": status, "reviewed_by": reviewer, "reviewed_at": today})
    if notes:
        cr["notes"] = notes
    entry.setdefault("review_log", []).append({"date": today, "reviewer": reviewer, "action": f"chemical_{status}", "notes": notes})
    save("treatments.json", t)
    print(f"{disease_id}: chemical advice {status} by {reviewer}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("disease"); a.add_argument("disease_id"); a.add_argument("--reviewer", required=True); a.add_argument("--notes")
    b = sub.add_parser("chemical"); b.add_argument("disease_id"); b.add_argument("--status", choices=["approved", "rejected"], required=True)
    b.add_argument("--reviewer", required=True); b.add_argument("--phi", type=int, nargs="+"); b.add_argument("--notes")
    args = ap.parse_args()
    if len(args.reviewer.strip()) < 5:
        sys.exit("give the reviewer's full name and affiliation")
    if args.cmd == "disease":
        review_disease(args.disease_id, args.reviewer.strip(), args.notes)
    else:
        review_chemical(args.disease_id, args.status, args.reviewer.strip(), args.phi, args.notes)
