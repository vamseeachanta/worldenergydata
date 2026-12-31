"""The live fatigue cards compare life with design life x DFF (#790).

digitalmodel reports ``fatigue_life_years`` without the design fatigue factor
and passes a segment when life >= design life x DFF. The lives below are
synthetic. Hand calculation of the required life: riser 25 x 10 = 250 years,
mooring 25 x 3 = 75 years. No solver runs here.
"""

from __future__ import annotations

import importlib.util
import re
import sys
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
    [("riser", "3,828", "above", 250), ("mooring", "23", "below", 75)],
)
def test_published_card_uses_the_factored_requirement(asset, life, relation, required):
    page = ROOT / f"reports/hse/{asset}-fatigue-grounded-card.html"
    html = page.read_text(encoding="utf-8")
    metrics = {label: value for value, label in PANEL_METRIC.findall(html)}
    assert metrics["Min fatigue life"] == f"{life} yr"
    assert metrics["Required life"] == f"{required} yr"
    assert f"{relation} the required {required} yr" in html


@pytest.mark.parametrize("chain_id", ["MC-CH-R5-ST-222", "MC-CH-R4-SL-120"])
def test_mooring_rejects_stud_link_substitutes(monkeypatch, tmp_path, chain_id):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/demo"))
    import _mooring_live as bridge

    catalog = tmp_path / "chains.csv"
    catalog.write_text(
        "COMPONENT_ID,COMPONENT_TYPE,LINK_TYPE,MBL_KN\n"
        f"{chain_id},chain,stud-link,41383\n"
    )
    with pytest.raises(RuntimeError, match=bridge.REPRESENTATIVE_CHAIN_ID):
        bridge.pick_chain_component(catalog)


def test_mooring_selects_from_the_production_catalog(monkeypatch, tmp_path):
    """Replay the selector on the catalog this branch ships (#2490).

    Of 360 chain rows, one is MC-CH-R4-SL-120: studless, 0.0274 x 120^2 x
    (44 - 0.08 x 120) = 13,572.864 kN, so 13,573 kN (IACS UR W22 Rev.6 Table 5).
    The largest break load is the stud-link R5 222 mm row, 0.0320 x 222^2 x
    (44 - 0.08 x 222) = 41,382.789 kN, the row the old fallback picked. With
    the representative row removed, the production catalog is refused.
    """
    monkeypatch.syspath_prepend(str(ROOT / "scripts/demo"))
    import _mooring_live as bridge

    with open(bridge.COMPONENTS, newline="") as fh:
        header = fh.readline()
        rows = fh.readlines()
    chains = [r for r in rows if r.split(",")[1] == "chain"]
    assert len(chains) == 360
    row = bridge.pick_chain_component()
    assert (row["COMPONENT_ID"], row["LINK_TYPE"], row["GRADE"]) == (
        "MC-CH-R4-SL-120",
        "studless",
        "R4",
    )
    assert float(row["SIZE_MM"]) == 120
    assert float(row["MBL_KN"]) == round(0.0274 * 120**2 * (44 - 0.08 * 120)) == 13573
    assert sum(r.startswith("MC-CH-R4-SL-120,") for r in rows) == 1
    largest = max(chains, key=lambda r: float(r.split(",")[4]))
    assert largest.startswith("MC-CH-R5-ST-222,chain,,222,41383,")
    assert ",stud-link," in largest
    catalog = tmp_path / "without_representative.csv"
    catalog.write_text(
        header + "".join(r for r in rows if not r.startswith("MC-CH-R4-SL-120,"))
    )
    with pytest.raises(RuntimeError, match="missing studless chain MC-CH-R4-SL-120"):
        bridge.pick_chain_component(catalog)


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


def test_published_riser_life_matches_the_hand_calculation(tmp_path):
    """Work the published life from the inputs the bridge sends to the solver.

    DNV-RP-C203 (October 2011) Table 2-2, class F1: log a = 14.832, m = 5 beyond
    1e6 cycles, so below 58.4 MPa. Wave ranges 4, 8, 13 and 20 MPa x 1.15 are 4.6,
    9.2, 14.95 and 23 MPa, all on that slope; the wall is below 25 mm, so there is
    no thickness penalty. Sum of n x S^5 in a year: 1.2e7 x 2,059.6 + 1.5e6 x
    65,908 + 6.0e4 x 746,803 + 1.0e3 x 6,436,343 = 1.74822e11; divided by
    10^14.832 = 6.7920e14 gives 2.5739e-4. VIV at 6 MPa: 0.2 Hz x 5% of a year =
    315,576 cycles x 7,776 / 6.7920e14 = 3.6e-6. Life = 1 / 2.6101e-4 = 3,831 years.
    """
    spec = importlib.util.spec_from_file_location(
        "_riser_live", ROOT / "scripts/demo/_riser_live.py"
    )
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    settings = bridge.build_cfg(tmp_path)["riser_fatigue"]
    assert settings["sn_curve"]["curve"] == "F1"
    assert settings["sn_curve"]["environment"] == "seawater_cp"
    assert "DNV-RP-C203 (October 2011)" in settings["sn_curve"]["basis"]
    (segment,) = settings["segments"]
    assert segment["wall_thickness_mm"] < 25.0
    wave, (viv,) = segment["wave"], segment["viv_cases"]
    knee = (10**11.299 / 1e6) ** (1 / 3)
    ranges = [s * wave["scf"] for s in wave["stress_ranges_MPa"]]
    assert max(ranges) < knee
    wave_year = sum(n * s**5 for n, s in zip(wave["cycles"], ranges)) / 10**14.832
    viv_cycles = viv["frequency_hz"] * viv["exposure_fraction"] * 365.25 * 24 * 3600
    viv_year = viv_cycles * viv["stress_range_MPa"] ** 5 / 10**14.832
    life = 1 / (wave_year + viv_year)
    html = (ROOT / "reports/hse/riser-fatigue-grounded-card.html").read_text("utf-8")
    metrics = {label: value for value, label in PANEL_METRIC.findall(html)}
    published = float(metrics["Min fatigue life"].removesuffix(" yr").replace(",", ""))
    assert published == pytest.approx(life, rel=0.01)
    assert metrics["Wave damage"] == f"{25 * wave_year:.4f}"
    assert metrics["VIV damage"] == f"{25 * viv_year:.4f}"
    assert "class F1" in html


