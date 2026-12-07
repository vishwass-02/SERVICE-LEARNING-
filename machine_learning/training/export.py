"""Package an evaluated run for the backend (Phase 5) and later on-device use (Phase 9).

    python -m training.export --run runs/mnv3s_v1 --name mnv3s-v1

Writes machine_learning/exported_models/<name>/:
    model.keras          full Keras model (logits output)
    model_fp16.tflite    float16 TFLite (~half size; for the server or Android)
    labels.txt           one disease_id per line, in output order
    metadata.json        the contract the backend reads: classes, input spec, temperature, threshold, metrics
Refuses to export a run that has not been evaluated, or whose class order no longer matches class_map.json.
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
from training.pin_batch import pin_batch_one  # noqa: E402
from mlcommon import ML_DIR, class_map_hash, class_names, load_class_map, softmax  # noqa: E402

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tflite_logits(path: Path, x: np.ndarray) -> np.ndarray:
    """One image at a time: exported models have a fixed batch of 1 (see training/pin_batch.py)."""
    interp = tf.lite.Interpreter(model_path=str(path))
    inp, out = interp.get_input_details()[0], interp.get_output_details()[0]
    interp.allocate_tensors()
    rows = []
    for xi in x.astype(np.float32):
        interp.set_tensor(inp["index"], xi[None])
        interp.invoke()
        rows.append(interp.get_tensor(out["index"])[0])
    return np.stack(rows)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--name", required=True, help="e.g. mnv3s-v1 (becomes model_versions.name)")
    ap.add_argument("--out", type=Path, default=ML_DIR / "exported_models")
    ap.add_argument("--allow-failing", action="store_true", help="export even if SRS targets are not met (dev only)")
    a = ap.parse_args(argv)

    info = json.loads((a.run / "train_info.json").read_text())
    mpath = a.run / "eval" / "metrics.json"
    if not mpath.exists():
        raise SystemExit("Run evaluation first: python -m evaluation.evaluate --run " + str(a.run))
    metrics = json.loads(mpath.read_text())
    names = class_names(load_class_map())
    if names != info["classes"] or class_map_hash() != info["class_map_hash"]:
        raise SystemExit("class_map.json differs from the one used for training — cannot export.")
    failing = [k for k, v in metrics["targets"].items() if not v["pass"]]
    if failing and not a.allow_failing:
        raise SystemExit(f"Targets not met: {failing}. Improve the model or pass --allow-failing for a dev build.")

    # The server must re-create the stored-image size used when the training set was built.
    stored_short_side = 256
    build_report = Path(info["args"].get("data", "")) / "build_report.json"
    if build_report.is_file():
        stored_short_side = json.loads(build_report.read_text()).get("args", {}).get("size", 256)

    dst = a.out / a.name
    if dst.exists():
        raise SystemExit(f"{dst} already exists — pick a new --name (model versions are immutable).")
    dst.mkdir(parents=True)
    shutil.copy(a.run / "model.keras", dst / "model.keras")
    model = keras.models.load_model(dst / "model.keras", compile=False)

    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.target_spec.supported_types = [tf.float16]
    (dst / "model_fp16.tflite").write_bytes(conv.convert())
    pin_batch_one(dst / "model_fp16.tflite")   # fixed batch of 1: required by LiteRT.js on phones (Phase 9)

    # Parity check: TFLite must agree with Keras on the same inputs.
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 255, (8, info["img"], info["img"], 3)).astype(np.float32)
    pk = softmax(model.predict(x, verbose=0), metrics["temperature"])
    pt = softmax(tflite_logits(dst / "model_fp16.tflite", x), metrics["temperature"])
    parity = {"max_abs_prob_diff": float(np.abs(pk - pt).max()), "top1_agreement": float((pk.argmax(1) == pt.argmax(1)).mean())}
    if parity["top1_agreement"] < 1.0 or parity["max_abs_prob_diff"] > 0.02:
        print("WARNING: TFLite/Keras disagreement", parity)

    (dst / "labels.txt").write_text("\n".join(names) + "\n")
    meta = {
        "name": a.name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arch": info["arch"], "params": info["params"],
        "classes": names, "class_map_hash": info["class_map_hash"],
        "input": {"height": info["img"], "width": info["img"], "channels": 3, "dtype": "float32",
                  "range": [0, 255], "color": "RGB", "stored_short_side": stored_short_side,
                  "resize": "short side to stored_short_side (bicubic), centre-square crop, bilinear resize (TF, no antialias)",
                  "normalisation": "none outside the model (included in the network)"},
        "output": "logits",
        "temperature": metrics["temperature"],
        "confidence_threshold": metrics["confidence_threshold"],
        "restrict_to_selected_crop": True,
        "is_demo": info["weights"] == "none",
        "metrics": {
            "controlled_macro_f1": metrics["test_controlled"].get("macro_f1"),
            "field_macro_f1": metrics["test_field"].get("macro_f1"),
            "unsupported_rejected": metrics["unsupported"]["rejected_at_threshold"],
            "ece_val": metrics["ece_val_after"],
            "targets": metrics["targets"],
        },
        "training": {k: info[k] for k in ("train_images", "val_images", "weights", "tf_version", "keras_version")},
        "files": {f: sha256(dst / f) for f in ("model.keras", "model_fp16.tflite")},
        "tflite_parity": parity,
    }
    (dst / "metadata.json").write_text(json.dumps(meta, indent=2))
    sizes = {f: f"{(dst / f).stat().st_size / 1e6:.1f} MB" for f in ("model.keras", "model_fp16.tflite")}
    print(f"exported {dst}  {sizes}  parity={parity}")
    if failing:
        print(f"NOTE: exported with failing targets {failing} (dev build).")
    return meta


if __name__ == "__main__":
    main()
