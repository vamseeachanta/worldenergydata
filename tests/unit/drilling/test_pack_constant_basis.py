"""Each duration-law constant has its own basis row in the drilling pack (#1342).

The pack table states value, units, basis and calibration range per constant.
These tests read the value from the pack and check it against the code's
behaviour, so a changed constant or a changed row fails here. They do not
qualify any constant: every basis stays UNVERIFIED until a public drilling
source is cited.
"""

import inspect
from pathlib import Path

import pytest

from worldenergydata.drilling import BatchDrillingEconomics, DrillCampaign, DrillingSite
from worldenergydata.drilling.batch_economics import bsee_batch_detector

ROOT = Path(__file__).resolve().parents[3]
PACK = (
    ROOT
    / "packages/worldenergydata-drilling/src/worldenergydata/drilling/docs/agent-pack.md"
)
HEADER = "| Constant | Value | Units | Used by | Basis | Calibration range |"
CONSTANTS = [
    "Default learning factor",
    "Detector fallback factor",
    "Detector factor bounds",
    "Measured-depth rate",
    "Water-depth rate",
    "Fixed duration",
    "Duration floor",
]


def _table():
    lines = PACK.read_text(encoding="utf-8").splitlines()
    assert lines.count(HEADER) == 1, "constant-basis table missing"
    start = lines.index(HEADER) + 2  # skip the separator row
    rows = {}
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        assert len(cells) == 6, line
        assert cells[0] not in rows, f"duplicate constant: {cells[0]}"
        rows[cells[0]] = dict(
            zip(["value", "units", "used", "basis", "range"], cells[1:])
        )
    return rows


def _value(name):
    return float(_table()[name]["value"])


def _days(md_ft, wd_ft):
    well = DrillingSite(
        well_id="W1",
        field_name="Synthetic field",
        location_coords=(0, 0),
        water_depth_ft=wd_ft,
        planned_md_ft=md_ft,
        well_type="development",
    )
    campaign = DrillCampaign(
        campaign_id="c",
        rig_name="r",
        wells=[well],
        rig_day_rate_usd=1,
        mobilization_cost_usd=0,
    )
    return BatchDrillingEconomics()._estimate_base_well_days(campaign)


def test_table_lists_every_constant_once_and_unverified():
    rows = _table()
    assert list(rows) == CONSTANTS
    for name, row in rows.items():
        assert row["basis"].startswith("UNVERIFIED") and "#1342" in row["basis"], name
        assert row["range"] == "none established", name
        assert row["units"], name
        assert row["used"], name


def test_learning_factor_rows_match_the_code_defaults():
    factor = _value("Default learning factor")
    assert DrillCampaign.model_fields["learning_curve_factor"].default == factor
    for method in ("learning_curve_time", "break_even_n_wells"):
        sig = inspect.signature(getattr(BatchDrillingEconomics, method))
        assert sig.parameters["lc_factor"].default == factor, method
    assert bsee_batch_detector._DEFAULT_FACTOR == _value("Detector fallback factor")
    low, high = _table()["Detector factor bounds"]["value"].strip("[]").split(",")
    assert bsee_batch_detector._FACTOR_BOUNDS == (float(low), float(high))


def test_depth_rows_reproduce_the_code():
    md_rate = _value("Measured-depth rate")
    wd_rate = _value("Water-depth rate")
    fixed = _value("Fixed duration")
    floor = _value("Duration floor")
    # Above the floor, each depth term changes the duration at its own rate.
    assert _days(40000, 0) - _days(20000, 0) == pytest.approx(20000 / md_rate)
    assert _days(20000, 8000) - _days(20000, 0) == pytest.approx(8000 / wd_rate)
    assert _days(20000, 0) == pytest.approx(20000 / md_rate + fixed)
    # A shallow well is held at the floor.
    assert _days(400, 0) == pytest.approx(floor)
