"""Evaluate a trained run against the SRS targets and pick the confidence threshold.

    python -m evaluation.evaluate --run runs/mnv3s_v1 --data datasets/processed

What it measures (all predictions are restricted to the crop the farmer selected, like production):
  * test (controlled)     macro-F1, per-class report, confusion matrix                 → NFR-1 (≥ 0.90)
  * test_field            same, on images never trained on (PlantDoc test + local)     → NFR-2 (report; target ≥ 0.70)
  * per-source accuracy   reveals when one dataset carries the score
  * calibration           temperature T fitted on val; ECE before/after + reliability   → NFR-4 (≤ 0.05)
  * threshold             trade-off table; chosen threshold = highest val coverage with
                          selective accuracy ≥ --target-precision, also reporting how many
                          unsupported images get rejected                                → NFR-3 (≥ 0.80)
  * shortcut probe        PlantVillage val images with the leaf blanked out — if the model
                          still names a disease from background alone, it learned a shortcut
Writes <run>/eval/metrics.json, report.md and PNG charts.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import (crop_mask_logits, crop_of, ece, fit_temperature, leaf_mask, load_class_map,  # noqa: E402
                      class_names, softmax)

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402
from PIL import Image  # noqa: E402
from sklearn.metrics import classification_report, confusion_matrix, f1_score  # noqa: E402

CROPS = ["tomato", "potato", "rice", "maize", "chilli"]
TARGETS = {"controlled_macro_f1": 0.90, "field_macro_f1": 0.70, "unsupported_rejection": 0.80, "ece": 0.05}


def load_rows(data: Path) -> dict[str, list[dict]]:
    out = defaultdict(list)
    for r in csv.DictReader(open(data / "splits.csv")):
        out[r["split"]].append(r)
    return out


def predict_logits(model: keras.Model, files: list[str], img: int, batch: int = 64) -> np.ndarray:
    if not files:
        return np.zeros((0, model.output_shape[-1]), dtype=np.float32)

    def load(p):
        x = tf.io.decode_jpeg(tf.io.read_file(p), channels=3)
        s = tf.minimum(tf.shape(x)[0], tf.shape(x)[1])
        return tf.image.resize(tf.image.resize_with_crop_or_pad(x, s, s), (img, img))

    ds = tf.data.Dataset.from_tensor_slices(files).map(load, num_parallel_calls=tf.data.AUTOTUNE).batch(batch)
    return model.predict(ds, verbose=0).astype(np.float32)


def predict_arrays(model: keras.Model, arrays: list[np.ndarray], img: int) -> np.ndarray:
    if not arrays:
        return np.zeros((0, model.output_shape[-1]), dtype=np.float32)
    x = np.stack([np.asarray(Image.fromarray(a).resize((img, img))) for a in arrays]).astype(np.float32)
    return model.predict(x, verbose=0, batch_size=64).astype(np.float32)


def report_for(probs: np.ndarray, y: np.ndarray, names: list[str]) -> dict:
    present = sorted(set(y.tolist()) | set(probs.argmax(1).tolist()))
    rep = classification_report(y, probs.argmax(1), labels=present, target_names=[names[i] for i in present],
                                output_dict=True, zero_division=0)
    return {"n": int(len(y)), "accuracy": float((probs.argmax(1) == y).mean()) if len(y) else None,
            "macro_f1": float(f1_score(y, probs.argmax(1), labels=sorted(set(y.tolist())), average="macro", zero_division=0)) if len(y) else None,
            "per_class": {k: {m: round(v, 4) for m, v in d.items()} for k, d in rep.items() if isinstance(d, dict)}}


def plot_confusion(probs: np.ndarray, y: np.ndarray, names: list[str], path: Path, title: str) -> None:
    labels = list(range(len(names)))
    cm = confusion_matrix(y, probs.argmax(1), labels=labels).astype(float)
    with np.errstate(invalid="ignore"):
        cmn = np.nan_to_num(cm / cm.sum(1, keepdims=True))
    fig, ax = plt.subplots(figsize=(11, 9.5))
    ax.imshow(cmn, cmap="Greens", vmin=0, vmax=1)
    ax.set_xticks(labels, names, rotation=90, fontsize=7)
    ax.set_yticks(labels, names, fontsize=7)
    for i in labels:
        for j in labels:
            if cm[i, j]:
                ax.text(j, i, int(cm[i, j]), ha="center", va="center", fontsize=6, color="white" if cmn[i, j] > 0.5 else "black")
    ax.set_xlabel("Predicted"); ax.set_ylabel("True"); ax.set_title(title)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def plot_reliability(p_before: np.ndarray, p_after: np.ndarray, y: np.ndarray, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(5, 5))
    edges = np.linspace(0, 1, 11)
    for probs, label in ((p_before, "before"), (p_after, "after temperature scaling")):
        conf, ok = probs.max(1), probs.argmax(1) == y
        xs, ys = [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (conf > lo) & (conf <= hi)
            if m.sum() >= 3:
                xs.append(conf[m].mean()); ys.append(ok[m].mean())
        ax.plot(xs, ys, "o-", label=label)
    ax.plot([0, 1], [0, 1], "k--", lw=1)
    ax.set_xlabel("Confidence"); ax.set_ylabel("Accuracy"); ax.set_title("Reliability (val)"); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def selective(probs: np.ndarray, y: np.ndarray, t: float) -> tuple[float, float]:
    conf = probs.max(1)
    keep = conf >= t
    cov = float(keep.mean()) if len(y) else 0.0
    acc = float((probs.argmax(1)[keep] == y[keep]).mean()) if keep.any() else float("nan")
    return cov, acc


def unsupported_rejection(logits: np.ndarray, rows: list[dict], names: list[str], temp: float, t: float) -> float:
    """Share of unsupported images answered "Not sure". Images with a known crop are scored under that crop;
    unknown ones under every crop (a farmer could pick any), counting each (image, crop) pair."""
    rejected, total = 0, 0
    for i, r in enumerate(rows):
        crops = [r["crop_hint"]] if r["crop_hint"] in CROPS else CROPS
        for c in crops:
            p = softmax(crop_mask_logits(logits[i:i + 1], [c], names), temp)
            rejected += int(p.max() < t)
            total += 1
    return rejected / total if total else float("nan")


def shortcut_probe(model: keras.Model, rows: list[dict], data: Path, img: int, names: list[str], limit: int = 300) -> dict:
    """Blank the leaf (grey) on PlantVillage val images and see what the model says from background alone."""
    arrays, crops = [], []
    for r in rows:
        if r["source"] != "ds_plantvillage":
            continue
        a = np.asarray(Image.open(data / r["file"]).convert("RGB"))
        m = leaf_mask(a)
        if 0.05 < m.mean() < 0.95:
            b = a.copy(); b[m] = 128
            arrays.append(b); crops.append(crop_of(r["label"]))
        if len(arrays) >= limit:
            break
    if not arrays:
        return {"n": 0}
    logits = crop_mask_logits(predict_arrays(model, arrays, img), crops, names)
    preds = Counter(names[i] for i in logits.argmax(1))
    top, share = preds.most_common(1)[0]
    return {"n": len(arrays), "top_class": top, "top_share": round(share / len(arrays), 3),
            "distribution": dict(preds.most_common(8)),
            "flag": share / len(arrays) > 0.5,
            "note": "Leaf removed, background only. A class winning >50% suggests the model reads the background."}


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=Path("datasets/processed"))
    ap.add_argument("--target-precision", type=float, default=0.95)
    a = ap.parse_args(argv)
    out = a.run / "eval"; out.mkdir(exist_ok=True)

    info = json.loads((a.run / "train_info.json").read_text())
    names = class_names(load_class_map())
    assert names == info["classes"], "class_map.json changed since training — retrain or restore it"
    model = keras.models.load_model(a.run / "model.keras", compile=False)
    img = info["img"]
    rows = load_rows(a.data)

    def run(split: str):
        rs = rows.get(split, [])
        lg = predict_logits(model, [str(a.data / r["file"]) for r in rs], img)
        crops = [crop_of(r["label"]) if r["label"] else r["crop_hint"] for r in rs]
        y = np.array([int(r["class_index"]) for r in rs], dtype=int)
        masked = crop_mask_logits(lg, crops, names) if split != "test_unsupported" else lg
        return rs, lg, masked, y

    va_rows, _, va_m, va_y = run("val")
    te_rows, _, te_m, te_y = run("test")
    fi_rows, _, fi_m, fi_y = run("test_field")
    un_rows, un_raw, _, _ = run("test_unsupported")

    temp = fit_temperature(va_m, va_y) if len(va_y) else 1.0
    P = lambda m, t=temp: softmax(m, t)  # noqa: E731
    va_p0, va_p = softmax(va_m), P(va_m)
    te_p, fi_p = P(te_m), P(fi_m) if len(fi_y) else np.zeros((0, len(names)))

    # Threshold trade-off table
    table, chosen = [], None
    for t in np.round(np.arange(0.30, 0.96, 0.05), 2):
        cov, acc = selective(va_p, va_y, t)
        fcov, facc = selective(fi_p, fi_y, t) if len(fi_y) else (float("nan"), float("nan"))
        rej = unsupported_rejection(un_raw, un_rows, names, temp, t) if un_rows else float("nan")
        table.append({"threshold": float(t), "val_coverage": cov, "val_selective_acc": acc,
                      "field_coverage": fcov, "field_selective_acc": facc, "unsupported_rejected": rej})
        if chosen is None and acc >= a.target_precision:
            chosen = float(t)
    if chosen is None:
        chosen = 0.6
        threshold_note = f"No threshold reached {a.target_precision:.0%} selective accuracy on val; defaulted to 0.60."
    else:
        threshold_note = f"Lowest threshold with ≥{a.target_precision:.0%} selective accuracy on val."
    rej_at = next(r["unsupported_rejected"] for r in table if abs(r["threshold"] - chosen) < 1e-6)

    per_source = defaultdict(lambda: [0, 0])
    for r, ok in zip(te_rows + fi_rows, np.concatenate([te_p.argmax(1) == te_y, fi_p.argmax(1) == fi_y])):
        k = f"{r['split']}:{r['source']}"
        per_source[k][0] += int(ok); per_source[k][1] += 1

    metrics = {
        "run": str(a.run), "arch": info["arch"], "img": img, "weights": info["weights"],
        "class_map_hash": info["class_map_hash"],
        "temperature": temp, "confidence_threshold": chosen, "threshold_note": threshold_note,
        "ece_val_before": round(ece(va_p0, va_y), 4) if len(va_y) else None,
        "ece_val_after": round(ece(va_p, va_y), 4) if len(va_y) else None,
        "val": report_for(va_p, va_y, names),
        "test_controlled": report_for(te_p, te_y, names),
        "test_field": report_for(fi_p, fi_y, names) if len(fi_y) else {"n": 0},
        "unsupported": {"n": len(un_rows), "rejected_at_threshold": rej_at},
        "per_source_accuracy": {k: {"acc": round(c / n, 4), "n": n} for k, (c, n) in sorted(per_source.items())},
        "threshold_table": table,
        "shortcut_probe": shortcut_probe(model, va_rows, a.data, img, names),
    }
    tc, tf_ = metrics["test_controlled"].get("macro_f1"), metrics["test_field"].get("macro_f1")
    metrics["targets"] = {
        "NFR-1 controlled macro-F1 >= 0.90": {"value": tc, "pass": tc is not None and tc >= TARGETS["controlled_macro_f1"]},
        "NFR-2 field macro-F1 (target 0.70)": {"value": tf_, "pass": tf_ is not None and tf_ >= TARGETS["field_macro_f1"]},
        "NFR-3 unsupported rejected >= 0.80": {"value": rej_at, "pass": bool(rej_at == rej_at and rej_at >= TARGETS["unsupported_rejection"])},
        "NFR-4 ECE <= 0.05": {"value": metrics["ece_val_after"], "pass": metrics["ece_val_after"] is not None and metrics["ece_val_after"] <= TARGETS["ece"]},
    }

    plot_confusion(te_p, te_y, names, out / "confusion_test.png", "Test (controlled) — crop-restricted")
    if len(fi_y):
        plot_confusion(fi_p, fi_y, names, out / "confusion_field.png", "Field test — crop-restricted")
    if len(va_y):
        plot_reliability(va_p0, va_p, va_y, out / "reliability_val.png")
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float))
    (out / "report.md").write_text(render_md(metrics, names))
    print((out / "report.md").read_text())
    return metrics


def fmt(v, pct=True):
    if v is None or (isinstance(v, float) and v != v):
        return "—"
    return f"{v * 100:.1f}%" if pct else f"{v:.3f}"


def render_md(m: dict, names: list[str]) -> str:
    L = [f"# Evaluation — {m['arch']} @ {m['img']}px", "",
         "Predictions restricted to the selected crop, as in the app. Field = images from sources never trained on.", "",
         "## SRS targets", "", "| Target | Value | Pass |", "|---|---|---|"]
    for k, v in m["targets"].items():
        L.append(f"| {k} | {fmt(v['value'], 'ECE' not in k) if 'ECE' not in k else fmt(v['value'], False)} | {'✅' if v['pass'] else '❌'} |")
    L += ["", "## Summary", "", "| Split | Images | Accuracy | Macro-F1 |", "|---|---|---|---|"]
    for k in ("val", "test_controlled", "test_field"):
        s = m[k]
        L.append(f"| {k} | {s.get('n', 0)} | {fmt(s.get('accuracy'))} | {fmt(s.get('macro_f1'))} |")
    L += ["", f"Temperature **T = {m['temperature']}**, ECE on val {fmt(m['ece_val_before'], False)} → {fmt(m['ece_val_after'], False)}.",
          f"Confidence threshold **{m['confidence_threshold']}** — {m['threshold_note']} "
          f"At this threshold {fmt(m['unsupported']['rejected_at_threshold'])} of {m['unsupported']['n']} unsupported images are answered \"Not sure\".", "",
          "## Threshold trade-off", "", "| Threshold | Val coverage | Val selective acc | Field coverage | Field selective acc | Unsupported rejected |",
          "|---|---|---|---|---|---|"]
    for r in m["threshold_table"]:
        L.append(f"| {r['threshold']:.2f} | {fmt(r['val_coverage'])} | {fmt(r['val_selective_acc'])} | {fmt(r['field_coverage'])} | "
                 f"{fmt(r['field_selective_acc'])} | {fmt(r['unsupported_rejected'])} |")
    L += ["", "## Accuracy by source", "", "| Split:source | Accuracy | Images |", "|---|---|---|"]
    for k, v in m["per_source_accuracy"].items():
        L.append(f"| {k} | {fmt(v['acc'])} | {v['n']} |")
    sp = m["shortcut_probe"]
    L += ["", "## Background-shortcut probe", ""]
    if sp.get("n"):
        L.append(f"{sp['n']} PlantVillage val images with the leaf blanked out. Most common prediction: **{sp['top_class']}** "
                 f"({fmt(sp['top_share'])}). {'⚠️ Possible background shortcut — inspect Grad-CAM for this class.' if sp['flag'] else 'No single class dominates.'}")
    else:
        L.append("No PlantVillage images in val — probe skipped.")
    L += ["", "## Per-class (controlled test)", "", "| Class | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
    for k, v in m["test_controlled"].get("per_class", {}).items():
        if k in names:
            L.append(f"| {k} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1-score'])} | {int(v['support'])} |")
    if m["test_field"].get("n"):
        L += ["", "## Per-class (field test)", "", "| Class | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
        for k, v in m["test_field"]["per_class"].items():
            if k in names:
                L.append(f"| {k} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1-score'])} | {int(v['support'])} |")
    L += ["", "Charts: `confusion_test.png`, `confusion_field.png`, `reliability_val.png`."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
