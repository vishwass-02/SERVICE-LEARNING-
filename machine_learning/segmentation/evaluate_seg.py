"""Evaluate the severity U-Net.

    python -m segmentation.evaluate_seg --run runs/unet_v1 --data datasets/seg_processed [--gt-leaf <dir>]

Reports (test split):
  * IoU per class and lesion Dice on labelled pixels (lesion = PlantSeg ground truth; leaf/background = pseudo-labels)
  * severity error: predicted % vs % from the label mask. With --gt-leaf (synthetic data only) also vs TRUE severity
  * share of images whose severity band (generic provisional bands) matches
  * charts: severity scatter, example overlays
Project targets (not in the SRS, set here): lesion IoU >= 0.50 and severity MAE <= 5 percentage points.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402
from PIL import Image  # noqa: E402

from segmentation.train_unet import IGNORE, MaskedAcc, MaskedLoss  # noqa: E402

TARGETS = {"lesion_iou": 0.50, "severity_mae_pts": 5.0}
BANDS = [(5, "low"), (25, "moderate"), (100, "high")]
MIN_LEAF_FRACTION = 0.03
MIN_HEALTHY_FRACTION = 0.005     # same rule as the backend: no % without some healthy leaf in view


def band(p: float | None) -> str | None:
    if p is None:
        return None
    return next(b for m, b in BANDS if p <= m)


def severity(mask: np.ndarray) -> float | None:
    lesion, leaf = int((mask == 2).sum()), int((mask == 1).sum())
    if lesion + leaf < MIN_LEAF_FRACTION * mask.size or leaf < MIN_HEALTHY_FRACTION * mask.size:
        return None
    return 100.0 * lesion / (lesion + leaf)


def centre(arr: np.ndarray, img: int, nearest: bool) -> np.ndarray:
    h, w = arr.shape[:2]
    s = min(h, w)
    a = arr[(h - s) // 2:(h - s) // 2 + s, (w - s) // 2:(w - s) // 2 + s]
    t = tf.convert_to_tensor(a if a.ndim == 3 else a[..., None])
    r = tf.image.resize(tf.cast(t, tf.float32), (img, img), method="nearest" if nearest else "bilinear").numpy()
    return r if a.ndim == 3 else r[..., 0].astype(np.uint8)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=Path("datasets/seg_processed"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--gt-leaf", type=Path, help="folder of true leaf masks (synthetic data only)")
    a = ap.parse_args(argv)
    out = a.run / "eval"; out.mkdir(exist_ok=True)
    info = json.loads((a.run / "train_info.json").read_text())
    img = info["img"]
    model = keras.models.load_model(a.run / "model.keras", compile=False,
                                    custom_objects={"MaskedLoss": MaskedLoss, "MaskedAcc": MaskedAcc})
    rows = [r for r in csv.DictReader(open(a.data / "manifest.csv")) if r["split"] == a.split]

    inter = np.zeros(3); union = np.zeros(3); dice_num = dice_den = 0.0
    sev_pred, sev_label, sev_true, examples = [], [], [], []
    for i in range(0, len(rows), 32):
        chunk = rows[i:i + 32]
        xs = np.stack([centre(np.asarray(Image.open(a.data / "images" / f"{r['id']}.jpg").convert("RGB")), img, False) for r in chunk])
        preds = model.predict(xs, verbose=0).argmax(-1).astype(np.uint8)
        for r, x, p in zip(chunk, xs, preds):
            y = centre(np.asarray(Image.open(a.data / "masks" / f"{r['id']}.png")), img, True)
            valid = y != IGNORE
            for c in range(3):
                inter[c] += ((p == c) & (y == c) & valid).sum()
                union[c] += (((p == c) | (y == c)) & valid).sum()
            dice_num += 2 * ((p == 2) & (y == 2) & valid).sum()
            dice_den += ((p == 2) & valid).sum() + ((y == 2) & valid).sum()
            sev_pred.append(severity(p)); sev_label.append(severity(y))
            if a.gt_leaf:
                src = Path(r["source"]).stem
                tl = np.asarray(Image.open(a.gt_leaf / f"{src}.png").convert("L").resize(
                    (int(r["width"]), int(r["height"])), Image.NEAREST)) > 0
                tl = centre(tl.astype(np.uint8), img, True) > 0
                truth = np.where(y == 2, 2, np.where(tl, 1, 0)).astype(np.uint8)
                sev_true.append(severity(truth))
            if len(examples) < 8:
                examples.append((x, y, p))

    iou = (inter / np.maximum(union, 1)).round(4)

    def err(pred, ref):
        pairs = [(p, t) for p, t in zip(pred, ref) if p is not None and t is not None]
        if not pairs:
            return None
        d = np.array([abs(p - t) for p, t in pairs])
        bands_ok = np.mean([band(p) == band(t) for p, t in pairs])
        return {"n": len(pairs), "mae_pts": round(float(d.mean()), 2), "median_pts": round(float(np.median(d)), 2),
                "within_5_pts": round(float((d <= 5).mean()), 3), "band_agreement": round(float(bands_ok), 3),
                "corr": round(float(np.corrcoef(*zip(*pairs))[0, 1]), 3) if len(pairs) > 2 else None}

    m = {"run": str(a.run), "split": a.split, "n_images": len(rows), "img": img, "encoder": info["encoder"],
         "iou": {"background": iou[0], "leaf": iou[1], "lesion": iou[2]}, "mean_iou": round(float(iou.mean()), 4),
         "lesion_dice": round(dice_num / max(dice_den, 1), 4),
         "severity_vs_labels": err(sev_pred, sev_label),
         "severity_vs_true": err(sev_pred, sev_true) if sev_true else None,
         "no_leaf_found": int(sum(p is None for p in sev_pred))}
    ref = m["severity_vs_true"] or m["severity_vs_labels"] or {}
    m["targets"] = {"lesion IoU >= 0.50": {"value": m["iou"]["lesion"], "pass": m["iou"]["lesion"] >= TARGETS["lesion_iou"]},
                    "severity MAE <= 5 pts": {"value": ref.get("mae_pts"), "pass": ref.get("mae_pts") is not None and ref["mae_pts"] <= TARGETS["severity_mae_pts"]}}

    pairs = [(t, p) for p, t in zip(sev_pred, sev_true or sev_label) if p is not None and t is not None]
    if pairs:
        fig, ax = plt.subplots(figsize=(4.6, 4.6))
        ax.scatter(*zip(*pairs), s=10, alpha=0.6, color="#14532D")
        ax.plot([0, 100], [0, 100], "k--", lw=1)
        for b in (5, 25):
            ax.axhline(b, color="#B45309", lw=0.6, ls=":"); ax.axvline(b, color="#B45309", lw=0.6, ls=":")
        ax.set_xlabel("Reference severity (%)" + (" — true" if sev_true else " — from labels")); ax.set_ylabel("Predicted severity (%)")
        ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.set_title("Visible leaf damage")
        fig.tight_layout(); fig.savefig(out / "severity_scatter.png", dpi=130); plt.close(fig)
    if examples:
        pal = np.array([[30, 30, 30], [40, 180, 80], [220, 40, 40]], dtype=np.uint8)
        fig, axes = plt.subplots(len(examples), 3, figsize=(6.6, 2.2 * len(examples)))
        for row, (x, y, p) in zip(np.atleast_2d(axes), examples):
            yl = np.where(y[..., None] == IGNORE, np.array([200, 190, 0], np.uint8), pal[np.minimum(y, 2)])
            for ax, im, t in zip(row, (x.astype(np.uint8), yl, pal[p]), ("Image", "Label (yellow = ignored)", f"Predicted · {severity(p) or 0:.1f}%")):
                ax.imshow(im); ax.set_title(t, fontsize=8); ax.axis("off")
        fig.tight_layout(); fig.savefig(out / "examples.png", dpi=110); plt.close(fig)

    (out / "metrics.json").write_text(json.dumps(m, indent=2, default=float))
    L = [f"# Severity segmentation — {info['encoder']} @ {img}px ({a.split}, {len(rows)} images)", "",
         "| Target | Value | Pass |", "|---|---|---|"]
    for k, v in m["targets"].items():
        L.append(f"| {k} | {v['value']} | {'✅' if v['pass'] else '❌'} |")
    L += ["", f"IoU — background {iou[0]:.3f} · leaf {iou[1]:.3f} · lesion {iou[2]:.3f} · lesion Dice {m['lesion_dice']:.3f}", ""]
    for name in ("severity_vs_true", "severity_vs_labels"):
        e = m[name]
        if e:
            L.append(f"**{name.replace('_', ' ')}**: MAE {e['mae_pts']} pts, median {e['median_pts']}, within 5 pts {e['within_5_pts']:.0%}, "
                     f"band agreement {e['band_agreement']:.0%}, correlation {e['corr']} (n={e['n']})")
    L += ["", "Leaf/background labels are colour-based pseudo-labels, so 'vs labels' errors include label noise. "
          "Lesion labels are PlantSeg ground truth.", "", "Charts: `severity_scatter.png`, `examples.png`."]
    (out / "report.md").write_text("\n".join(L) + "\n")
    print((out / "report.md").read_text())
    return m


if __name__ == "__main__":
    main()
