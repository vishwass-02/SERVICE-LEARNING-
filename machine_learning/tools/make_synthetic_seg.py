"""Fake PlantSeg-style data with known ground truth, to test the severity pipeline without the real download.

    python -m tools.make_synthetic_seg --out /tmp/synth_seg --n 400

Writes images/<id>.jpg, annotations/<id>.png (lesion pixels = class id, else 0 — PlantSeg's format)
and, only because it is synthetic, gt_leaf/<id>.png with the TRUE leaf mask, so we can measure how good the
colour-based leaf pseudo-labels and the final severity estimates are.
Backgrounds include soil, sky-ish greys and green clutter (other leaves) to make leaf masking non-trivial.
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def background(rng: random.Random, size: int) -> Image.Image:
    kind = rng.choice(["soil", "soil", "grey", "clutter"])
    nrng = np.random.default_rng(rng.randint(0, 1 << 30))
    if kind == "soil":
        base = np.array([rng.randint(80, 130), rng.randint(60, 95), rng.randint(40, 70)], dtype=np.float32)
    elif kind == "grey":
        g = rng.randint(120, 200); base = np.array([g, g, g + 5], dtype=np.float32)
    else:
        base = np.array([70, 95, 55], dtype=np.float32)        # dull out-of-focus foliage
    noise = nrng.normal(0, 22, (size // 12, size // 12, 3))
    arr = np.clip(base + np.asarray(Image.fromarray(np.clip(noise + 128, 0, 255).astype(np.uint8)).resize((size, size), Image.BICUBIC),
                                    dtype=np.float32) - 128, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(1.5))
    return im


def sample(rng: random.Random, size: int = 384) -> tuple[Image.Image, np.ndarray, np.ndarray]:
    im = background(rng, size)
    leaf = Image.new("L", (size, size), 0)
    lesion = Image.new("L", (size, size), 0)
    dl, dk = ImageDraw.Draw(leaf), ImageDraw.Draw(lesion)
    cx, cy = size // 2 + rng.randint(-25, 25), size // 2 + rng.randint(-25, 25)
    w, h = rng.randint(110, 165), rng.randint(70, 130)
    dl.ellipse((cx - w, cy - h, cx + w, cy + h), fill=255)
    # Severity varies from almost healthy to heavily diseased.
    target = rng.choice([0.0, 0.02, 0.05, 0.1, 0.2, 0.35, 0.5])
    leaf_area = np.pi * w * h
    painted = 0.0
    kind = rng.choice(["spots", "blotch", "chlorotic"])
    while painted < target * leaf_area:
        r = rng.randint(6, 22) if kind == "spots" else rng.randint(18, 45)
        x, y = cx + rng.randint(-w + r, w - r), cy + rng.randint(-h + r // 2, h - r // 2)
        dk.ellipse((x - r, y - r, x + r, y + r), fill=255)
        painted += np.pi * r * r * 0.8
    leaf_m = np.asarray(leaf) > 0
    lesion_m = (np.asarray(lesion) > 0) & leaf_m
    green = np.array([rng.randint(45, 85), rng.randint(125, 170), rng.randint(40, 75)], dtype=np.float32)
    col = {"spots": [rng.randint(90, 130), rng.randint(60, 85), rng.randint(25, 45)],
           "blotch": [rng.randint(50, 80), rng.randint(40, 60), rng.randint(30, 45)],
           "chlorotic": [rng.randint(170, 205), rng.randint(150, 185), rng.randint(60, 90)]}[kind]
    arr = np.asarray(im, dtype=np.float32).copy()
    tex = np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, 8, arr.shape)
    arr[leaf_m] = np.clip(green + tex[leaf_m], 0, 255)
    arr[lesion_m] = np.clip(np.array(col, dtype=np.float32) + tex[lesion_m], 0, 255)
    img = Image.fromarray(arr.astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    return img, leaf_m, lesion_m


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    for sub in ("images", "annotations", "gt_leaf"):
        (a.out / sub).mkdir(parents=True, exist_ok=True)
    for i in range(a.n):
        img, leaf, lesion = sample(rng)
        name = f"synth_{i:04d}"
        img.save(a.out / "images" / f"{name}.jpg", quality=90)
        Image.fromarray((lesion * 7).astype(np.uint8)).save(a.out / "annotations" / f"{name}.png")   # class id 7 = arbitrary disease
        Image.fromarray(leaf.astype(np.uint8) * 255).save(a.out / "gt_leaf" / f"{name}.png")
    print(f"wrote {a.n} synthetic PlantSeg-style samples to {a.out}")


if __name__ == "__main__":
    main()
