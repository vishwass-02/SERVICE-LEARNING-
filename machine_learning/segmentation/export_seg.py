"""Export an evaluated severity U-Net for the backend.

    python -m segmentation.export_seg --run runs/unet_v1 --name unet-v1

Writes exported_models/<name>/ with model_fp16.tflite + metadata.json (kind = "segmenter").
The backend registers it with the same command as classifiers:
    python -m app.inference.register_model ../machine_learning/exported_models/unet-v1 --activate
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402

from mlcommon import ML_DIR  # noqa: E402
from segmentation.evaluate_seg import BANDS, MIN_HEALTHY_FRACTION, MIN_LEAF_FRACTION  # noqa: E402
from segmentation.train_unet import MaskedAcc, MaskedLoss  # noqa: E402


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=Path, default=ML_DIR / "exported_models")
    ap.add_argument("--allow-failing", action="store_true")
    a = ap.parse_args(argv)
    info = json.loads((a.run / "train_info.json").read_text())
    mp = a.run / "eval" / "metrics.json"
    if not mp.exists():
        raise SystemExit("Evaluate first: python -m segmentation.evaluate_seg --run " + str(a.run))
    metrics = json.loads(mp.read_text())
    failing = [k for k, v in metrics["targets"].items() if not v["pass"]]
    if failing and not a.allow_failing:
        raise SystemExit(f"Targets not met: {failing}. Use --allow-failing for a dev build.")
    dst = a.out / a.name
    if dst.exists():
        raise SystemExit(f"{dst} exists — model versions are immutable, pick a new name")
    dst.mkdir(parents=True)
    model = keras.models.load_model(a.run / "model.keras", compile=False, custom_objects={"MaskedLoss": MaskedLoss, "MaskedAcc": MaskedAcc})
    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.target_spec.supported_types = [tf.float16]
    (dst / "model_fp16.tflite").write_bytes(conv.convert())

    x = np.random.default_rng(0).uniform(0, 255, (2, info["img"], info["img"], 3)).astype(np.float32)
    interp = tf.lite.Interpreter(model_path=str(dst / "model_fp16.tflite"))
    inp = interp.get_input_details()[0]
    interp.resize_tensor_input(inp["index"], x.shape); interp.allocate_tensors()
    interp.set_tensor(inp["index"], x); interp.invoke()
    tl = interp.get_tensor(interp.get_output_details()[0]["index"])
    agree = float((tl.argmax(-1) == model.predict(x, verbose=0).argmax(-1)).mean())

    meta = {
        "name": a.name, "kind": "segmenter", "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arch": f"unet_{info['encoder']}", "params": info["params"], "classes": info["classes"],
        "input": {"height": info["img"], "width": info["img"], "channels": 3, "dtype": "float32", "range": [0, 255], "color": "RGB",
                  "stored_short_side": info["stored_short_side"],
                  "resize": "short side to stored_short_side (bicubic), centre-square crop, bilinear resize (TF, no antialias)"},
        "output": "per-pixel logits [background, leaf, lesion]",
        "severity": {"formula": "lesion / (leaf + lesion) * 100", "min_leaf_fraction": MIN_LEAF_FRACTION, "min_healthy_fraction": MIN_HEALTHY_FRACTION,
                     "generic_bands": [{"band": b, "max_pct": m} for m, b in BANDS]},
        "temperature": 1.0, "confidence_threshold": 0.0,
        "is_demo": info["weights"] == "none",
        "metrics": {"lesion_iou": metrics["iou"]["lesion"], "mean_iou": metrics["mean_iou"],
                    "severity_mae_pts": (metrics.get("severity_vs_true") or metrics.get("severity_vs_labels") or {}).get("mae_pts"),
                    "targets": metrics["targets"]},
        "tflite_pixel_agreement": round(agree, 4),
        "files": {"model_fp16.tflite": hashlib.sha256((dst / "model_fp16.tflite").read_bytes()).hexdigest()},
    }
    (dst / "metadata.json").write_text(json.dumps(meta, indent=2))
    shutil.copy(a.run / "eval" / "report.md", dst / "eval_report.md")
    print(f"exported {dst} ({(dst / 'model_fp16.tflite').stat().st_size / 1e6:.1f} MB, TFLite pixel agreement {agree:.4f})")
    return meta


if __name__ == "__main__":
    main()
