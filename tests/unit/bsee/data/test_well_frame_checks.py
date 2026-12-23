"""Frame-level pandera checks on the BSEE borehole table (#2598)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.data import frame_checks
from worldenergydata.bsee.data.frame_checks import (
    check_well_frame,
    load_well_frame,
    pandera_available,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
TRACKED_WELLS = (
    REPO_ROOT / "data" / "modules" / "bsee" / "current" / "wells" / "well_data.csv"
)

needs_pandera = pytest.mark.skipif(
    not pandera_available(),
    reason="pandera not installed (worldenergydata-bsee[validate])",
)


def _good_rows() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608124001100", "608124001101", "043012345600"],
            "REGION_CODE": ["G", "G", "P"],
            "WATER_DEPTH": ["6900", "", "1200"],
            "BH_TOTAL_MD": ["30000", "28000", "9000"],
            "WELL_BORE_TVD": ["29000", "27950", "8800"],
            # Pacific row lies outside the GoM box, which is allowed.
            "SURF_LATITUDE": ["26.1", "26.2", "34.3"],
            "SURF_LONGITUDE": ["-90.5", "-90.6", "-119.8"],
            "BOTM_LATITUDE": ["26.11", "", "34.31"],
            "BOTM_LONGITUDE": ["-90.51", "", "-119.81"],
        }
    )


def test_missing_pandera_reports_skipped(monkeypatch):
    monkeypatch.setattr(frame_checks, "_pandera", lambda: None)
    report = check_well_frame(_good_rows())
    assert report == {"status": "skipped", "rows": 3, "failures": []}


@needs_pandera
def test_good_frame_passes():
    assert check_well_frame(_good_rows())["status"] == "passed"


@needs_pandera
@pytest.mark.parametrize(
    "column, row, value, check_name",
    [
        ("API_WELL_NUMBER", 1, "608124001100", "field_uniqueness"),
        ("API_WELL_NUMBER", 0, "60812400110", "str_matches"),
        ("WATER_DEPTH", 0, "-5", "in_range"),
        ("WATER_DEPTH", 0, "15000", "in_range"),
        ("SURF_LATITUDE", 0, "40.0", "gom_surface_location_in_box"),
        ("BOTM_LONGITUDE", 0, "-70.0", "gom_bottom_location_in_box"),
        ("WELL_BORE_TVD", 0, "31000", "tvd_not_deeper_than_md"),
    ],
)
def test_each_rule_catches_its_defect(column, row, value, check_name):
    df = _good_rows()
    df.loc[row, column] = value
    report = check_well_frame(df)
    assert report["status"] == "failed"
    hits = [f for f in report["failures"] if check_name in f["check"]]
    assert len(hits) == 1, report["failures"]
    assert hits[0]["index"] == row


@needs_pandera
def test_report_mode_returns_frame_unchanged_and_raise_mode_raises(tmp_path):
    df = _good_rows()
    df.loc[0, "WATER_DEPTH"] = "-5"
    path = tmp_path / "well_data.csv"
    df.to_csv(path, index=False)

    frame, report = load_well_frame(path)
    assert len(frame) == 3
    assert frame["API_WELL_NUMBER"].tolist() == df["API_WELL_NUMBER"].tolist()
    assert report["status"] == "failed"

    with pytest.raises(ValueError, match="BSEE well frame check"):
        load_well_frame(path, raise_on_error=True)


@needs_pandera
@pytest.mark.skipif(not TRACKED_WELLS.exists(), reason="tracked BSEE well file absent")
def test_tracked_bsee_well_file_passes():
    """The public borehole file on main (57,533 rows) meets every rule."""
    frame, report = load_well_frame(TRACKED_WELLS)
    assert len(frame) > 50_000
    assert report["status"] == "passed", report["failures"][:5]
