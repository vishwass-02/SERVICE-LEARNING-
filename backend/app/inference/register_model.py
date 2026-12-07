"""Register an exported model folder and optionally make it the active model.

    python -m app.inference.register_model ../machine_learning/exported_models/mnv3s-v1 --activate

Checks before anything is written:
  * metadata.json is complete and the TFLite checksum matches
  * every model class exists in the diseases table, and every disease has a model class
  * the model actually loads and runs on a test image
  * the name is not already registered (versions are immutable)
The folder is copied into MODELS_DIR if it is not already there.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from PIL import Image
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.database.db import close_pool, service_tx
from app.inference.segmenter import TFLiteSegmenter
from app.inference.tflite_classifier import ModelLoadError, TFLiteClassifier, load_metadata


def check_model(model_dir: Path) -> tuple[dict, list[str]]:
    """Returns (metadata, warnings). Raises ModelLoadError on anything that must block registration."""
    meta = load_metadata(model_dir)
    warnings: list[str] = []
    if meta.get("kind") == "segmenter":
        seg = TFLiteSegmenter(model_dir)
        r = seg.segment(Image.new("RGB", (640, 480), (90, 140, 70)))
        if r.mask.shape != (seg.size, seg.size):
            raise ModelLoadError("segmenter produced a mask of the wrong size")
        failing = [k for k, v in meta.get("metrics", {}).get("targets", {}).items() if not v.get("pass")]
        if failing:
            warnings.append(f"model does not meet SRS targets: {failing}")
        if meta.get("is_demo"):
            warnings.append("metadata marks this as a demo model (trained without pretrained weights)")
        return meta, warnings
    with service_tx() as c:
        db = {r["id"]: r["crop_id"] for r in c.execute("select id, crop_id from diseases").fetchall()}
    unknown = sorted(set(meta["classes"]) - set(db))
    if unknown:
        raise ModelLoadError(f"model classes not in the knowledge base: {unknown}")
    uncovered = sorted(set(db) - set(meta["classes"]))
    if uncovered:
        warnings.append(f"diseases the model can never predict: {uncovered}")
    clf = TFLiteClassifier(model_dir)
    for crop in sorted(set(db.values())):
        ids = [d for d, cr in db.items() if cr == crop and d in clf.classes]
        if ids:
            preds = clf.predict(Image.new("RGB", (640, 480), (90, 140, 70)), ids)
            if abs(sum(p.p for p in preds) - 1) > 0.05 and len(ids) <= 3:
                raise ModelLoadError(f"probabilities for {crop} do not sum to 1")
    failing = [k for k, v in meta.get("metrics", {}).get("targets", {}).items() if not v.get("pass")]
    if failing:
        warnings.append(f"model does not meet SRS targets: {failing}")
    if meta.get("is_demo"):
        warnings.append("metadata marks this as a demo model (trained without pretrained weights); results will show DEMO")
    return meta, warnings


def register(src: Path, activate: bool = False, force_failing: bool = False) -> dict:
    s = get_settings()
    src = src.resolve()
    meta, warnings = check_model(src)
    for w in warnings:
        print("WARNING:", w)
    if any("SRS targets" in w for w in warnings) and activate and not force_failing:
        raise SystemExit("Refusing to activate a model that fails SRS targets. Use --force-failing for a dev environment.")

    name = meta["name"]
    dst = s.models_dir / name
    if dst.resolve() != src:
        if dst.exists():
            raise SystemExit(f"{dst} already exists")
        s.models_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst)

    with service_tx() as c:
        if c.execute("select 1 from model_versions where name = %s", (name,)).fetchone():
            raise SystemExit(f"model '{name}' is already registered — export under a new name")
        c.execute(
            """insert into model_versions (name, kind, is_demo, class_map_hash, metrics, confidence_threshold, temperature,
                   input_size, artifact_path, is_active, notes)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,false,%s)""",
            (name, meta.get("kind", "classifier"), bool(meta.get("is_demo")), meta.get("class_map_hash", ""), Jsonb(meta.get("metrics", {})),
             meta["confidence_threshold"], meta["temperature"], meta["input"]["height"], name, "; ".join(warnings) or None),
        )
        if activate:
            activate_model(c, name)
    print(f"registered {name}{' and activated it' if activate else ''}")
    return meta


def activate_model(c, name: str) -> None:
    """Make `name` the active model of its kind (classifier or segmenter); the other kind is untouched."""
    row = c.execute("select kind from model_versions where name = %s", (name,)).fetchone()
    if not row:
        raise SystemExit(f"no model named {name}")
    c.execute("update model_versions set is_active = false where is_active and kind = %s and name <> %s", (row["kind"], name))
    c.execute("update model_versions set is_active = true, activated_at = now() where name = %s", (name,))


def deactivate_kind(c, kind: str) -> None:
    c.execute("update model_versions set is_active = false where is_active and kind = %s", (kind,))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model_dir", type=Path)
    ap.add_argument("--activate", action="store_true")
    ap.add_argument("--force-failing", action="store_true", help="allow activating a model that fails SRS targets (dev only)")
    a = ap.parse_args()
    try:
        register(a.model_dir, a.activate, a.force_failing)
    except ModelLoadError as e:
        sys.exit(f"Model check failed: {e}")
    finally:
        close_pool()
