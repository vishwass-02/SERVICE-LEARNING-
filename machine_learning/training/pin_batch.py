"""Pin a .tflite model's batch dimension to 1 (Phase 9).

Keras → TFLite conversion leaves the batch size flexible (shape signature [-1, H, W, 3]). The server's interpreter
accepts that, but LiteRT.js in the browser needs fixed shapes. Both only ever run one image at a time, so the
batch is pinned to 1 in every tensor's shape signature. Weights and maths are untouched; `verify` checks the
outputs are identical before and after.

    python -m training.pin_batch exported_models/<name>     # rewrites model_fp16.tflite, updates metadata.json sha256
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def pin_batch_one(src: Path, dst: Path | None = None) -> int:
    from tensorflow.lite.tools import flatbuffer_utils as fu
    m = fu.read_model(str(src))
    n = 0
    for sg in m.subgraphs:
        for t in sg.tensors:
            sig = t.shapeSignature
            if sig is not None and len(sig) and sig[0] == -1:
                sig[0] = 1
                n += 1
    fu.write_model(m, str(dst or src))
    return n


def outputs(path: Path, x: np.ndarray) -> np.ndarray:
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError:
        from tensorflow.lite import Interpreter
    it = Interpreter(model_path=str(path))
    it.allocate_tensors()
    it.set_tensor(it.get_input_details()[0]["index"], x)
    it.invoke()
    return it.get_tensor(it.get_output_details()[0]["index"])


def verify(before: Path, after: Path, size: int, n: int = 4) -> float:
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(n):
        x = rng.uniform(0, 255, (1, size, size, 3)).astype(np.float32)
        worst = max(worst, float(np.abs(outputs(before, x) - outputs(after, x)).max()))
    return worst


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model_dir", type=Path)
    a = ap.parse_args(argv)
    f = a.model_dir / "model_fp16.tflite"
    meta_p = a.model_dir / "metadata.json"
    meta = json.loads(meta_p.read_text())
    tmp = f.with_suffix(".pinned.tflite")
    n = pin_batch_one(f, tmp)
    diff = verify(f, tmp, meta["input"]["height"])
    if diff != 0.0:
        tmp.unlink()
        raise SystemExit(f"outputs changed after pinning (max diff {diff}); not replacing the model")
    tmp.replace(f)
    meta.setdefault("files", {})["model_fp16.tflite"] = hashlib.sha256(f.read_bytes()).hexdigest()
    meta["batch_pinned"] = True
    meta_p.write_text(json.dumps(meta, indent=2))
    print(f"pinned batch=1 in {n} tensors; outputs identical; sha256 updated")


if __name__ == "__main__":
    main()
