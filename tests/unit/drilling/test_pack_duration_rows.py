"""Check drilling pack formulas and BSEE duration comparisons (#2687, #1342)."""

from datetime import date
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


# First five API numbers in BSEE's Borehole Online Query, ascending, 2027-01-01.
# https://www.data.bsee.gov/Well/Borehole/ (US federal government work).
# Preserve the published inputs independently of the pack and future data refreshes.
@pytest.mark.parametrize(
    "api, spud, td, md_ft, water_ft",
    [
        ("012032016500", "1984-09-24", "1985-03-10", 21678, 45),
        ("012032027100", "1991-11-27", "1992-04-27", 22646, 46),
        ("012032029300", "2002-03-28", "2002-07-31", 22160, 45),
        ("012032030900", "2009-01-02", "2009-05-08", 21711, 45),
        ("043110009100", "1967-03-12", "1967-03-19", 5000, 150),
    ],
)
def test_bsee_elapsed_days_and_depth_estimate(api, spud, td, md_ft, water_ft):
    """Compare each single-well estimate with its independent calendar interval."""
    cells = [cell.strip() for cell in _row(api).strip("|").split("|")]
    elapsed = (date.fromisoformat(td) - date.fromisoformat(spud)).days
    assert cells[:6] == [api, spud, td, str(md_ft), str(water_ft), str(elapsed)]
    estimate, difference = map(float, cells[6:])

    # At 1 USD/day with no mobilization, one well's cost equals its base days.
    campaign = _campaign([(md_ft, water_ft)])
    days = BatchDrillingEconomics().batch_vs_standalone_npv(campaign)["batch_npv"]
    assert days == pytest.approx(estimate, abs=1e-9)
    assert days - elapsed == pytest.approx(difference, abs=1e-9)
