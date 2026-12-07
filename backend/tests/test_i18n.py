"""Phase 9: translations are complete and consistent (frontend/scripts/i18n_lint.py, SRS NFR-10)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_i18n_lint_has_no_errors():
    spec = importlib.util.spec_from_file_location("i18n_lint", ROOT / "frontend/scripts/i18n_lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    errors, _warns, review = mod.lint()
    assert errors == [], errors
    assert set(review) == {"kn", "hi"}
