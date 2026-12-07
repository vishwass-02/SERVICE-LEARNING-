"""Shared helpers for the ML pipeline: paths, class map, image hashing, leaf masks, calibration maths.

Kept free of TensorFlow so preprocessing and tests run without it.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

ML_DIR = Path(__file__).resolve().parent
REPO_DIR = ML_DIR.parent
CLASS_MAP_PATH = ML_DIR / "datasets" / "class_map.json"
IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# ---------------------------------------------------------------- class map

def load_class_map(path: Path = CLASS_MAP_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def class_map_hash(path: Path = CLASS_MAP_PATH) -> str:
    """Hash of the class order only, so cosmetic edits don't invalidate a model but reordering does."""
    cm = load_class_map(path)
    order = [c["disease_id"] for c in sorted(cm["classes"], key=lambda c: c["index"])]
    return hashlib.sha256(json.dumps(order).encode()).hexdigest()[:16]


def class_names(cm: dict) -> list[str]:
    return [c["disease_id"] for c in sorted(cm["classes"], key=lambda c: c["index"])]


def crop_of(disease_id: str) -> str:
    return disease_id.split("_", 1)[0]


def norm_name(s: str) -> str:
    """Folder names differ in spaces/underscores/case between dataset versions."""
    return "".join(ch for ch in s.lower() if ch.isalnum())


# ---------------------------------------------------------------- hashing

HASH_SIZE = 16          # 16x16 = 256-bit dHash. 8x8 (64-bit) merges different leaves on plain backdrops.
HASH_WORDS = HASH_SIZE * HASH_SIZE // 64


def dhash(img: Image.Image, size: int = HASH_SIZE) -> str:
    """256-bit difference hash as hex. Robust to resizing/re-encoding, not to rotation."""
    g = np.asarray(img.convert("L").resize((size + 1, size), Image.BILINEAR), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return np.packbits(bits).tobytes().hex()


def hashes_to_array(hexes: list[str]) -> np.ndarray:
    """(n, HASH_WORDS) uint64 array for fast Hamming distances."""
    if not hexes:
        return np.zeros((0, HASH_WORDS), dtype=np.uint64)
    return np.frombuffer(b"".join(bytes.fromhex(h) for h in hexes), dtype=">u8").astype(np.uint64).reshape(len(hexes), -1)


def hamming(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.bitwise_count(a ^ b).sum(axis=-1)


def near_duplicate_pairs(hashes: np.ndarray, max_dist: int, block: int = 512) -> list[tuple[int, int]]:
    """All index pairs (i<j) with Hamming distance <= max_dist. Blocked brute force; a few minutes for 60k on CPU."""
    h = hashes.astype(np.uint64)
    pairs: list[tuple[int, int]] = []
    for start in range(0, len(h), block):
        a = h[start:start + block]
        d = hamming(a[:, None, :], h[None, :, :])
        ii, jj = np.nonzero(d <= max_dist)
        ii = ii + start
        keep = ii < jj
        pairs.extend(zip(ii[keep].tolist(), jj[keep].tolist()))
    return pairs


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


# ---------------------------------------------------------------- leaf mask / background

def leaf_mask(rgb: np.ndarray) -> np.ndarray:
    """Rough foreground mask for lab images on plain grey/black backgrounds (PlantVillage style).

    Leaf tissue (green, yellow, brown lesions) is saturated; the backdrop is not.
    Not meant for field photos with cluttered backgrounds.
    """
    hsv = np.asarray(Image.fromarray(rgb).convert("HSV"), dtype=np.float32) / 255.0
    s, v = hsv[..., 1], hsv[..., 2]
    mask = (s > 0.18) & (v > 0.12)
    # Fill interior holes (dark or grey lesions) by span-filling rows and columns and keeping
    # only pixels inside both spans. Works for roughly convex leaves; good enough for a lab backdrop.
    return mask | (_span_fill(mask) & _span_fill(mask.T).T)


def _span_fill(mask: np.ndarray) -> np.ndarray:
    out = np.zeros_like(mask)
    for r in range(mask.shape[0]):
        cols = np.flatnonzero(mask[r])
        if cols.size:
            out[r, cols[0]:cols[-1] + 1] = True
    return out


_BG_PALETTE = np.array([
    [92, 74, 58], [120, 96, 72], [70, 60, 50],      # soils
    [64, 92, 52], [96, 120, 70], [40, 60, 36],      # foliage
    [150, 150, 145], [60, 60, 60], [190, 180, 160], # concrete / shade / dry grass
], dtype=np.float32)


def randomize_background(rgb: np.ndarray, seed: int) -> np.ndarray:
    """Replace the plain lab backdrop with a random textured background, so a class
    cannot be learned from its background colour (e.g. PlantVillage corn rust on black)."""
    rng = np.random.default_rng(seed)
    mask = leaf_mask(rgb)
    if mask.mean() < 0.05 or mask.mean() > 0.97:      # mask failed — leave image untouched
        return rgb
    base = _BG_PALETTE[rng.integers(len(_BG_PALETTE))]
    h, w = mask.shape
    noise = rng.normal(0, 18, size=(h // 8 + 1, w // 8 + 1, 3)).astype(np.float32)
    noise = np.asarray(Image.fromarray(np.clip(noise + 128, 0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC),
                       dtype=np.float32) - 128
    bg = np.clip(base + noise, 0, 255)
    out = np.where(mask[..., None], rgb.astype(np.float32), bg)
    return out.astype(np.uint8)


# ---------------------------------------------------------------- calibration maths (numpy)

def softmax(logits: np.ndarray, t: float = 1.0) -> np.ndarray:
    z = logits / t
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def nll(logits: np.ndarray, y: np.ndarray, t: float) -> float:
    p = softmax(logits, t)
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1)).mean())


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """Temperature scaling (Guo et al., 2017): one scalar T minimising validation NLL."""
    grid = np.exp(np.linspace(np.log(0.25), np.log(10), 400))
    losses = [nll(logits, y, t) for t in grid]
    best = float(grid[int(np.argmin(losses))])
    lo, hi = best / 1.05, best * 1.05                 # golden-section refine
    for _ in range(40):
        m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        if nll(logits, y, m1) < nll(logits, y, m2):
            hi = m2
        else:
            lo = m1
    return round((lo + hi) / 2, 4)


def ece(probs: np.ndarray, y: np.ndarray, bins: int = 15) -> float:
    conf, pred = probs.max(1), probs.argmax(1)
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(total)


def crop_mask_logits(logits: np.ndarray, crops: list[str], names: list[str]) -> np.ndarray:
    """Production restricts predictions to the crop the farmer selected (SRS §2.4). Mirror that in evaluation."""
    out = np.full_like(logits, -1e9)
    class_crops = np.array([crop_of(n) for n in names])
    for i, c in enumerate(crops):
        m = class_crops == c
        out[i, m] = logits[i, m]
    return out
