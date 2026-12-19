"""The live fatigue cards compare life with design life x DFF (#790).

digitalmodel reports ``fatigue_life_years`` without the design fatigue factor
and passes a segment when life >= design life x DFF. The lives below are
synthetic. Hand calculation of the required life: riser 25 x 10 = 250 years,
mooring 25 x 3 = 75 years. No solver runs here.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from worldenergydata.hse.grounding import ground
from worldenergydata.hse.grounding_card import AnalysisSummary, render_html

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).parent / "fixtures" / "bsee_incinv_sample.txt"
PANEL_METRIC = re.compile(
    r'<div class="m-val">([^<]*)</div>\s*<div class="m-lab">([^<]*)</div>'
)


def _analysis(monkeypatch, asset: str, life: float) -> AnalysisSummary:
    spec = importlib.util.spec_from_file_location(
        f"_{asset}_live", ROOT / "scripts/demo" / f"_{asset}_live.py"
    )
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    row = {
        "segment_id": "S1",
        "line_id": "L1",
        "fatigue_life_years": str(life),
        "total_damage": str(25.0 / life),
        "wave_damage": "0.01",
        "viv_damage": "0",
    }
    monkeypatch.setattr(bridge, f"run_dm_{asset}_fatigue", lambda *args: [row])
    return bridge.build_live_analysis()


@pytest.mark.parametrize(
    ("asset", "life", "relation", "required"),
    [
        ("riser", 249.0, "below", "250 yr"),
        ("riser", 250.0, "equal to", "250 yr"),
        ("riser", 825.0, "above", "250 yr"),
        ("mooring", 74.0, "below", "75 yr"),
        ("mooring", 75.0, "equal to", "75 yr"),
        ("mooring", 458.0, "above", "75 yr"),
    ],
)
def test_life_is_compared_with_the_factored_requirement(
    monkeypatch, asset, life, relation, required
):
    analysis = _analysis(monkeypatch, asset, life)
    assert f"{relation} the required {required}" in analysis.headline
    assert (required, "Required life") in analysis.metrics


def test_card_shows_the_value_large_and_the_label_small():
    analysis = AnalysisSummary(
        title="Synthetic", headline="Synthetic", metrics=[("18.4 yr", "Fatigue life")]
    )
    grounding = ground("mooring_fatigue", bsee_path=FIXTURE).to_dict()
    html = render_html(grounding, analysis, "2026-12-18")
    assert PANEL_METRIC.findall(html) == [("18.4 yr", "Fatigue life")]


@pytest.mark.parametrize(
    ("asset", "life", "required"), [("riser", 825, 250), ("mooring", 458, 75)]
)
def test_published_card_uses_the_factored_requirement(asset, life, required):
    page = ROOT / f"reports/hse/{asset}-fatigue-grounded-card.html"
    html = page.read_text(encoding="utf-8")
    metrics = {label: value for value, label in PANEL_METRIC.findall(html)}
    assert metrics["Min fatigue life"] == f"{life} yr"
    assert metrics["Required life"] == f"{required} yr"
    assert f"above the required {required} yr" in html
