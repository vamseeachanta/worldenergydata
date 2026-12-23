"""The benchmark and the country reference chains stay labelled apart (#832)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from worldenergydata.production.unified import benchmark_report as br

REPO = Path(__file__).resolve().parents[4]
CHAINS = sorted(REPO.glob("packages/*/src/worldenergydata/*/reference_chain.py"))


def _economics_labels(path: Path) -> set[str]:
    """String values given to an ``"economics_label"`` key in a dict literal."""
    labels = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "economics_label"
                    and isinstance(value, ast.Constant)
                ):
                    labels.add(value.value)
    return labels


def test_labels_are_distinct():
    assert br.ECONOMICS_LABEL == "historical_post_tax_discounted_no_capex"
    assert br.COUNTRY_CHAIN_LABEL == "chain_plumbing_pre_tax"


def test_six_country_chains_found():
    names = {p.parent.name for p in CHAINS}
    assert names == {"australia", "brazil_anp", "canada", "sodir", "spain", "ukcs"}


@pytest.mark.parametrize("path", CHAINS, ids=lambda p: p.parent.name)
def test_every_chain_labels_its_economics(path):
    labels = _economics_labels(path)
    assert labels, f"{path.parent.name} result has no economics_label"
    assert br.ECONOMICS_LABEL not in labels
    if path.parent.name != "australia":  # no-production placeholder
        assert br.COUNTRY_CHAIN_LABEL in labels


def test_published_benchmark_carries_the_label():
    facts = json.loads(
        (REPO / "reports" / "field_benchmark" / "_facts.json").read_text("utf-8")
    )
    assert facts["meta"]["economics_label"] == br.ECONOMICS_LABEL
    assert facts["meta"]["not_comparable_with"] == br.COUNTRY_CHAIN_LABEL
    page = (REPO / "reports" / "field_benchmark" / "index.html").read_text("utf-8")
    assert "not comparable" in page


def test_rendered_page_warns_against_comparison():
    html = br.render_benchmark_html(
        {"rows": [], "provenance": {}, "meta": {"discount_rate": 0.1}}
    )
    assert "undiscounted pre-tax" in html