def _generator(monkeypatch, asset: str, bsee: Path | None = FIXTURE):
    """The card script, with its incident file replaced by a fixture."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts/demo"))
    spec = importlib.util.spec_from_file_location(
        f"{asset}_card", ROOT / f"scripts/demo/generate_{asset}_grounded_card.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = bsee or ROOT / "no-such-incident-file.txt"
    monkeypatch.setattr(
        module, "ground_and_log", lambda mode: ground(mode, bsee_path=path)
    )
    return module


def _fake_digitalmodel(monkeypatch, asset: str, tmp_path: Path, script: str) -> None:
    solver = tmp_path / "python"
    solver.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    solver.chmod(0o755)
    monkeypatch.setattr(sys.modules[f"_{asset}_live"], "DM_PY", solver)
    monkeypatch.setattr(sys.modules[f"_{asset}_live"], "DM_ROOT", tmp_path)


ASSETS = pytest.mark.parametrize("asset", ["riser", "mooring"])


@ASSETS
@pytest.mark.parametrize(
    ("script", "reason"),
    [
        (None, "venv not found"),
        ("echo 'ValueError: sn_curve basis' >&2; exit 3", "ValueError: sn_curve basis"),
        ("exit 0", "produced no"),
    ],
    ids=["not-installed", "solver-error", "no-result-file"],
)
def test_failed_live_run_leaves_the_card_and_exits_with_an_error(
    monkeypatch, capsys, tmp_path, asset, script, reason
):
    generator = _generator(monkeypatch, asset)
    if script is None:
        bridge = sys.modules[f"_{asset}_live"]
        monkeypatch.setattr(bridge, "DM_PY", tmp_path / "missing")
    else:
        _fake_digitalmodel(monkeypatch, asset, tmp_path, script)
    card = tmp_path / "reports" / "card.html"
    card.parent.mkdir()
    card.write_bytes(b"published card")
    assert generator.main(["--out", str(card)]) != 0
    captured = capsys.readouterr()
    assert reason in captured.err
    assert "wrote" not in captured.out
    assert card.read_bytes() == b"published card"
    assert list(card.parent.iterdir()) == [card]


@ASSETS
def test_missing_incident_records_leave_the_card(monkeypatch, tmp_path, asset):
    generator = _generator(monkeypatch, asset, bsee=None)
    monkeypatch.setattr(generator, "build_live_analysis", lambda: generator.ANALYSIS)
    card = tmp_path / "card.html"
    card.write_bytes(b"published card")
    assert generator.main(["--out", str(card)]) != 0
    assert card.read_bytes() == b"published card"


@ASSETS
def test_placeholder_cannot_replace_the_published_card(monkeypatch, tmp_path, asset):
    generator = _generator(monkeypatch, asset)
    monkeypatch.setattr(
        generator, "write_card", lambda *args: pytest.fail("card written")
    )
    with pytest.raises(SystemExit) as stop:
        generator.main(["--illustrative"])
    assert stop.value.code != 0


@ASSETS
def test_placeholder_cannot_replace_other_card(monkeypatch, tmp_path, asset):
    fixture = (
        FIXTURE
        if asset == "mooring"
        else FIXTURE.with_name("bsee_riser_pressure_sample.txt")
    )
    generator = _generator(monkeypatch, asset, fixture)
    monkeypatch.setattr(sys.modules["_card_output"], "REPO", tmp_path)
    other = "mooring" if asset == "riser" else "riser"
    card = tmp_path / f"reports/hse/{other}-fatigue-grounded-card.html"
    card.parent.mkdir(parents=True)
    card.write_bytes(b"published card")
    with pytest.raises(SystemExit) as stop:
        generator.main(["--illustrative", "--out", str(card)])
    assert stop.value.code == 2
    assert card.read_bytes() == b"published card"


def test_riser_corrosion_sensitivity(monkeypatch):
    analysis = _analysis(monkeypatch, "riser", 3828)
    page = ROOT / "reports/hse/riser-fatigue-grounded-card.html"
    for text in (analysis.basis, page.read_text(encoding="utf-8")):
        assert "assumed seawater free-corrosion sensitivity" in text
        assert "64 yr" in text
        assert "bore fluid is unknown" in text


def test_riser_weld_assumptions(monkeypatch):
    analysis = _analysis(monkeypatch, "riser", 3828)
    page = ROOT / "reports/hse/riser-fatigue-grounded-card.html"
    for text in (analysis.method + analysis.basis, page.read_text(encoding="utf-8")):
        assert "assumed F1/F3 offset boundary" in text
        assert "SCF 1.0 is unverified" in text
        assert "wave SCF of 1.15" in text
        assert "Table 2-4" not in text


def test_good_live_run_replaces_the_card(monkeypatch, tmp_path):
    generator = _generator(monkeypatch, "mooring")
    live = AnalysisSummary(title="Synthetic", headline="Synthetic live result")
    monkeypatch.setattr(generator, "build_live_analysis", lambda: live)
    card = tmp_path / "card.html"
    card.write_bytes(b"old card")
    assert generator.main(["--out", str(card)]) == 0
    assert "Synthetic live result" in card.read_text(encoding="utf-8")
