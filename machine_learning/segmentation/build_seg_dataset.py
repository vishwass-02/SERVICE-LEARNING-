"""Build the severity-segmentation dataset from PlantSeg (and any PlantSeg-format folder).

    python -m segmentation.build_seg_dataset --src datasets/raw/ds_plantseg --out datasets/seg_processed

Input: any folder tree containing images (in a folder named like 'images') and PlantSeg label PNGs with the same file
stem (in a folder named like 'annotations' / 'labels' / 'masks'). Pixel value > 0 = diseased. If the path contains
train / val / test, that split is kept; otherwise 80/10/10 at random.

Output (out/):
    images/<id>.jpg     short side --size (default 320)
    masks/<id>.png      0 background · 1 leaf · 2 lesion · 255 ignore   (see pseudo_labels.py)
    manifest.csv        id, split, source path, PlantSeg class id, lesion %, leaf %, label-derived severity
    review.html         open in a browser, flag bad masks (keys: J = bad, K = ok), export rejected.json
    build_report.json
Re-run with --reject rejected.json to drop the masks you flagged.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from segmentation.pseudo_labels import IGNORE, LEAF, LESION, leaf_labels, severity_from_labels  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MASK_DIRS = ("annotation", "label", "mask", "gt")


def find_pairs(src: Path) -> list[tuple[Path, Path, str]]:
    masks: dict[str, Path] = {}
    images: list[Path] = []
    for f in src.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in IMG_EXT:
            continue
        parts = [p.lower() for p in f.relative_to(src).parts[:-1]]
        if any(any(k in p for k in MASK_DIRS) for p in parts):
            if f.suffix.lower() == ".png" and not any("gt_leaf" in p for p in parts):
                masks[f.stem] = f
        elif any("image" in p or "img" in p for p in parts):
            images.append(f)
    out = []
    for im in sorted(images):
        m = masks.get(im.stem)
        if m is None:
            continue
        parts = [p.lower() for p in im.relative_to(src).parts]
        split = next((s for s in ("train", "val", "test") if any(p == s or p.startswith(s + "_") or p.endswith("_" + s) for p in parts)), "")
        out.append((im, m, split))
    return out


def process(job: tuple) -> dict:
    img_path, mask_path, split, out_dir, size, hi, uid = job
    try:
        img = ImageOps.exif_transpose(Image.open(img_path)).convert("RGB")
        ann = Image.open(mask_path)
        if ann.mode not in ("L", "P", "I", "I;16"):
            ann = ann.convert("L")
    except OSError as e:
        return {"skip": f"unreadable: {e}"[:80]}
    if ann.size != img.size:
        ann = ann.resize(img.size, Image.NEAREST)
    scale = size / min(img.size)
    if scale < 1:
        new = (round(img.width * scale), round(img.height * scale))
        img, ann = img.resize(new, Image.BICUBIC), ann.resize(new, Image.NEAREST)
    a = np.asarray(ann)
    lesion = a > 0
    class_ids = sorted(int(v) for v in np.unique(a) if v > 0)
    rgb = np.asarray(img)
    lab = leaf_labels(rgb, lesion, hi=hi)
    img.save(Path(out_dir) / "images" / f"{uid}.jpg", quality=92)
    Image.fromarray(lab).save(Path(out_dir) / "masks" / f"{uid}.png")
    n = lab.size
    sev = severity_from_labels(lab)
    return {"id": uid, "split": split, "source": str(img_path), "plantseg_class": class_ids[0] if class_ids else 0,
            "lesion_pct": round(100 * (lab == LESION).mean(), 2), "leaf_pct": round(100 * (lab == LEAF).mean(), 2),
            "ignore_pct": round(100 * (lab == IGNORE).mean(), 2),
            "label_severity": "" if sev is None else round(sev, 2), "width": img.width, "height": img.height}


def overlay(img_path: Path, mask_path: Path, max_side: int = 220) -> Image.Image:
    im = Image.open(img_path).convert("RGB")
    m = np.asarray(Image.open(mask_path))
    a = np.asarray(im).astype(np.float32)
    colours = {LEAF: (40, 200, 90), LESION: (230, 40, 40), IGNORE: (240, 220, 0)}
    for k, c in colours.items():
        sel = m == k
        a[sel] = a[sel] * 0.45 + np.array(c) * 0.55
    out = Image.fromarray(a.astype(np.uint8))
    out.thumbnail((max_side, max_side))
    return out


def write_review(out: Path, rows: list[dict], n: int, seed: int) -> None:
    (out / "review").mkdir(exist_ok=True)
    pick = random.Random(seed).sample(rows, min(n, len(rows)))
    cards = []
    for r in pick:
        overlay(out / "images" / f"{r['id']}.jpg", out / "masks" / f"{r['id']}.png").save(out / "review" / f"{r['id']}.jpg", quality=85)
        cards.append(f'<figure data-id="{r["id"]}"><img src="review/{r["id"]}.jpg" loading=lazy><figcaption>{r["id"]} · lesion {r["lesion_pct"]}% · '
                     f'sev {r["label_severity"]}</figcaption></figure>')
    (out / "review.html").write_text(f"""<!DOCTYPE html><meta charset=utf-8><title>Mask review</title>
