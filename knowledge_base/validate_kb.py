"""Validate the knowledge base: structure, cross-references and safety rules.

Run:  python knowledge_base/validate_kb.py
Exit code 0 = OK, 1 = errors found. Warnings never fail the build.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

errors: list[str] = []
warnings: list[str] = []


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{path.name}: cannot parse ({exc})")
        return None


crops = load(ROOT / "crops.json")
diseases = load(ROOT / "diseases.json")
treatments = load(ROOT / "treatments.json")
refs = load(ROOT / "references.json")
class_map = load(REPO / "machine_learning" / "datasets" / "class_map.json")
if errors:
    print("\n".join(errors))
    sys.exit(1)

crop_ids = {c["id"] for c in crops["crops"]}
ref_ids = [r["id"] for r in refs["references"]]
ref_set = set(ref_ids)
if len(ref_ids) != len(ref_set):
    errors.append("references.json: duplicate reference ids")

disease_ids: set[str] = set()
for d in diseases["diseases"]:
    did = d.get("id")
    if did in disease_ids:
        errors.append(f"diseases: duplicate id {did}")
    disease_ids.add(did)
    if d.get("crop_id") not in crop_ids:
        errors.append(f"diseases/{did}: unknown crop_id {d.get('crop_id')}")
    ver = d.get("verification", {})
    for s in ver.get("sources", []):
        if s not in ref_set:
            errors.append(f"diseases/{did}: unknown source {s}")
    if d.get("is_healthy"):
        continue
    for field in ("pathogen", "symptoms", "favourable_conditions", "rule_hints"):
        if not d.get(field):
            errors.append(f"diseases/{did}: missing {field}")
    if ver.get("status") == "source_cited" and not ver.get("sources"):
        errors.append(f"diseases/{did}: status source_cited but no sources")
    if ver.get("status") == "partially_cited":
        warnings.append(f"diseases/{did}: partially cited — gaps: {ver.get('gaps')}")
    if ver.get("status") == "expert_verified" and not (ver.get("reviewed_by") and ver.get("reviewed_at")):
        errors.append(f"diseases/{did}: expert_verified without reviewed_by/reviewed_at")

for crop in crop_ids:
    if f"{crop}_healthy" not in disease_ids:
        errors.append(f"crop {crop}: no healthy class")

treated: set[str] = set()
for t in treatments["treatments"]:
    did = t["disease_id"]
    treated.add(did)
    if did not in disease_ids:
        errors.append(f"treatments: unknown disease_id {did}")
    for group in ("biological", "chemical", "organic"):
        for item in t.get(group, []):
            if item.get("source") not in ref_set:
                errors.append(f"treatments/{did}/{group}: missing or unknown source")
    cr = t.get("chemical_review", {})
    if t.get("chemical") and cr.get("status") == "approved":
        for item in t["chemical"]:
            if "pre_harvest_interval_days" not in item:
                errors.append(f"treatments/{did}: approved chemical without pre_harvest_interval_days")
        if not cr.get("reviewed_by") or not cr.get("reviewed_at"):
            errors.append(f"treatments/{did}: approved chemical without reviewed_by/reviewed_at")
    if cr.get("status") == "rejected" and not cr.get("notes"):
        errors.append(f"treatments/{did}: rejected chemical review needs a reason in notes")
    if t.get("chemical_review", {}).get("status") != "approved" and t.get("chemical"):
        warnings.append(f"treatments/{did}: {len(t['chemical'])} chemical entr(y/ies) hidden until review")

for did in disease_ids:
    d = next(x for x in diseases["diseases"] if x["id"] == did)
    if not d.get("is_healthy") and did not in treated:
        errors.append(f"diseases/{did}: no treatment entry")

sev = load(ROOT / "severity.json")
if sev:
    maxes = [b["max_pct"] for b in sev["generic_bands"]]
    if maxes != sorted(maxes) or maxes[-1] != 100:
        errors.append("severity.json: generic_bands must be ascending and end at 100")
for d in diseases["diseases"]:
    for b in (d.get("severity_bands") or []):
        if not 0 < b.get("max_pct", -1) <= 100:
            errors.append(f"diseases/{d['id']}: invalid severity band {b}")

indices = [c["index"] for c in class_map["classes"]]
if indices != list(range(len(indices))):
    errors.append("class_map: indices must be 0..N-1 in order")
mapped = {c["disease_id"] for c in class_map["classes"]}
for c in class_map["classes"]:
    if c["disease_id"] not in disease_ids:
        errors.append(f"class_map: unknown disease_id {c['disease_id']}")
    for ds in c["sources"]:
        if ds not in ref_set:
            errors.append(f"class_map/{c['disease_id']}: unknown dataset {ds}")
for did in disease_ids - mapped:
    errors.append(f"class_map: disease {did} has no model class")

n_unreviewed = sum(1 for d in diseases["diseases"] if d["verification"].get("reviewed_by") is None)
print(f"Crops: {len(crop_ids)} | Classes: {len(disease_ids)} | References: {len(ref_set)}")
print(f"Awaiting expert sign-off: {n_unreviewed}/{len(disease_ids)}")
for w in warnings:
    print("WARN ", w)
for e in errors:
    print("ERROR", e)
print("OK" if not errors else f"{len(errors)} error(s)")
sys.exit(1 if errors else 0)
