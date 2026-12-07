"""i18n lint (SRS NFR-10). Run: python frontend/scripts/i18n_lint.py   (exit 1 on errors)

Errors
  - a key missing from any language, or an empty value
  - placeholders ({name}) that differ between languages
  - a t("key") used in the code that isn't in en.json
  - visible English text written straight into JSX (should go through t())
Warnings
  - keys no code uses
  - Kannada/Hindi values identical to English (probably not translated)
  - review status: how many strings a native speaker has signed off (translations/review_status.json)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FE = Path(__file__).resolve().parents[1]
TR = FE / "src" / "translations"
LANGS = ("en", "kn", "hi")
PH = re.compile(r"\{(\w+)\}")
T_CALL = re.compile(r"""\bt\(\s*["'`]([a-z_]+\.[a-z0-9_.]+)["'`]""")
T_DYNAMIC = re.compile(r"""\bt\(\s*`([a-z_.]+\.)\$\{""")              # t(`level.${x}`) → whole prefix counts as used
JSX_TEXT = re.compile(r"(?<![=\-\w])>\s*([A-Za-z][^<>{}=;()]*?[A-Za-z.!?])\s*</")   # text right before a closing tag
# visible text allowed outside translations: brand/technical words and admin-only screens
JSX_ALLOW = {"Open-Meteo", "LiteRT", "QR", "PDF", "JHULSACAST", "TOM-CAST", "CRRI"}
JSX_SKIP_FILES = {"Admin.tsx"}                                       # project-team screen, English by design
SAME_OK = re.compile(r"^[\d\s%°.,:/{}()+\-–—·<>|]*$|^(QR|PDF|OK|Open-Meteo|ICAR-CPRI|TOM-CAST.*|JHULSACAST.*|English)$")


def load(lang: str) -> dict[str, str]:
    return json.loads((TR / f"{lang}.json").read_text())


def lint() -> tuple[list[str], list[str], dict]:
    errors, warns = [], []
    d = {l: {k: v for k, v in load(l).items() if not k.startswith("_")} for l in LANGS}   # "_status" etc. = file metadata
    keys = set().union(*d.values())
    for k in sorted(keys):
        for l in LANGS:
            v = d[l].get(k)
            if v is None:
                errors.append(f"{l}.json is missing '{k}'")
            elif not str(v).strip():
                errors.append(f"{l}.json has an empty value for '{k}'")
        present = [l for l in LANGS if d[l].get(k)]
        phs = {l: sorted(set(PH.findall(d[l][k]))) for l in present}
        if len({tuple(v) for v in phs.values()}) > 1:
            errors.append(f"placeholders differ for '{k}': {phs}")
        for l in ("kn", "hi"):
            if d[l].get(k) and d[l][k] == d["en"].get(k) and not SAME_OK.match(d["en"][k]):
                warns.append(f"{l}: '{k}' is the same as English ({d['en'][k][:40]!r})")

    used, prefixes = set(), set()
    for f in (FE / "src").rglob("*.ts*"):
        src = f.read_text()
        used |= set(T_CALL.findall(src))
        prefixes |= set(T_DYNAMIC.findall(src))
        if f.suffix == ".tsx" and f.name not in JSX_SKIP_FILES:
            for line_no, line in enumerate(src.splitlines(), 1):
                if line.strip().startswith(("//", "*", "/*")):
                    continue
                for m in JSX_TEXT.finditer(line):
                    text = m.group(1).strip()
                    if text not in JSX_ALLOW and len(text.split()) >= 1 and not text.startswith(("className", "const ")):
                        errors.append(f"hard-coded text in {f.relative_to(FE)}:{line_no}: {text!r}")
    for k in sorted(used - set(d["en"])):
        errors.append(f"t('{k}') is used in code but missing from en.json")
    unused = [k for k in sorted(d["en"]) if k not in used and not any(k.startswith(p) for p in prefixes)]
    if unused:
        warns.append(f"{len(unused)} keys not referenced directly in code (may be built dynamically): {', '.join(unused[:12])}{' …' if len(unused) > 12 else ''}")

    status_p = TR / "review_status.json"
    status = json.loads(status_p.read_text()) if status_p.exists() else {}
    review = {}
    for l in ("kn", "hi"):
        st = status.get(l, {})
        reviewed = sum(1 for k in d["en"] if st.get(k, {}).get("status") == "reviewed" and st[k].get("text") == d[l].get(k))
        review[l] = {"reviewed": reviewed, "total": len(d["en"])}
    return errors, warns, review


if __name__ == "__main__":
    errors, warns, review = lint()
    for w in warns:
        print("warn:", w)
    for e in errors:
        print("ERROR:", e)
    for l, r in review.items():
        print(f"{l}: {r['reviewed']}/{r['total']} strings reviewed by a native speaker")
    print(f"{len(errors)} errors, {len(warns)} warnings")
    sys.exit(1 if errors else 0)
