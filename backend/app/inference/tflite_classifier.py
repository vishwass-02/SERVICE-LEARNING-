"""Runs an exported model (machine_learning/exported_models/<name>/) with LiteRT — no TensorFlow needed.

Preprocessing reproduces the training pipeline exactly:
  1. resize so the short side is `stored_short_side` (PIL bicubic) — what build_dataset stored
  2. centre square crop
  3. bilinear resize to the model size with TensorFlow's default maths (half-pixel centres, no antialias)
  4. float32 RGB 0–255 (normalisation is inside the network)
Then: logits → keep only the selected crop's classes → softmax with the calibrated temperature → top 3.
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from app.inference.classifier import Prediction


class ModelLoadError(RuntimeError):
    pass


def tf_bilinear_resize(arr: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    """Matches tf.image.resize(method='bilinear', antialias=False) — half-pixel centres."""
    in_h, in_w = arr.shape[:2]
    arr = arr.astype(np.float32)

    def coords(out_n: int, in_n: int):
        x = (np.arange(out_n, dtype=np.float32) + 0.5) * (in_n / out_n) - 0.5
        x = np.clip(x, 0, in_n - 1)
        lo = np.floor(x).astype(np.int64)
        hi = np.minimum(lo + 1, in_n - 1)
        return lo, hi, (x - lo).astype(np.float32)

    y0, y1, wy = coords(out_h, in_h)
    x0, x1, wx = coords(out_w, in_w)
    top = arr[y0][:, x0] * (1 - wx)[None, :, None] + arr[y0][:, x1] * wx[None, :, None]
    bot = arr[y1][:, x0] * (1 - wx)[None, :, None] + arr[y1][:, x1] * wx[None, :, None]
    return top * (1 - wy)[:, None, None] + bot * wy[:, None, None]


def preprocess(img: Image.Image, size: int, stored_short_side: int = 256) -> np.ndarray:
    img = img.convert("RGB")
    scale = stored_short_side / min(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.BICUBIC)
    a = np.asarray(img)
    h, w = a.shape[:2]
    s = min(h, w)
    top, left = (h - s) // 2, (w - s) // 2
    a = a[top:top + s, left:left + s]
    return tf_bilinear_resize(a, size, size)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_metadata(model_dir: Path, verify: bool = True) -> dict:
    meta_path = model_dir / "metadata.json"
    if not meta_path.is_file():
        raise ModelLoadError(f"{meta_path} not found")
    meta = json.loads(meta_path.read_text())
    for key in ("name", "classes", "input", "temperature", "confidence_threshold"):
        if key not in meta:
            raise ModelLoadError(f"metadata.json missing '{key}'")
    tfl = model_dir / "model_fp16.tflite"
    if not tfl.is_file():
        raise ModelLoadError(f"{tfl} not found")
    if verify and meta.get("files", {}).get("model_fp16.tflite") not in (None, _sha256(tfl)):
        raise ModelLoadError("model_fp16.tflite checksum does not match metadata.json — corrupted or replaced file")
    return meta


def _interpreter(path: Path, threads: int):
    try:
        from ai_edge_litert.interpreter import Interpreter          # small runtime, used in production
    except ImportError:                                            # fall back to full TensorFlow if installed
        try:
            from tensorflow.lite import Interpreter  # type: ignore
        except ImportError as e:
            raise ModelLoadError("Install ai-edge-litert (or tensorflow) to run trained models") from e
    return Interpreter(model_path=str(path), num_threads=threads)


class TFLiteClassifier:
    def __init__(self, model_dir: Path, threads: int = 2):
        self.meta = load_metadata(model_dir)
        self.name: str = self.meta["name"]
        self.is_demo: bool = bool(self.meta.get("is_demo", False))
        self.classes: list[str] = self.meta["classes"]
        self.size: int = int(self.meta["input"]["height"])
        self.stored_short_side: int = int(self.meta["input"].get("stored_short_side", 256))
        self.temperature: float = float(self.meta["temperature"])
        self._index = {c: i for i, c in enumerate(self.classes)}
        self._interp = _interpreter(model_dir / "model_fp16.tflite", threads)
        self._interp.allocate_tensors()
        self._in = self._interp.get_input_details()[0]
        self._out = self._interp.get_output_details()[0]
        if list(self._in["shape"][1:]) != [self.size, self.size, 3]:
            raise ModelLoadError(f"model input {self._in['shape']} does not match metadata size {self.size}")
        if int(self._out["shape"][-1]) != len(self.classes):
            raise ModelLoadError("model output size does not match number of classes in metadata")
        self._lock = threading.Lock()   # a LiteRT interpreter must not be invoked from two threads at once

    def logits(self, image: Image.Image) -> np.ndarray:
        x = preprocess(image, self.size, self.stored_short_side)[None, ...].astype(np.float32)
        with self._lock:
            self._interp.set_tensor(self._in["index"], x)
            self._interp.invoke()
            return self._interp.get_tensor(self._out["index"])[0].astype(np.float64)

    def predict(self, image: Image.Image, crop_class_ids: list[str]) -> list[Prediction]:
        idx = [self._index[c] for c in crop_class_ids if c in self._index]
        if not idx:
            raise ModelLoadError("model has no classes for this crop")
        z = self.logits(image)[idx] / self.temperature
        z -= z.max()
        p = np.exp(z) / np.exp(z).sum()
        order = np.argsort(-p)[:3]
        return [Prediction(self.classes[idx[i]], round(float(p[i]), 4)) for i in order]
