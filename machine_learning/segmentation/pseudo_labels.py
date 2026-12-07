"""Colour-based leaf masks used as *training labels* for the healthy-leaf class.

PlantSeg marks diseased pixels only; everything else (healthy leaf and background) is 0. Severity needs the leaf area too,
so the healthy-leaf label is generated from colour and combined with PlantSeg's real lesion masks:

    lesion (2)      = PlantSeg annotation > 0                       (ground truth)
    leaf (1)        = confidently vegetation by colour, not lesion  (pseudo-label)
    background (0)  = confidently not vegetation, not lesion        (pseudo-label)
    ignore (255)    = colour is ambiguous, or a thin ring around lesion edges (polygon annotations are approximate)

Ignored pixels contribute nothing to the loss, so wrong guesses in hard regions don't teach the model mistakes.
These heuristics are NOT used at inference — the trained U-Net is.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

BG, LEAF, LESION, IGNORE = 0, 1, 2, 255


def _hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    hsv = np.asarray(Image.fromarray(rgb).convert("HSV"), dtype=np.float32) / 255.0
    return hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]


def vegetation_scores(rgb: np.ndarray) -> np.ndarray:
    """Higher = more plant-like. Excess-green index plus a yellow/olive allowance (chlorotic tissue is still leaf)."""
    x = rgb.astype(np.float32) / 255.0
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    s = r + g + b + 1e-6
    exg = 2 * (g / s) - (r / s) - (b / s)                 # excess green on chromaticity, roughly −1..2
    h, sat, val = _hsv(rgb)
    yellowish = ((h > 40) & (h < 75) & (sat > 0.25) & (val > 0.25)).astype(np.float32) * 0.12
    return exg + yellowish


def leaf_labels(rgb: np.ndarray, lesion: np.ndarray, hi: float = 0.40, lo: float = 0.15, edge_px: int = 2,
                centre_frac: float = 0.2) -> np.ndarray:
    """3-class label map (uint8) from an RGB image and a boolean lesion mask.

    Colour cannot tell the photographed leaf from other foliage behind it, so a spatial rule decides:
    vegetation regions connected to a lesion, or covering the centre of the frame (where the farmer aims),
    are labelled leaf; other green regions are IGNORED rather than guessed.
    """
    score = vegetation_scores(rgb)
    # Light smoothing so isolated specks don't flip classes.
    score = np.asarray(Image.fromarray(((score + 1) * 80).clip(0, 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5)),
                       dtype=np.float32) / 80 - 1
    lab = np.full(rgb.shape[:2], IGNORE, dtype=np.uint8)
    veg = (score >= hi) | lesion
    comps, n = ndimage.label(veg)
    keep = np.zeros(n + 1, dtype=bool)
    if n:
        keep[np.unique(comps[lesion])] = True                       # regions carrying a lesion
        h, w = veg.shape
        ch, cw = int(h * centre_frac), int(w * centre_frac)
        keep[np.unique(comps[h // 2 - ch // 2:h // 2 + ch // 2 + 1, w // 2 - cw // 2:w // 2 + cw // 2 + 1])] = True
        keep[0] = False
    main_leaf = keep[comps]
    lab[(score >= hi) & main_leaf] = LEAF
    lab[score <= lo] = BG
    if edge_px > 0 and lesion.any():
        m = Image.fromarray(lesion.astype(np.uint8) * 255)
        grown = np.asarray(m.filter(ImageFilter.MaxFilter(2 * edge_px + 1))) > 0
        shrunk = np.asarray(m.filter(ImageFilter.MinFilter(2 * edge_px + 1))) > 0
        lab[grown & ~shrunk] = IGNORE
        lab[shrunk] = LESION
    else:
        lab[lesion] = LESION
    return lab


def severity_from_labels(lab: np.ndarray) -> float | None:
    """% of visible leaf area that is diseased; None if too little leaf is visible to say."""
    lesion = int((lab == LESION).sum())
    leaf = int((lab == LEAF).sum())
    total = lesion + leaf
    if total < 0.03 * lab.size:
        return None
    return 100.0 * lesion / total
