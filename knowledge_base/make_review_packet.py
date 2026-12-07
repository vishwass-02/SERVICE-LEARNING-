"""Generate a printable review packet for a plant pathologist.

    python make_review_packet.py            → ../documentation/kb_review_packet.html  (open in a browser, Print → PDF)

One page per disease: every claim the app will show, the dose exactly as published, the source for each,
and boxes for the reviewer to tick and sign. Regenerate after every knowledge-base edit.
"""
from __future__ import annotations

import html
import json
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "documentation" / "kb_review_packet.html"


def esc(s) -> str:
    return html.escape(str(s)) if s is not None else ""


def main() -> Path:
    crops = {c["id"]: c for c in json.loads((HERE / "crops.json").read_text())["crops"]}
    diseases = json.loads((HERE / "diseases.json").read_text())["diseases"]
    treatments = {t["disease_id"]: t for t in json.loads((HERE / "treatments.json").read_text())["treatments"]}
    refs = {r["id"]: r for r in json.loads((HERE / "references.json").read_text())["references"]}

    def claims(title: str, items: list[str]) -> str:
        if not items:
            return ""
        rows = "".join(f"<tr><td>{esc(x)}</td><td class=box>☐</td><td class=box>☐</td></tr>" for x in items)
        return f"<h3>{esc(title)}</h3><table><tr><th>Statement shown in the app</th><th>OK</th><th>Change</th></tr>{rows}</table>"

    def sourced(title: str, items: list[dict], hidden_note: str | None = None) -> str:
        if not items:
            return ""
        rows = "".join(
            f"<tr><td>{esc(i.get('agent') or i.get('active_ingredient') or i.get('input'))}</td><td>{esc(i.get('dose_as_published', ''))}</td>"
            f"<td class=small>{esc(refs.get(i.get('source'), {}).get('publisher', i.get('source')))}</td><td class=box>☐</td><td class=box>☐</td></tr>"
            for i in items)
        note = f"<p class=note>{esc(hidden_note)}</p>" if hidden_note else ""
        return (f"<h3>{esc(title)}</h3>{note}<table><tr><th>Product / agent</th><th>Dose as published</th><th>Source</th>"
                f"<th>OK</th><th>Change</th></tr>{rows}</table>")

    pages = []
    for d in diseases:
        if d["is_healthy"]:
            continue
        t = treatments.get(d["id"], {})
        crop = crops[d["crop_id"]]["names"]["en"]
        v = d["verification"]
        cr = t.get("chemical_review", {})
        chem_note = {
            "rejected": f"REJECTED — never shown. {cr.get('notes', '')}",
            "pending": "Currently HIDDEN in the app. To approve, give a pre-harvest interval (days) for each product.",
            "not_applicable": None, "approved": f"Approved by {cr.get('reviewed_by')} on {cr.get('reviewed_at')}.",
        }.get(cr.get("status"))
        src = "".join(f"<li>{esc(refs[s]['publisher'])} — {esc(refs[s]['title'])}<br><span class=small>{esc(refs[s]['url'])}</span></li>"
                      for s in sorted(set(v["sources"])) if s in refs)
        gaps = "".join(f"<li>{esc(g)}</li>" for g in v.get("gaps", []))
        pages.append(f"""
<section class=page>
  <div class=head><span class=crop>{esc(crop)}</span><span class=id>{esc(d['id'])}</span></div>
  <h2>{esc(d['names']['en'])} <i>— {esc(d.get('pathogen', {}).get('scientific_name'))}</i></h2>
  <p class=small>Current status: <b>{esc(v['status'])}</b>{' · Gaps: <ul>' + gaps + '</ul>' if gaps else ''}</p>
  {claims('Symptoms', d.get('symptoms', []))}
  {claims('Favourable conditions', d.get('favourable_conditions', []))}
  {claims('How it spreads', d.get('spread', []))}
  {claims('Can be confused with', d.get('lookalikes', []))}
  {claims('Field practices', t.get('cultural', []))}
  {sourced('Biological / organic', t.get('biological', []) + t.get('organic', []))}
  {claims('Prevention', t.get('preventive', []))}
  {sourced('Chemical control', t.get('chemical', []), chem_note)}
  {claims('Contact an expert if', t.get('seek_expert_if', []))}
  <h3>Sources</h3><ul class=small>{src or '<li>none yet</li>'}</ul>
  <h3>Reviewer</h3>
  <table class=sign><tr><td>Overall</td><td>☐ Approve as is &nbsp; ☐ Approve with changes above &nbsp; ☐ Do not use</td></tr>
  <tr><td>Pre-harvest intervals (days), if approving chemicals</td><td class=line></td></tr>
  <tr><td>Comments</td><td class=line></td></tr>
  <tr><td>Name, designation, institution</td><td class=line></td></tr>
  <tr><td>Signature / date</td><td class=line></td></tr></table>
</section>""")

    doc = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>Knowledge-base review packet</title>
<style>
 body{{font:11pt/1.45 Georgia,serif;color:#18251C;margin:0}} .page{{padding:18mm 16mm;page-break-after:always;max-width:190mm;margin:auto}}
 h1{{font:600 20pt system-ui,sans-serif;color:#14532D}} h2{{font:600 15pt system-ui,sans-serif;margin:.2em 0 .4em}} h2 i{{font-weight:400;color:#4A5A4F}}
 h3{{font:600 10.5pt system-ui,sans-serif;color:#14532D;margin:1em 0 .3em;text-transform:uppercase;letter-spacing:.03em}}
 table{{width:100%;border-collapse:collapse;font-size:10pt}} td,th{{border:1px solid #cfd8d2;padding:4px 6px;vertical-align:top;text-align:left}}
 th{{background:#ECF5EE;font:600 9pt system-ui,sans-serif}} .box{{width:34px;text-align:center}} .small{{font-size:9pt;color:#4A5A4F}}
 .note{{background:#FEF3C7;padding:4px 8px;font-size:9.5pt}} .head{{display:flex;justify-content:space-between;font:9pt system-ui;color:#7A897E}}
 .sign td:first-child{{width:38%;font-family:system-ui;font-size:9.5pt}} .line{{height:26px}} ul{{margin:.2em 0 .2em 1.1em;padding:0}}
 @media print{{.page{{padding:12mm 12mm}}}}
</style></head><body>
<section class=page>
 <h1>Plant Health app — knowledge-base review packet</h1>
 <p>Generated {date.today().isoformat()} · {len(pages)} diseases across 5 crops (tomato, potato, rice, maize, chilli).</p>
 <p>This app photographs a leaf, suggests a likely disease and shows the guidance on the following pages. <b>Nothing here
 is shown to farmers as verified until a qualified plant pathologist signs it off.</b> Chemical advice stays hidden
 until it is approved with a pre-harvest interval for each product.</p>
 <h3>How to review</h3>
 <ol><li>For each statement, tick <b>OK</b> or <b>Change</b> and write the correction next to it.</li>
 <li>Check doses exactly as written against the cited source and current CIB&amp;RC registration for the crop.</li>
 <li>Fill in the reviewer box at the bottom of each page.</li></ol>
 <p class=small>The team records your sign-off with <code>knowledge_base/record_review.py</code>; your name and the date are stored with each entry.</p>
</section>
{''.join(pages)}
</body></html>"""
    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT} ({len(pages)} disease pages)")
    return OUT


if __name__ == "__main__":
    main()
