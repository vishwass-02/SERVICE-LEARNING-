"""Classifier interface and the active-model cache.

The active model is whichever model_versions row has is_active = true:
  * artifact_path is null  → DemoClassifier (placeholder; results flagged is_demo)
  * artifact_path set      → TFLiteClassifier loaded from MODELS_DIR/<artifact_path>
Loaded models are cached by name, so switching the active model in the DB takes effect on the next request.
"""
from dataclasses import dataclass
import hashlib
import threading
from typing import Protocol

from PIL import Image


@dataclass(frozen=True)
class Prediction:
    disease_id: str
    p: float


class Classifier(Protocol):
    name: str
    is_demo: bool

    def predict(self, image: Image.Image, crop_class_ids: list[str]) -> list[Prediction]:
        """Top-3 predictions restricted to the crop the user selected (SRS §2.4), probabilities calibrated."""
        ...


class DemoClassifier:
    """Deterministic stand-in: same image → same output. Results are flagged is_demo everywhere."""

    name = "demo-mock-0"
    is_demo = True

    def predict(self, image: Image.Image, crop_class_ids: list[str]) -> list[Prediction]:
        small = image.resize((32, 32))
        h = int.from_bytes(hashlib.sha256(small.tobytes()).digest()[:8], "big")
        order = sorted(crop_class_ids, key=lambda cid: hashlib.sha256(f"{h}:{cid}".encode()).digest())
        top = 0.42 + (h % 53) / 100                       # 0.42–0.94
        rest = 1 - top
        probs = [top, rest * 0.7, rest * 0.3]
        return [Prediction(cid, round(p, 3)) for cid, p in zip(order[:3], probs)]


_cache: dict[str, Classifier] = {}
_lock = threading.Lock()


def get_classifier(model_row: dict | None = None) -> Classifier:
    """model_row: the active model_versions row (needs name, artifact_path)."""
    if not model_row or not model_row.get("artifact_path"):
        return _cache.setdefault("demo-mock-0", DemoClassifier())
    name = model_row["name"]
    if name not in _cache:
        with _lock:
            if name not in _cache:
                from app.config import get_settings
                from app.inference.tflite_classifier import TFLiteClassifier
                s = get_settings()
                _cache[name] = TFLiteClassifier(s.models_dir / model_row["artifact_path"], threads=s.inference_threads)
    return _cache[name]


def clear_cache() -> None:
    _cache.clear()
    from app.inference import segmenter
    segmenter.clear_cache()
