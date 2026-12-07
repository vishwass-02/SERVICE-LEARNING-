"""Merge the downloaded datasets into one clean, de-duplicated image set + manifest.

    python -m preprocessing.build_dataset --raw datasets/raw --out datasets/processed

Input layout (one folder per dataset id from knowledge_base/references.json, extracted as downloaded):
    datasets/raw/ds_plantvillage/...      datasets/raw/ds_plantdoc/...    datasets/raw/ds_rice_sethy/...
    datasets/raw/ds_local_field/<disease_id>/*.jpg        (your own labelled field photos → field test only)
    datasets/raw/ds_local_unsupported/**/*.jpg            (pests, deficiencies, other crops, non-plants)

What it does
  1. Finds class folders by name (case/space/underscore-insensitive) using class_map.json.
  2. Skips grayscale/segmented/augmented copies, unreadable files and images smaller than --min-edge.
  3. Optionally replaces the plain lab background of --bg-randomize datasets (PlantVillage) with random
     textures, so no class can be recognised from its backdrop (corn rust is shot on black).
  4. Resizes (short side = --size) and re-encodes everything to JPEG under out/images/.
  5. Groups near-duplicates (dHash Hamming distance <= --group-dist) so they always land in the same split,
     drops exact duplicates, drops images that appear with conflicting labels, and removes training images
     that also appear in a test-only source.
Outputs out/manifest.csv and out/build_report.json.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import IMG_EXTS, UnionFind, dhash, hamming, hashes_to_array, load_class_map, near_duplicate_pairs, norm_name, randomize_background  # noqa: E402

CROP_HINTS = {"tomato": "tomato", "potato": "potato", "rice": "rice", "paddy": "rice", "corn": "maize",
              "maize": "maize", "chili": "chilli", "chilli": "chilli", "pepper": "chilli"}


@dataclass
class Row:
    file: str
    label: str            # disease_id, or "" for unsupported
    role: str             # train | field | unsupported
    source: str
    orig_path: str
    crop_hint: str        # crop the farmer would plausibly have selected ("" if unknown)
    width: int
    height: int
    dhash: str
    sha1: str
    group: int = -1
    status: str = "kept"  # kept | dup | conflict | leak


def build_index(cm: dict) -> dict[str, dict[str, tuple[str, str]]]:
    """dataset -> normalised folder name -> (role, label)."""
    idx: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
    for c in cm["classes"]:
        for ds, folder in c["sources"].items():
            idx[ds][norm_name(folder)] = ("train", c["disease_id"])
    for ds, folders in cm.get("unsupported_sources", {}).items():
        if ds.startswith("_"):
            continue
        for f in folders:
            idx[ds][norm_name(f) if f != "*" else "*"] = ("unsupported", "")
    for c in cm["classes"]:
        idx["ds_local_field"][norm_name(c["disease_id"])] = ("field", c["disease_id"])
    return idx


def classify_path(ds: str, rel: Path, idx: dict, skip: set[str]) -> tuple[str, str] | None:
    parts = [norm_name(p) for p in rel.parts[:-1]]
    if any(p in skip for p in parts):
        return None
    folders = idx.get(ds, {})
    for p in reversed(parts):                      # nearest matching ancestor folder wins
        if p in folders:
            role, label = folders[p]
            if ds == "ds_plantdoc" and role == "train" and "test" in parts:
                role = "field"                     # PlantDoc's own test split = field test only
            return role, label
    if "*" in folders:
        return folders["*"]
    return None


def crop_hint_for(label: str, rel: Path) -> str:
    if label:
        return label.split("_", 1)[0]
    text = norm_name(str(rel))
    for k, v in CROP_HINTS.items():
        if k in text:
            return v
    return ""


def process(job: tuple) -> Row | dict:
    path, ds, rel, role, label, out_dir, size, min_edge, bg_random = job
    try:
        raw = Path(path).read_bytes()
        img = Image.open(io.BytesIO(raw))
        img.load()
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as e:
        return {"skip": "unreadable", "path": path, "err": str(e)[:80]}
    if min(img.size) < min_edge:
        return {"skip": "too_small", "path": path}
    h256 = dhash(img)                               # hash the original, before background edits
    sha1 = hashlib.sha1(raw).hexdigest()
    if bg_random:
        img = Image.fromarray(randomize_background(np.asarray(img), seed=int(sha1[:8], 16)))
    scale = size / min(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.BICUBIC)
    name = f"{sha1[:20]}.jpg"
    img.save(Path(out_dir) / "images" / name, "JPEG", quality=92)
    return Row(file=f"images/{name}", label=label, role=role, source=ds, orig_path=str(rel),
               crop_hint=crop_hint_for(label, Path(rel)), width=img.width, height=img.height,
               dhash=h256, sha1=sha1)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", type=Path, default=Path("datasets/raw"))
    ap.add_argument("--out", type=Path, default=Path("datasets/processed"))
    ap.add_argument("--size", type=int, default=256, help="short side of stored images")
    ap.add_argument("--min-edge", type=int, default=128)
    ap.add_argument("--group-dist", type=int, default=16, help="dHash distance (of 256 bits) treated as the same leaf/photo; tune with build_report nn_distance_hist")
    ap.add_argument("--conflict-dist", type=int, default=8, help="near-identical images with different labels are dropped")
    ap.add_argument("--bg-randomize", nargs="*", default=["ds_plantvillage"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)

    cm = load_class_map()
    idx = build_index(cm)
    skip = {norm_name(s) for s in cm.get("skip_path_parts", [])}
    (a.out / "images").mkdir(parents=True, exist_ok=True)

    jobs, unmatched, variants = [], Counter(), Counter()
    for ds_dir in sorted(p for p in a.raw.iterdir() if p.is_dir()):
        ds = ds_dir.name
        if ds not in idx:
            print(f"! {ds}: not referenced in class_map.json — ignored")
            continue
        for f in ds_dir.rglob("*"):
            if not f.is_file() or f.suffix.lower() not in IMG_EXTS:
                continue
            rel = f.relative_to(ds_dir)
            if any(norm_name(part) in skip for part in rel.parts[:-1]):
                variants[f"{ds}/{rel.parts[0]}"] += 1        # grayscale/segmented/augmented copies
                continue
            hit = classify_path(ds, rel, idx, skip)
            if hit is None:
                unmatched[f"{ds}/{rel.parent}"] += 1
                continue
            role, label = hit
            jobs.append((str(f), ds, str(rel), role, label, str(a.out), a.size, a.min_edge, ds in a.bg_randomize))
    print(f"{len(jobs)} candidate images")

    rows: list[Row] = []
    skipped = Counter()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for r in ex.map(process, jobs, chunksize=64):
            if isinstance(r, Row):
                rows.append(r)
            else:
                skipped[r["skip"]] += 1

    # ---- duplicate handling
    rows.sort(key=lambda r: (r.role != "field", r.role != "unsupported", r.source, r.orig_path))  # test-only rows first
    hashes = hashes_to_array([r.dhash for r in rows])
    pairs = near_duplicate_pairs(hashes, max(a.group_dist, a.conflict_dist)) if rows else []
    uf = UnionFind(len(rows))
    seen_sha: dict[str, int] = {}
    for i, r in enumerate(rows):                          # byte-identical files
        if r.sha1 in seen_sha:
            j = seen_sha[r.sha1]
            if rows[j].label == r.label and rows[j].role == r.role:
                r.status = "dup"
            uf.union(i, j)
        else:
            seen_sha[r.sha1] = i
    dist = lambda i, j: int(hamming(hashes[i], hashes[j]))  # noqa: E731
    for i, j in pairs:
        d = dist(i, j)
        ri, rj = rows[i], rows[j]
        if d <= a.group_dist:
            uf.union(i, j)
        if d <= a.conflict_dist and ri.label and rj.label and ri.label != rj.label:
            ri.status = rj.status = "conflict"
        elif d == 0 and ri.label == rj.label and ri.role == rj.role and rj.status == "kept":
            rj.status = "dup"
        if d <= a.conflict_dist and {ri.role, rj.role} == {"train", "field"}:
            (ri if ri.role == "train" else rj).status = "leak"   # keep the test copy, drop the training copy
    roots: dict[int, int] = {}
    for i, r in enumerate(rows):
        r.group = roots.setdefault(uf.find(i), len(roots))

    with open(a.out / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()) if rows else ["file"])
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))

    kept = [r for r in rows if r.status == "kept"]
    group_sizes = Counter(r.group for r in kept)
    # Nearest-neighbour distance histogram on a sample: pick --group-dist in the valley between
    # true copies (near 0) and unrelated images.
    rng = np.random.default_rng(0)
    sample = rng.choice(len(rows), size=min(2000, len(rows)), replace=False) if rows else []
    nn = []
    for i in sample:
        d = hamming(hashes[i][None, :], hashes)
        d[i] = 10**6
        nn.append(int(d.min()))
    hist = Counter(min(x // 4 * 4, 64) for x in nn)
    per_class = defaultdict(Counter)
    for r in kept:
        per_class[r.label or "(unsupported)"][f"{r.role}:{r.source}"] += 1
    report = {
        "args": {"size": a.size, "min_edge": a.min_edge, "group_dist": a.group_dist, "conflict_dist": a.conflict_dist,
                 "bg_randomize": a.bg_randomize},
        "candidates": len(jobs), "processed": len(rows), "kept": len(kept),
        "skipped": {**dict(skipped), "variant_copies": sum(variants.values())}, "status": dict(Counter(r.status for r in rows)),
        "groups": len(group_sizes),
        "largest_groups": group_sizes.most_common(5),
        "nn_distance_hist": {f"{k}-{k + 3}" if k < 64 else "64+": v for k, v in sorted(hist.items())},
        "per_class": {k: dict(v) for k, v in sorted(per_class.items())},
        "missing_classes": [c["disease_id"] for c in cm["classes"]
                            if not any(r.label == c["disease_id"] and r.role == "train" for r in kept)],
        "unmatched_folders": dict(unmatched.most_common(30)),
    }
    (a.out / "build_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ("candidates", "kept", "skipped", "status", "groups", "largest_groups",
                                             "missing_classes")}, indent=1))
    if group_sizes and group_sizes.most_common(1)[0][1] > 50:
        print("WARNING: a duplicate group has >50 images — --group-dist is probably too high for this data. "
              "Check nn_distance_hist in build_report.json.")
    if unmatched:
        print("Unmatched folders (check names against class_map.json):", list(unmatched)[:10])
    return report


if __name__ == "__main__":
    main()
