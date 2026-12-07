"""Group-aware, stratified train/val/test split (no leakage between near-duplicate images).

    python -m preprocessing.split --data datasets/processed

Writes datasets/processed/splits.csv with a `split` column:
    train / val / test   from training sources (70/15/15 by image count, per class)
    test_field           PlantDoc test + your local field photos (never trained on) — SRS NFR-2
    test_unsupported     images the model should reject as "Not sure" — SRS NFR-3
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import class_names, load_class_map  # noqa: E402


def assign(groups: dict[int, list[dict]], ratios: tuple[float, float, float], rng: random.Random) -> dict[int, str]:
    """Greedy: biggest groups first, each to the split furthest below its target share."""
    total = sum(len(v) for v in groups.values())
    targets = {"train": ratios[0] * total, "val": ratios[1] * total, "test": ratios[2] * total}
    filled = Counter()
    order = sorted(groups, key=lambda g: (-len(groups[g]), rng.random()))
    out = {}
    for g in order:
        n = len(groups[g])
        split = max(targets, key=lambda s: (targets[s] - filled[s]) / max(targets[s], 1e-9))
        out[g] = split
        filled[split] += n
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("datasets/processed"))
    ap.add_argument("--ratios", type=float, nargs=3, default=(0.70, 0.15, 0.15))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-per-class", type=int, default=0,
                    help="cap training images per class (0 = no cap) to stop PlantVillage dominating")
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)

    rows = [r for r in csv.DictReader(open(a.data / "manifest.csv")) if r["status"] == "kept"]
    names = class_names(load_class_map())

    # A group can only hold one label in practice; if not, majority label decides its stratum.
    by_label_group: dict[str, dict[int, list[dict]]] = defaultdict(lambda: defaultdict(list))
    group_labels: dict[int, Counter] = defaultdict(Counter)
    # Near-duplicates of a test-only image are removed from training so the field test stays unseen.
    test_only_groups = {r["group"] for r in rows if r["role"] != "train"}
    dropped_for_test = [r for r in rows if r["role"] == "train" and r["group"] in test_only_groups]
    rows = [r for r in rows if not (r["role"] == "train" and r["group"] in test_only_groups)]
    train_rows = [r for r in rows if r["role"] == "train"]
    for r in train_rows:
        group_labels[int(r["group"])][r["label"]] += 1
    for r in train_rows:
        g = int(r["group"])
        by_label_group[group_labels[g].most_common(1)[0][0]][g].append(r)

    split_of_group: dict[int, str] = {}
    for label in sorted(by_label_group):
        split_of_group.update(assign(by_label_group[label], tuple(a.ratios), rng))

    out = []
    for r in rows:
        if r["role"] == "train":
            split = split_of_group[int(r["group"])]
        elif r["role"] == "field":
            split = "test_field"
        else:
            split = "test_unsupported"
        out.append({**r, "split": split, "class_index": names.index(r["label"]) if r["label"] else -1})

    if a.max_per_class:
        capped, per = [], defaultdict(list)
        for r in out:
            if r["split"] == "train":
                per[r["label"]].append(r)
            else:
                capped.append(r)
        for items in per.values():
            rng.shuffle(items)
            capped.extend(items[: a.max_per_class])
        out = capped

    # Leakage guard: a group must never span two splits.
    spans = defaultdict(set)
    for r in out:
        if r["split"] in ("train", "val", "test"):
            spans[r["group"]].add(r["split"])
    leaking = [g for g, s in spans.items() if len(s) > 1]
    assert not leaking, f"groups spanning splits: {leaking[:5]}"
    train_groups = {r["group"] for r in out if r["split"] == "train"}
    cross = [r["file"] for r in out if r["split"].startswith("test_") and r["group"] in train_groups]
    assert not cross, "test-only image shares a group with training data"

    with open(a.data / "splits.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    table = defaultdict(Counter)
    for r in out:
        table[r["label"] or "(unsupported)"][r["split"]] += 1
    summary = {"counts": {k: dict(v) for k, v in sorted(table.items())},
               "totals": dict(Counter(r["split"] for r in out)),
               "train_images_dropped_as_near_duplicates_of_test": len(dropped_for_test)}
    (a.data / "split_report.json").write_text(json.dumps(summary, indent=2))
    print(f"{'class':32s} {'train':>6s} {'val':>6s} {'test':>6s} {'field':>6s} {'unsup':>6s}")
    for k, v in sorted(table.items()):
        print(f"{k:32s} {v['train']:6d} {v['val']:6d} {v['test']:6d} {v['test_field']:6d} {v['test_unsupported']:6d}")
    print("totals", summary["totals"], "| training images dropped (near-duplicates of test images):", len(dropped_for_test))
    return summary


if __name__ == "__main__":
    main()
