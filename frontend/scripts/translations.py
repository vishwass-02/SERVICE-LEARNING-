"""Native-speaker review of Kannada and Hindi text (SRS NFR-10, Phase 9).

Every kn/hi string in the app is machine-drafted. This tool lets a reviewer work in a spreadsheet:

    python frontend/scripts/translations.py export --lang kn --out review_kn.csv
      → key | english | translation | approve | corrected | comment
        UI strings (src/translations/kn.json) plus crop/disease names (knowledge_base). Names are blank in the KB on
        purpose; the sheet pre-fills a machine suggestion (knowledge_base/name_suggestions.json) marked [SUGGESTION].
    (reviewer: put y in 'approve' to accept as is, or type the right text in 'corrected')
    python frontend/scripts/translations.py import review_kn.csv --lang kn --reviewer "Name, affiliation"
      → updates kn.json / crops.json / diseases.json and records who reviewed what, when, in
        src/translations/review_status.json (a later edit to the text makes it 'unreviewed' again)
    python frontend/scripts/translations.py packet      → documentation/translation_review_packet.html (printable)
    python frontend/scripts/translations.py status      → reviewed counts per language
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TR = ROOT / "frontend" / "src" / "translations"
KB = ROOT / "knowledge_base"
STATUS = TR / "review_status.json"
PH = re.compile(r"\{(\w+)\}")
SUGGEST = "[SUGGESTION] "


def jload(p: Path):
    return json.loads(p.read_text())


def jsave(p: Path, d) -> None:
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def rows(lang: str) -> list[dict]:
    en, tr = jload(TR / "en.json"), jload(TR / f"{lang}.json")
    status = jload(STATUS).get(lang, {}) if STATUS.exists() else {}
    out = []
    for k, v in en.items():
        if k.startswith("_"):
            continue
        cur = tr.get(k, "")
        out.append({"key": k, "english": v, "translation": cur,
                    "reviewed": status.get(k, {}).get("status") == "reviewed" and status[k].get("text") == cur})
    sug = jload(KB / "name_suggestions.json")
    crops = {c["id"]: c for c in jload(KB / "crops.json")["crops"]}
    diseases = {d["id"]: d for d in jload(KB / "diseases.json")["diseases"]}
    for kind, items in (("crop", crops), ("disease", diseases)):
        for i, item in items.items():
            cur = item["names"].get(lang)
            s = sug.get(kind + "s", {}).get(i, {}).get(lang)
            out.append({"key": f"kb.{kind}.{i}", "english": item["names"]["en"],
                        "translation": cur if cur else (SUGGEST + s if s else ""), "reviewed": bool(cur)})
    return out


def export(lang: str, out: Path) -> None:
    with out.open("w", newline="", encoding="utf-8-sig") as f:      # BOM so Excel shows Kannada correctly
        w = csv.writer(f)
        w.writerow(["key", "english", "translation", "approve", "corrected", "comment"])
        for r in rows(lang):
            w.writerow([r["key"], r["english"], r["translation"], "y" if r["reviewed"] else "", "", ""])
    print(f"wrote {out} ({len(rows(lang))} rows)")


def apply(csv_path: Path, lang: str, reviewer: str) -> dict:
    en, tr = jload(TR / "en.json"), jload(TR / f"{lang}.json")
    status = jload(STATUS) if STATUS.exists() else {}
    st = status.setdefault(lang, {})
    crops_doc, dis_doc = jload(KB / "crops.json"), jload(KB / "diseases.json")
    crops = {c["id"]: c for c in crops_doc["crops"]}
    diseases = {d["id"]: d for d in dis_doc["diseases"]}
    today = date.today().isoformat()
    n = {"approved": 0, "corrected": 0, "skipped": 0, "errors": []}
    with csv_path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            key, corrected = r["key"].strip(), (r.get("corrected") or "").strip()
            approve = (r.get("approve") or "").strip().lower() in ("y", "yes", "ok", "✓")
            text = corrected or (r.get("translation") or "").strip()
            if text.startswith(SUGGEST):
                text = text[len(SUGGEST):]
            if not (corrected or approve) or not text:
                n["skipped"] += 1
                continue
            if key.startswith("kb."):
                _, kind, i = key.split(".", 2)
                item = (crops if kind == "crop" else diseases).get(i)
                if not item:
                    n["errors"].append(f"unknown {key}"); continue
                item["names"][lang] = text
                item.setdefault("names_review", {})[lang] = {"reviewer": reviewer, "date": today}
            else:
                if key not in en:
                    n["errors"].append(f"unknown key {key}"); continue
                if sorted(PH.findall(text)) != sorted(PH.findall(en[key])):
                    n["errors"].append(f"{key}: placeholders must be {PH.findall(en[key])}"); continue
                tr[key] = text
                st[key] = {"status": "reviewed", "reviewer": reviewer, "date": today, "text": text}
            n["corrected" if corrected else "approved"] += 1
    tr["_status"] = f"partly reviewed (see review_status.json); last import {today}"
    jsave(TR / f"{lang}.json", tr); jsave(STATUS, status)
    jsave(KB / "crops.json", crops_doc); jsave(KB / "diseases.json", dis_doc)
    return n


def packet() -> Path:
    data = {l: rows(l) for l in ("kn", "hi")}
    keys = [r["key"] for r in data["kn"]]
    body = []
    for i, k in enumerate(keys):
        kn, hi = data["kn"][i], data["hi"][i]
        cell = lambda r: (f'<td class="{"ok" if r["reviewed"] else ""}">{html.escape(r["translation"])}'
                          f'{" ✓" if r["reviewed"] else ""}</td>')
        body.append(f'<tr><td class="k">{html.escape(k)}</td><td>{html.escape(kn["english"])}</td>{cell(kn)}{cell(hi)}<td></td></tr>')
    out = ROOT / "documentation" / "translation_review_packet.html"
    out.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><title>Translation review packet</title>
<style>body{{font:13px/1.4 "Noto Sans","Noto Sans Kannada","Noto Sans Devanagari",sans-serif;margin:24px}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top}}
th{{background:#eef4ef;text-align:left}}td.k{{font:11px monospace;color:#555}}td.ok{{background:#f1f8f2}}
@media print{{tr{{break-inside:avoid}}}}</style></head><body>
<h1>Plant Health: Kannada and Hindi text for native-speaker review</h1>
<p>All Kannada and Hindi text is a machine draft until reviewed. ✓ = already reviewed. Rows starting [SUGGESTION] are crop and
disease names that the app does <b>not</b> show yet; check them against a UAS Bangalore / state agriculture department
glossary. Write corrections in the last column, or use the spreadsheet: <code>translations.py export --lang kn</code>.</p>
<table><tr><th>Key</th><th>English</th><th>ಕನ್ನಡ</th><th>हिन्दी</th><th>Correction / comment</th></tr>
{''.join(body)}</table></body></html>""")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    e = sp.add_parser("export"); e.add_argument("--lang", choices=["kn", "hi"], required=True); e.add_argument("--out", type=Path, required=True)
    i = sp.add_parser("import"); i.add_argument("csv", type=Path); i.add_argument("--lang", choices=["kn", "hi"], required=True)
    i.add_argument("--reviewer", required=True)
    sp.add_parser("packet"); sp.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "export":
        export(a.lang, a.out)
    elif a.cmd == "import":
        n = apply(a.csv, a.lang, a.reviewer)
        print(n)
        if n["errors"]:
            sys.exit(1)
    elif a.cmd == "packet":
        print("wrote", packet())
    else:
        for l in ("kn", "hi"):
            r = rows(l)
            print(f"{l}: {sum(x['reviewed'] for x in r)}/{len(r)} reviewed")


if __name__ == "__main__":
    main()
