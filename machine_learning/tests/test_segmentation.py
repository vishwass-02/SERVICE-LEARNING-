"""Severity pipeline: pseudo-labels, builder pairing, severity rule (no TensorFlow needed)."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from segmentation.build_seg_dataset import find_pairs  # noqa: E402
from segmentation.pseudo_labels import BG, IGNORE, LEAF, LESION, leaf_labels, severity_from_labels  # noqa: E402


def leaf_scene(clutter=False):
    im = Image.new("RGB", (200, 200), (110, 85, 60))                 # soil
    d = ImageDraw.Draw(im)
    if clutter:
        d.ellipse((150, 150, 230, 230), fill=(70, 150, 60))           # another leaf in a corner
    d.ellipse((40, 50, 160, 150), fill=(60, 150, 55))                 # the leaf
    lesion = Image.new("L", (200, 200), 0)
    ImageDraw.Draw(lesion).ellipse((80, 80, 110, 110), fill=255)
    les = np.asarray(lesion) > 0
    a = np.asarray(im).copy(); a[les] = (110, 75, 35)
    return a, les


def test_lesion_kept_soil_background_leaf_labelled():
    a, les = leaf_scene()
    lab = leaf_labels(a, les)
    assert lab[95, 95] == LESION and lab[60, 100] == LEAF and lab[5, 5] == BG


def test_lesion_edges_ignored():
    a, les = leaf_scene()
    lab = leaf_labels(a, les, edge_px=2)
    ring = lab[80:111, 80:111]
    assert (ring == IGNORE).any()


def test_other_foliage_not_labelled_leaf():
    a, les = leaf_scene(clutter=True)
    lab = leaf_labels(a, les)
    assert lab[185, 185] == IGNORE                                    # separate green region: unknown, not "leaf"


def test_severity_rule():
    lab = np.zeros((100, 100), np.uint8)
    lab[20:80, 20:80] = LEAF; lab[40:50, 40:50] = LESION
    assert abs(severity_from_labels(lab) - 100 * 100 / 3600) < 1e-6
    assert severity_from_labels(np.zeros((100, 100), np.uint8)) is None


def test_find_pairs_matches_plantseg_layout(tmp_path):
    for split in ("train", "test"):
        (tmp_path / "images" / split).mkdir(parents=True); (tmp_path / "annotations" / split).mkdir(parents=True)
        Image.new("RGB", (40, 40)).save(tmp_path / "images" / split / f"a_{split}.jpg")
        Image.new("L", (40, 40)).save(tmp_path / "annotations" / split / f"a_{split}.png")
    Image.new("RGB", (40, 40)).save(tmp_path / "images" / "train" / "no_mask.jpg")
    pairs = find_pairs(tmp_path)
    assert sorted((p[0].name, p[2]) for p in pairs) == [("a_test.jpg", "test"), ("a_train.jpg", "train")]
