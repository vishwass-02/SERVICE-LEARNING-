"""Generate a small fake dataset with the same folder layout as the real downloads.

Used only to test the pipeline end-to-end without the real data or a GPU:
    python -m tools.make_synthetic --out /tmp/synth_raw --per-class 40

It deliberately includes the traps the real data has: grayscale copies to skip, a corrupt file,
a tiny image, re-encoded near-duplicates, corn rust on a black background, PlantDoc train/test folders,
and an "unsupported" pool.
"""
from __future__ import annotations

import argparse
import colorsys
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import class_names, load_class_map  # noqa: E402

LEAF = {"tomato": (60, 140, 60), "potato": (80, 150, 70), "rice": (110, 170, 60), "maize": (90, 160, 80), "chilli": (50, 130, 50)}


def leaf_image(cls_idx: int, crop: str, healthy: bool, rng: random.Random, bg: str, size: int = 320) -> Image.Image:
    if bg == "grey":
        g = rng.randint(150, 200); im = Image.new("RGB", (size, size), (g, g, g))
    elif bg == "black":
        im = Image.new("RGB", (size, size), (8, 8, 8))
    else:                                            # cluttered "field" background
        arr = np.random.default_rng(rng.randint(0, 1 << 30)).integers(40, 160, (size // 16, size // 16, 3), dtype=np.uint8)
        im = Image.fromarray(arr).resize((size, size), Image.BICUBIC).filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(im)
    cx, cy = size // 2 + rng.randint(-20, 20), size // 2 + rng.randint(-20, 20)
    w, h = rng.randint(100, 140), rng.randint(60, 90) if crop in ("rice", "maize") else rng.randint(90, 130)
    base = tuple(min(255, max(0, c + rng.randint(-15, 15))) for c in LEAF[crop])
    d.ellipse((cx - w, cy - h, cx + w, cy + h), fill=base)
    d.line((cx - w, cy, cx + w, cy), fill=(170, 210, 140), width=3)
    if not healthy:                                  # class-specific lesion colour, size and count
        hue = (cls_idx * 0.137) % 1.0
        col = tuple(int(255 * c) for c in colorsys.hsv_to_rgb(hue, 0.75, 0.55))
        n, r = 6 + (cls_idx * 5) % 22, 4 + (cls_idx * 3) % 14
        for _ in range(n):
            x, y = cx + rng.randint(-w + 20, w - 20), cy + rng.randint(-h + 15, h - 15)
            rr = max(3, r + rng.randint(-3, 3))
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=col, outline=(40, 30, 20))
    return im.rotate(rng.randint(-25, 25), fillcolor=im.getpixel((2, 2)))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per-class", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    cm = load_class_map()
    names = class_names(cm)
    count = 0

    def save(im: Image.Image, path: Path, q: int = 90) -> None:
        nonlocal count
        path.parent.mkdir(parents=True, exist_ok=True)
        im.save(path, "JPEG", quality=q)
        count += 1

    for c in cm["classes"]:
        idx, did = c["index"], c["disease_id"]
        crop, healthy = did.split("_", 1)[0], did.endswith("_healthy")
        for ds, folder in c["sources"].items():
            if ds == "ds_plantvillage":
                root, bg = a.out / ds / "color" / folder, ("black" if did == "maize_common_rust" else "grey")
            elif ds == "ds_plantdoc":
                root, bg = a.out / ds / "train" / folder, "field"
            else:
                root, bg = a.out / ds / folder, "field"
            n = a.per_class if ds == "ds_plantvillage" or len(c["sources"]) == 1 else max(12, a.per_class // 2)
            for i in range(n):
                im = leaf_image(idx, crop, healthy, rng, bg)
                save(im, root / f"{did}_{i}.jpg")
                if i % 10 == 0:                      # near-duplicate: re-encoded + slightly resized copy
                    save(im.resize((300, 300)), root / f"{did}_{i}_copy.jpg", q=70)
            if ds == "ds_plantdoc":                  # PlantDoc test split → field test only
                for i in range(6):
                    save(leaf_image(idx, crop, healthy, rng, "field"), a.out / ds / "test" / folder / f"{did}_t{i}.jpg")
            if ds == "ds_plantvillage" and idx == 1:   # grayscale variant that must be skipped
                save(leaf_image(idx, crop, healthy, rng, "grey").convert("L").convert("RGB"),
                     a.out / ds / "grayscale" / folder / "g0.jpg")

    for ds, folders in cm["unsupported_sources"].items():
        if ds.startswith("_") or ds == "ds_local_unsupported":
            continue
        for folder in folders[:2]:
            for i in range(8):
                crop = "tomato" if "tomato" in folder.lower() else rng.choice(list(LEAF))
                save(leaf_image(30 + i, crop, False, rng, "grey" if ds == "ds_plantvillage" else "field"),
                     a.out / ds / ("color" if ds == "ds_plantvillage" else "") / folder / f"u{i}.jpg")
    for i in range(15):                              # non-plant junk the app may be pointed at
        arr = np.random.default_rng(i).integers(0, 255, (200, 260, 3), dtype=np.uint8)
        save(Image.fromarray(arr), a.out / "ds_local_unsupported" / "misc" / f"junk{i}.jpg")
    for i, did in enumerate(names[:4]):              # a few "local field" photos
        for j in range(3):
            save(leaf_image(names.index(did), did.split("_")[0], did.endswith("healthy"), rng, "field"),
                 a.out / "ds_local_field" / did / f"f{j}.jpg")

    bad = a.out / "ds_plantvillage" / "color" / "Tomato___healthy"
    (bad / "corrupt.jpg").write_bytes(b"\xff\xd8\xff not really a jpeg")
    Image.new("RGB", (60, 60), (0, 128, 0)).save(bad / "tiny.jpg")
    print(f"wrote {count} images (+1 corrupt, +1 tiny) to {a.out}")


if __name__ == "__main__":
    main()