<style>body{{font:14px system-ui;margin:16px;background:#111;color:#eee}} .grid{{display:flex;flex-wrap:wrap;gap:8px}}
figure{{margin:0;padding:4px;border:3px solid #333;border-radius:8px;cursor:pointer;width:228px}} figure.bad{{border-color:#e33;opacity:.6}}
figure.cur{{outline:3px solid #4af}} figcaption{{font-size:11px;color:#aaa}} img{{display:block;max-width:220px}} button{{font-size:15px;padding:6px 12px}}</style>
<h2>Mask review — {len(pick)} random samples</h2>
<p>Green = leaf (pseudo-label) · Red = lesion (PlantSeg ground truth) · Yellow = ignored. Click or press <b>J</b> to flag a mask as bad,
<b>K</b> to un-flag; arrows move. Flag masks where green covers background, or the leaf is mostly yellow/uncoloured.</p>
<p><button id=exp>Export rejected.json</button> <span id=count>0 flagged</span></p>
<div class=grid>{''.join(cards)}</div>
<script>
const figs=[...document.querySelectorAll('figure')];let cur=0;const bad=new Set();
function upd(){{figs.forEach((f,i)=>{{f.classList.toggle('bad',bad.has(f.dataset.id));f.classList.toggle('cur',i===cur)}});
document.getElementById('count').textContent=bad.size+' flagged';}}
figs.forEach((f,i)=>f.onclick=()=>{{cur=i;bad.has(f.dataset.id)?bad.delete(f.dataset.id):bad.add(f.dataset.id);upd()}});
document.onkeydown=e=>{{if(e.key==='j'){{bad.add(figs[cur].dataset.id);cur=Math.min(cur+1,figs.length-1)}}
else if(e.key==='k'){{bad.delete(figs[cur].dataset.id);cur=Math.min(cur+1,figs.length-1)}}
else if(e.key==='ArrowRight')cur=Math.min(cur+1,figs.length-1);else if(e.key==='ArrowLeft')cur=Math.max(cur-1,0);else return;
figs[cur].scrollIntoView({{block:'nearest'}});upd()}};
document.getElementById('exp').onclick=()=>{{const b=new Blob([JSON.stringify([...bad],null,1)],{{type:'application/json'}});
const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='rejected.json';a.click()}};upd();
</script>""")


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, nargs="+", required=True, help="one or more PlantSeg-format folders")
    ap.add_argument("--out", type=Path, default=Path("datasets/seg_processed"))
    ap.add_argument("--size", type=int, default=320)
    ap.add_argument("--leaf-threshold", type=float, default=0.40, help="vegetation score for confident leaf (see pseudo_labels)")
    ap.add_argument("--reject", type=Path, help="rejected.json exported from review.html")
    ap.add_argument("--review-samples", type=int, default=300)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(argv)
    for sub in ("images", "masks"):
        (a.out / sub).mkdir(parents=True, exist_ok=True)

    pairs = [(im, m, sp) for src in a.src for im, m, sp in find_pairs(src)]
    print(f"{len(pairs)} image/mask pairs")
    rejected = set(json.loads(a.reject.read_text())) if a.reject else set()
    jobs = [(str(im), str(m), sp, str(a.out), a.size, a.leaf_threshold, f"s{i:05d}") for i, (im, m, sp) in enumerate(pairs)]
    rows, skipped = [], Counter()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for r in ex.map(process, jobs, chunksize=32):
            if "skip" in r:
                skipped[r["skip"]] += 1
            elif r["id"] in rejected:
                skipped["rejected_in_review"] += 1
            elif r["leaf_pct"] + r["lesion_pct"] < 3:
                skipped["no_leaf_found"] += 1
            else:
                rows.append(r)

    rng = random.Random(a.seed)
    for r in rows:                          # keep dataset splits; otherwise 80/10/10
        if not r["split"]:
            x = rng.random()
            r["split"] = "train" if x < 0.8 else "val" if x < 0.9 else "test"
    if not any(r["split"] == "val" for r in rows):  # PlantSeg ships train/test only → carve val from train
        for r in rows:
            if r["split"] == "train" and rng.random() < 0.1:
                r["split"] = "val"

    with open(a.out / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    write_review(a.out, rows, a.review_samples, a.seed)
    sev = [r["label_severity"] for r in rows if r["label_severity"] != ""]
    report = {"pairs": len(pairs), "kept": len(rows), "skipped": dict(skipped), "splits": dict(Counter(r["split"] for r in rows)),
              "args": {"size": a.size, "leaf_threshold": a.leaf_threshold},
              "mean_ignore_pct": round(float(np.mean([r["ignore_pct"] for r in rows])), 1),
              "label_severity_hist": dict(Counter(min(int(s // 10) * 10, 90) for s in sev))}
    (a.out / "build_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=1))
    print(f"Open {a.out / 'review.html'} to check masks.")
    return report


if __name__ == "__main__":
    main()
