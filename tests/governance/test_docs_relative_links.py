"""Relative links in repaired documentation pages resolve to files (issue #2765)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")

# Pages whose broken links have been repaired; add a page once its links are fixed.
REPAIRED = ["docs/data-sources/README.md"]


def _relative_targets(page):
    for target in LINK.findall(page.read_text(encoding="utf-8")):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
            continue
        yield target.split("#", 1)[0]


@pytest.mark.parametrize("name", REPAIRED)
def test_relative_links_resolve(name):
    page = ROOT / name
    broken = [
        t
        for t in _relative_targets(page)
        if "\\" in t or not (page.parent / t).exists()
    ]
    assert broken == [], f"{name}: {broken}"
