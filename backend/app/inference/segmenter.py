"""Severity from a U-Net segmentation model (exported by machine_learning/segmentation/export_seg.py).

severity % = lesion pixels / (leaf + lesion pixels) × 100, from the predicted mask — never from classifier confidence.
Also renders an overlay image (lesions red, leaf outline green) so the farmer can see what was measured.
"""
from __future__ import annotations

from dataclasses import dataclass
import io
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from app.inference.tflite_classifier import ModelLoadError, _interpreter, load_metadata, preprocess

GENERIC_BANDS = [{"band": "low", "max_pct": 5}, {"band": "moderate", "max_pct": 25}, {"band": "high", "max_pct": 100}]


@dataclass
class SeverityResult:
    pct: float | None            # None when too little leaf is visible to measure
    leaf_fraction: float
    mask: np.ndarray             # model-resolution class map (0 bg, 1 leaf, 2 lesion)


def band_for(pct: float | None, bands: list[dict] | None) -> tuple[str | None, bool]:
    """Returns (band, provisional). Disease-specific validated bands win; otherwise the generic provisional ones."""
    if pct is None:
        return None, True
    use, provisional = (bands, False) if bands else (GENERIC_BANDS, True)
    for b in sorted(use, key=lambda b: b["max_pct"]):
        if pct <= b["max_pct"]:
            return b["band"], provisional
    return use[-1]["band"], provisional


class TFLiteSegmenter:
    def __init__(self, model_dir: Path, threads: int = 2):
        self.meta = load_metadata(model_dir)
        if self.meta.get("kind") != "segmenter":
            raise ModelLoadError("metadata kind is not 'segmenter'")
        self.name: str = self.meta["name"]
        self.is_demo = bool(self.meta.get("is_demo", False))
        self.size = int(self.meta["input"]["height"])
        self.stored_short_side = int(self.meta["input"].get("stored_short_side", 320))
        self.min_leaf_fraction = float(self.meta.get("severity", {}).get("min_leaf_fraction", 0.03))
        # A % is only meaningful if some healthy tissue is visible; an all-"lesion" frame is usually not a leaf at all
        # (e.g. bare soil). Fully dead leaves are rare and get "could not measure" rather than a wrong 100%.
        self.min_healthy_fraction = float(self.meta.get("severity", {}).get("min_healthy_fraction", 0.005))
        self._interp = _interpreter(model_dir / "model_fp16.tflite", threads)
        self._interp.allocate_tensors()
        self._in = self._interp.get_input_details()[0]
        self._out = self._interp.get_output_details()[0]
        if list(self._out["shape"][1:]) != [self.size, self.size, 3]:
            raise ModelLoadError(f"unexpected segmenter output shape {self._out['shape']}")
        self._lock = threading.Lock()

    def segment(self, image: Image.Image) -> SeverityResult:
        x = preprocess(image, self.size, self.stored_short_side)[None, ...].astype(np.float32)
        with self._lock:
            self._interp.set_tensor(self._in["index"], x)
            self._interp.invoke()
            logits = self._interp.get_tensor(self._out["index"])[0]
        mask = logits.argmax(-1).astype(np.uint8)
        lesion, leaf = int((mask == 2).sum()), int((mask == 1).sum())
        frac = (lesion + leaf) / mask.size
        too_little = frac < self.min_leaf_fraction or leaf / mask.size < self.min_healthy_fraction
        pct = None if too_little else round(100.0 * lesion / (lesion + leaf), 1)
        return SeverityResult(pct=pct, leaf_fraction=round(frac, 3), mask=mask)


def overlay_jpeg(image: Image.Image, mask: np.ndarray, side: int = 512) -> bytes:
    """Same centre square the model saw, lesions tinted red, leaf outline in green."""
    img = image.convert("RGB")
    s = min(img.size)
    img = img.crop(((img.width - s) // 2, (img.height - s) // 2, (img.width + s) // 2, (img.height + s) // 2)).resize((side, side), Image.BICUBIC)
    m = np.asarray(Image.fromarray(mask).resize((side, side), Image.NEAREST))
    a = np.asarray(img).astype(np.float32)
    lesion = m == 2
    a[lesion] = a[lesion] * 0.4 + np.array([235, 30, 30]) * 0.6
    plant = Image.fromarray(((m > 0) * 255).astype(np.uint8))
    edge = (np.asarray(plant.filter(ImageFilter.MaxFilter(5))) > 0) & ~(np.asarray(plant.filter(ImageFilter.MinFilter(5))) > 0)
    a[edge] = [34, 197, 94]
    buf = io.BytesIO()
    Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(buf, "JPEG", quality=85)
    return buf.getvalue()


_cache: dict[str, TFLiteSegmenter] = {}
_lock = threading.Lock()


def get_segmenter(row: dict) -> TFLiteSegmenter:
    name = row["name"]
    if name not in _cache:
        with _lock:
            if name not in _cache:
                from app.config import get_settings
                s = get_settings()
                _cache[name] = TFLiteSegmenter(s.models_dir / row["artifact_path"], threads=s.inference_threads)
    return _cache[name]


def clear_cache() -> None:
    _cache.clear()
