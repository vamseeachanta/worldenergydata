"""Drilling pack rows for the depth term and the duration law match the code (#2687, part of #1342)."""

from pathlib import Path

import pytest

from worldenergydata.drilling import BatchDrillingEconomics, DrillCampaign, DrillingSite

ROOT = Path(__file__).resolve().parents[3]
PACK = (
    ROOT
    / "packages/worldenergydata-drilling/src/worldenergydata/drilling/docs/agent-pack.md"
)
FORMULA = "`max(mean_MD/400 + mean_water_depth/2000 + 10, 30)` days"


def _row(label, marker=""):
    rows = [
        line
        for line in PACK.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| {label} |") and marker in line
    ]
    assert len(rows) == 1, label
    return rows[0]


def _campaign(depths):
    wells = [
        DrillingSite(
            well_id=f"W{i}",
            field_name="Synthetic field",
            location_coords=(0, 0),
            water_depth_ft=wd,
            planned_md_ft=md,
            well_type="development",
        )
        for i, (md, wd) in enumerate(depths, start=1)
    ]
    return DrillCampaign(
        campaign_id="c",
        rig_name="r",
        wells=wells,
        rig_day_rate_usd=1,
        mobilization_cost_usd=0,
        learning_curve_factor=0.85,
    )


def test_depth_row_states_the_implemented_formula_only():
    row = _row("Depth heuristic")
    assert FORMULA in row
    assert "60 days" not in row and "20-day" not in row and "20 day" not in row
    assert "requires wells" in row


@pytest.mark.parametrize(
    "depths",
    [
        [(8000, 0)],  # floor governs: 30 days
        [(12000, 4000), (16000, 6000)],  # 35 + 2.5 + 10 = 47.5 days
        [(20000, 7000), (24000, 9000), (28000, 5000)],
    ],
)
def test_pack_formula_equals_the_code(depths):
    md = sum(d[0] for d in depths) / len(depths)
    wd = sum(d[1] for d in depths) / len(depths)
    expected = max(md / 400 + wd / 2000 + 10, 30)
    got = BatchDrillingEconomics()._estimate_base_well_days(_campaign(depths))
    assert got == pytest.approx(expected, abs=1e-12)


def test_duration_row_is_per_well_and_keeps_unverified_source():
    row = _row("Duration", "T(N)=")  # the method-table row, not the map row
    assert "cumulative average" not in row.replace("cumulative-average reading", "")
    assert "per-well" in row and "sum" in row
    assert "UNVERIFIED" in row and "#1342" in row
