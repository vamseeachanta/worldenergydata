"""The capability-page layout standard matches the tracked brand sources (#908).

reports/capabilities/LAYOUT.md documents the brand tokens, container widths,
logo link and single-screen fit for the designed report pages. Its token table
must equal reports/capabilities/assets/tokens.css, read with the drift guard's
own parser, so the document cannot drift from the file the generator and the
guard use.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_LAYOUT = _ROOT / "reports" / "capabilities" / "LAYOUT.md"
_TOKENS = _ROOT / "reports" / "capabilities" / "assets" / "tokens.css"
_GUARD = _ROOT / "scripts" / "enforcement" / "check_brand_drift.py"

_ROW_RE = re.compile(r"^\|\s*`--([a-z0-9-]+)`\s*\|\s*`(#[0-9a-fA-F]{3,8})`\s*\|", re.M)
_WIDTH_RE = re.compile(r"^\|\s*(Wide|Reading)\b[^|]*\|\s*`(\d+)px`\s*\|", re.M)


def _guard():
    spec = importlib.util.spec_from_file_location("wed_brand_drift_layout", _GUARD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _doc() -> str:
    assert _LAYOUT.exists(), "reports/capabilities/LAYOUT.md must exist"
    return _LAYOUT.read_text(encoding="utf-8")


def test_layout_token_table_equals_tokens_css():
    g = _guard()
    documented = {name: g.norm(val) for name, val in _ROW_RE.findall(_doc())}
    tracked = g.root_tokens(_TOKENS.read_text(encoding="utf-8"))
    assert tracked, "tokens.css has no :root tokens"
    assert documented == tracked


def test_layout_covers_each_part_of_the_standard():
    doc = _doc()
    for heading in (
        "## 1. Brand tokens",
        "## 2. Container width",
        "## 3. Logo links to the capabilities home",
        "## 4. Single-screen fit",
    ):
        assert heading in doc, heading


def test_layout_widths_are_widths_brand_pages_already_use():
    widths = dict(_WIDTH_RE.findall(_doc()))
    assert set(widths) == {"Wide", "Reading"}
    assert int(widths["Reading"]) < int(widths["Wide"])
    g = _guard()
    used: set[str] = set()
    for page in (_ROOT / "reports").rglob("*.html"):
        text = page.read_text(encoding="utf-8", errors="ignore")
        if "navy" in g.root_tokens(text):
            used.update(re.findall(r"max-width:\s*(\d+)px", text))
    for kind, px in widths.items():
        assert px in used, f"{kind} width {px}px is used by no brand page"


def test_layout_paths_it_names_exist():
    for rel in re.findall(r"`((?:scripts|reports|\.github)/[^`\s]+)`", _doc()):
        assert (_ROOT / rel).exists(), rel
