"""Load knowledge_base/*.json into the database (idempotent upserts).

    python -m app.database.seed
"""
import json

from psycopg.types.json import Jsonb

from app.config import get_settings
from app.database.db import close_pool, service_tx

DEMO_MODEL = {"name": "demo-mock-0", "threshold": 0.60}


def seed() -> dict:
    kb = get_settings().knowledge_base_dir
    crops = json.loads((kb / "crops.json").read_text())["crops"]
    diseases = json.loads((kb / "diseases.json").read_text())["diseases"]
    treatments = json.loads((kb / "treatments.json").read_text())["treatments"]

    with service_tx() as c:
        for cr in crops:
            c.execute(
                """insert into crops (id, scientific_name, names, v1_supported) values (%s,%s,%s,%s)
                   on conflict (id) do update set scientific_name=excluded.scientific_name,
                   names=excluded.names, v1_supported=excluded.v1_supported""",
                (cr["id"], cr["scientific_name"], Jsonb(cr["names"]), cr["v1_supported"]),
            )
        for d in diseases:
            v = d["verification"]
            pathogen = d.get("pathogen") or {}
            c.execute(
                """insert into diseases (id, crop_id, is_healthy, names, pathogen_name, pathogen_type, symptoms,
                       favourable_conditions, rule_hints, verification_status, reviewed_by, source_ids, severity_bands)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (id) do update set crop_id=excluded.crop_id, is_healthy=excluded.is_healthy,
                     names=excluded.names, pathogen_name=excluded.pathogen_name, pathogen_type=excluded.pathogen_type,
                     symptoms=excluded.symptoms, favourable_conditions=excluded.favourable_conditions,
                     rule_hints=excluded.rule_hints, verification_status=excluded.verification_status,
                     reviewed_by=excluded.reviewed_by, source_ids=excluded.source_ids, severity_bands=excluded.severity_bands""",
                (d["id"], d["crop_id"], d["is_healthy"], Jsonb(d["names"]), pathogen.get("scientific_name"),
                 pathogen.get("type", "none"), Jsonb(d.get("symptoms", [])), Jsonb(d.get("favourable_conditions", [])),
                 Jsonb(d.get("rule_hints")) if d.get("rule_hints") else None, v["status"], v.get("reviewed_by"), v.get("sources", []),
                 Jsonb(d["severity_bands"]) if d.get("severity_bands") else None),
            )
        for t in treatments:
            c.execute(
                """insert into treatments (disease_id, cultural, biological, chemical, preventive, seek_expert_if, chemical_review)
                   values (%s,%s,%s,%s,%s,%s,%s)
                   on conflict (disease_id) do update set cultural=excluded.cultural, biological=excluded.biological,
                     chemical=excluded.chemical, preventive=excluded.preventive, seek_expert_if=excluded.seek_expert_if,
                     chemical_review=excluded.chemical_review, updated_at=now()""",
                (t["disease_id"], Jsonb(t["cultural"]), Jsonb(t["biological"] + t.get("organic", [])), Jsonb(t["chemical"]),
                 Jsonb(t["preventive"]), Jsonb(t["seek_expert_if"]), t["chemical_review"]["status"]),
            )
        # Placeholder model until Phase 4 uploads a trained one.
        c.execute(
            """insert into model_versions (name, is_demo, class_map_hash, metrics, confidence_threshold, is_active)
               select %s, true, 'demo', '{}'::jsonb, %s, true
               where not exists (select 1 from model_versions where is_active and kind = 'classifier')
               on conflict (name) do nothing""",
            (DEMO_MODEL["name"], DEMO_MODEL["threshold"]),
        )
    return {"crops": len(crops), "diseases": len(diseases), "treatments": len(treatments)}


if __name__ == "__main__":
    try:
        print(seed())
    finally:
        close_pool()
