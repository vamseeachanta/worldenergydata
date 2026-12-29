"""Regression tests for the Buckskin economics report surface (public files only)."""

from __future__ import annotations

import re
from pathlib import Path

import scripts.build_pages as build_pages
import scripts.lower_tertiary.regenerate_field_economics_v50 as regen

PROJECT_ROOT = Path(__file__).resolve().parents[3]
REPORTS_DIR = PROJECT_ROOT / "reports/lower_tertiary"
CAPABILITIES_PAGE = PROJECT_ROOT / "reports/capabilities/index.html"


def test_batch_regenerator_includes_buckskin():
    assert "Buckskin" in regen.PRODUCERS


def test_buckskin_report_is_published():
    path = REPORTS_DIR / "field_economics_buckskin.md"
    assert path.exists(), "Buckskin economics report must be published"
    md = path.read_text(encoding="utf-8")

    assert "# Buckskin Field Economics Report" in md
    assert "**Data window:** 2000-09 -> 2026-04" in md
    assert re.search(r"\| \*\*NPV @ 10%\*\* \| \*\*\$-?[0-9,]+\.[0-9] M\*\* \|", md)


def test_pages_builder_indexes_buckskin_report():
    reports = {
        slug: path.name
        for slug, path in build_pages._lower_tertiary_economics_reports()
    }

    assert reports["buckskin"] == "field_economics_buckskin.md"


def test_capabilities_page_redirects_to_canonical_hub():
    # The capabilities overview is a redirect stub to the single canonical
    # surface; this guards the redirect and keeps the old in-page validation
    # section from coming back.
    html = CAPABILITIES_PAGE.read_text(encoding="utf-8")
    assert 'rel="canonical"' in html
    assert "https://www.aceengineer.com/capabilities/" in html
    assert 'http-equiv="refresh"' in html
    assert 'id="validation"' not in html
