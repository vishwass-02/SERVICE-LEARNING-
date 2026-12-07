"""Unit tests for the pipeline maths and data rules (no TensorFlow needed).

    cd machine_learning && python -m pytest tests -q
"""
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import (UnionFind, class_map_hash, class_names, crop_mask_logits, dhash, ece, fit_temperature, hamming,  # noqa: E402
                      hashes_to_array, leaf_mask, load_class_map, near_duplicate_pairs, randomize_background, softmax)
from preprocessing.build_dataset import build_index, classify_path  # noqa: E402


def leaf(seed=0, bg=(170, 170, 170)):
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (256, 256), bg)
    d = ImageDraw.Draw(im)
    d.ellipse((40, 60, 216, 196), fill=(60, 140, 60))
    for _ in range(12):
        x, y = rng.integers(70, 190, 2)
        d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(110, 70, 30))
    return im


def test_class_map_is_consistent():
    cm = load_class_map()
    names = class_names(cm)
    assert len(names) == 21 and len(set(names)) == 21
    assert [c["index"] for c in sorted(cm["classes"], key=lambda c: c["index"])] == list(range(21))
    assert len(class_map_hash()) == 16


def test_dhash_finds_reencoded_copy_but_not_different_leaf():
    a = leaf(1)
    b = a.resize((230, 230)).convert("RGB")
    c = leaf(2)
    H = hashes_to_array([dhash(a), dhash(b), dhash(c)])
    assert hamming(H[0], H[1]) <= 8
    assert hamming(H[0], H[2]) > hamming(H[0], H[1])


def test_near_duplicate_pairs_matches_brute_force():
    rng = np.random.default_rng(0)
    H = rng.integers(0, 2**63, size=(300, 4), dtype=np.int64).astype(np.uint64)
    H[10] = H[5]
    H[20] = H[5]; H[20, 0] ^= np.uint64(0b111)                 # exact copy and a 3-bit near copy
    pairs = set(near_duplicate_pairs(H, 4, block=64))
    brute = {(i, j) for i in range(300) for j in range(i + 1, 300) if hamming(H[i], H[j]) <= 4}
    assert pairs == brute and (5, 10) in pairs and (5, 20) in pairs


def test_union_find_groups():
    uf = UnionFind(5)
    uf.union(0, 3); uf.union(3, 4)
    assert uf.find(4) == uf.find(0) != uf.find(1)


def test_leaf_mask_and_background_randomisation():
    a = np.asarray(leaf(3, bg=(10, 10, 10)))
    m = leaf_mask(a)
    assert abs(m.mean() - np.pi * 88 * 68 / 256**2) < 0.03       # the ellipse covers 28.7% of the image
    assert m[128, 128] and not m[5, 5]
    b = randomize_background(a, seed=1)
    assert np.array_equal(b[m], a[m])                            # leaf and lesions untouched
    assert np.abs(b[~m].astype(int) - a[~m].astype(int)).mean() > 20   # black backdrop replaced


def test_folder_matching_rules():
    cm = load_class_map()
    idx = build_index(cm)
    skip = {"grayscale", "segmented", "augmented"}
    assert classify_path("ds_plantvillage", Path("color/Tomato___Early_blight/x.jpg"), idx, skip) == ("train", "tomato_early_blight")
    assert classify_path("ds_plantvillage", Path("grayscale/Tomato___Early_blight/x.jpg"), idx, skip) is None
    assert classify_path("ds_plantdoc", Path("test/Tomato Early blight leaf/x.jpg"), idx, skip) == ("field", "tomato_early_blight")
    assert classify_path("ds_plantdoc", Path("train/Tomato Early blight leaf/x.jpg"), idx, skip) == ("train", "tomato_early_blight")
    assert classify_path("ds_rice_bd5", Path("Narrow Brown Spot/x.jpg"), idx, skip) == ("unsupported", "")
    assert classify_path("ds_rice_sethy", Path("BrownSpot/x.jpg"), idx, skip) == ("train", "rice_brown_spot")   # case/space-insensitive
    assert classify_path("ds_local_unsupported", Path("anything/x.jpg"), idx, skip) == ("unsupported", "")


def test_temperature_scaling_reduces_overconfidence():
    rng = np.random.default_rng(0)
    n, k = 4000, 5
    y = rng.integers(0, k, n)
    logits = rng.normal(0, 1, (n, k))
    logits[np.arange(n), y] += 1.5                              # informative but noisy
    logits *= 4                                                 # then made overconfident
    t = fit_temperature(logits, y)
    assert t > 1.5                                              # softens the overconfident logits
    assert ece(softmax(logits, t), y) < ece(softmax(logits), y) / 2


def test_crop_mask_keeps_only_selected_crop():
    names = class_names(load_class_map())
    logits = np.zeros((1, len(names))); logits[0, names.index("rice_blast")] = 9
    masked = crop_mask_logits(logits, ["tomato"], names)
    p = softmax(masked)
    assert names[int(p.argmax())].startswith("tomato_")
    assert p[0, [i for i, n in enumerate(names) if not n.startswith("tomato_")]].sum() == pytest.approx(0, abs=1e-9)
