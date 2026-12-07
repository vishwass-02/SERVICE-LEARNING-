"""Phase 9: the native-speaker review round-trip (frontend/scripts/translations.py) on temporary copies."""
import csv
import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).parents[2]


def load_tool(tmp: Path):
    spec = importlib.util.spec_from_file_location("translations", ROOT / "frontend/scripts/translations.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    shutil.copytree(ROOT / "frontend/src/translations", tmp / "tr")
    shutil.copytree(ROOT / "knowledge_base", tmp / "kb")
    m.TR, m.KB, m.STATUS = tmp / "tr", tmp / "kb", tmp / "tr" / "review_status.json"
    return m


def test_review_round_trip(tmp_path):
    m = load_tool(tmp_path)
    m.export("kn", tmp_path / "kn.csv")
    rows = list(csv.DictReader((tmp_path / "kn.csv").open(encoding="utf-8-sig")))
    by = {r["key"]: r for r in rows}
    assert by["kb.crop.tomato"]["translation"].startswith("[SUGGESTION] ")       # names are only suggested
    assert json.loads((tmp_path / "kb/crops.json").read_text())["crops"][0]["names"]["kn"] is None
    by["nav.home"]["approve"] = "y"                                             # accept as is
    by["home.alerts"]["corrected"] = "ರೋಗ ಎಚ್ಚರಿಕೆಗಳು"                              # correct it
    by["plants.next_check"]["corrected"] = "ಮುಂದಿನ ಪರಿಶೀಲನೆ"                         # placeholder {date} dropped → refused
    by["kb.crop.tomato"]["approve"] = "y"                                        # accept the suggested name
    with (tmp_path / "kn.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(by.values())
    n = m.apply(tmp_path / "kn.csv", "kn", "Test Reviewer, UAS-B")
    assert (n["approved"], n["corrected"]) == (2, 1) and len(n["errors"]) == 1 and "plants.next_check" in n["errors"][0]
    kn = json.loads((tmp_path / "tr/kn.json").read_text())
    assert kn["home.alerts"] == "ರೋಗ ಎಚ್ಚರಿಕೆಗಳು"
    tomato = json.loads((tmp_path / "kb/crops.json").read_text())["crops"][0]
    assert tomato["names"]["kn"] == "ಟೊಮೆಟೊ" and tomato["names_review"]["kn"]["reviewer"] == "Test Reviewer, UAS-B"
    status = {r["key"]: r["reviewed"] for r in m.rows("kn")}
    assert status["nav.home"] and status["home.alerts"] and status["kb.crop.tomato"] and not status["plants.next_check"]
    # a later edit to a reviewed string makes it unreviewed again
    kn["nav.home"] = "ಹೋಮ್"; (tmp_path / "tr/kn.json").write_text(json.dumps(kn, ensure_ascii=False))
    assert not {r["key"]: r["reviewed"] for r in m.rows("kn")}["nav.home"]
