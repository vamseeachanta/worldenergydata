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
        "standard": "Synthetic standard",
        "edition": "2000-01",
        "clause": "Table 0",
        "environment": "seawater",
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
        ("mooring", 76.0, "above", "75 yr"),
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
    ("asset", "life", "relation", "required"),
    [("riser", 825, "above", 250), ("mooring", 23, "below", 75)],
)
def test_published_card_uses_the_factored_requirement(asset, life, relation, required):
    page = ROOT / f"reports/hse/{asset}-fatigue-grounded-card.html"
    html = page.read_text(encoding="utf-8")
    metrics = {label: value for value, label in PANEL_METRIC.findall(html)}
    assert metrics["Min fatigue life"] == f"{life} yr"
    assert metrics["Required life"] == f"{required} yr"
    assert f"{relation} the required {required} yr" in html


def test_published_mooring_life_matches_the_hand_calculation(tmp_path):
    """Work the published life from the inputs the bridge sends to the solver.

    R4 studless 120 mm: break load 13,573 kN, two bars 2 x pi x 120^2 / 4 =
    22,619.5 mm2. Ranges 5, 9 and 14% of break load are 678.6, 1,221.6 and
    1,900.2 kN, so 30.00, 54.01 and 84.01 MPa. On N = 6.0e10 x S^-3
    (DNVGL-OS-E301 Ch.2 Sec.2 Table 4, studless chain) the damage in 25 years
    is 0.4501 + 0.5251 + 0.0988 = 1.0741, and 25 / 1.0741 = 23.3 years.
    """
    spec = importlib.util.spec_from_file_location(
        "_mooring_live", ROOT / "scripts/demo/_mooring_live.py"
    )
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    settings = bridge.build_cfg(bridge.pick_chain_component(), tmp_path)[
        "mooring_fatigue"
    ]
    assert settings["sn_curve"] == {
        "curve": "DNVGL-OS-E301:studless_chain",
        "environment": "seawater",
    }
    line = settings["lines"][0]
    damage = sum(
        item["n_cycles"]
        * (item["tension_range_kN"] * 1000 / line["area_mm2"]) ** 3
        / 6.0e10
        for item in line["tension_range_bins"]
    )
    life = settings["design_life_years"] / damage
    assert damage == pytest.approx(1.0741, rel=5e-4)
    assert life == pytest.approx(23.3, abs=0.05)
    page = ROOT / "reports/hse/mooring-fatigue-grounded-card.html"
    html = page.read_text(encoding="utf-8")
    metrics = {label: value for value, label in PANEL_METRIC.findall(html)}
    assert metrics["Min fatigue life"] == f"{life:,.0f} yr"
    assert metrics["Max damage / line"] == f"{damage:.3f}"
    assert "MC-CH-R4-SL-120" in html and "rerun needed" not in html
