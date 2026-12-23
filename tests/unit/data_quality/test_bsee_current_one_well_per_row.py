"""Each row of a table under bsee/current/ describes one well (PRO-132, #2342).

The reference is ``wells/well_data.csv``, rebuilt from BSEE's borehole file
(#2386): one row per well number. A row of another table belongs to its well
when the well number is in that table, the well name or name suffix agrees,
and its dates do not fall before the well was spudded. BSEE reports a weekly
activity from the start of the week, so a date up to seven days before the spud
date is accepted.

The ten 100-row samples deleted by #2342 failed these checks: for example 98
of 100 production rows were dated before the well's spud date.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
CURRENT = ROOT / "data" / "modules" / "bsee" / "current"
SPUD_TOLERANCE = pd.Timedelta(days=7)

# table -> (name check, date columns that cannot precede the spud date)
WELL_TABLES = {
    "operations/well_activity_summary.csv": ("WELL_NAME", ["WAR_START_DT"]),
    "operations/well_activity_bop_tests.csv": (None, ["BOP_TEST_DATE"]),
    "operations/ST_BP_and_tree_height.csv": ("SUFFIX", []),
}
NOT_WELL_TABLES = {
    "wells/well_data.csv": "the reference table itself",
    "infrastructure/all_bsee_blocks.csv": "field codes, no well number",
}
SURVEYS = "wells/well_directional_surveys.csv"
# 1e-5 degrees is about 1 m; the survey prints six decimals.
SURFACE_TOLERANCE_DEG = 1e-5


def _read(relpath: str) -> pd.DataFrame:
    return pd.read_csv(CURRENT / relpath, dtype=str, low_memory=False)


@pytest.fixture(scope="module")
def wells() -> pd.DataFrame:
    table = _read("wells/well_data.csv")
    table["API_WELL_NUMBER"] = table["API_WELL_NUMBER"].str.strip()
    assert table["API_WELL_NUMBER"].is_unique
    return table.set_index("API_WELL_NUMBER")


def _dates(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, errors="coerce", format="mixed")


def test_every_table_under_current_is_checked_or_excused():
    tables = {p.relative_to(CURRENT).as_posix() for p in CURRENT.glob("*/*.csv")}
    assert tables == set(WELL_TABLES) | set(NOT_WELL_TABLES) | {SURVEYS}


def test_well_data_has_one_row_per_well_number(wells):
    assert len(wells) > 0
    assert wells.index.notna().all()


@pytest.mark.parametrize("relpath", sorted(WELL_TABLES))
def test_each_row_describes_one_well(relpath, wells):
    name_check, date_columns = WELL_TABLES[relpath]
    table = _read(relpath)
    api = table["API_WELL_NUMBER"].str.strip()
    missing = sorted(set(api) - set(wells.index))
    assert missing == [], f"{relpath}: well numbers not in well_data.csv: {missing[:5]}"
    well = wells.loc[api].reset_index(drop=True)
    table = table.reset_index(drop=True)

    if name_check == "WELL_NAME":
        differ = table["WELL_NAME"].str.strip() != well["WELL_NAME"].str.strip()
        assert (
            not differ.any()
        ), f"{relpath}: {int(differ.sum())} rows name another well"
    elif name_check == "SUFFIX":
        suffix = (
            "ST"
            + table["WELL_NM_ST_SFIX"].str.strip().str.zfill(2)
            + "BP"
            + table["WELL_NM_BP_SFIX"].str.strip().str.zfill(2)
        )
        differ = suffix != well["WELL_NAME_SUFFIX"].str.strip()
        assert (
            not differ.any()
        ), f"{relpath}: {int(differ.sum())} suffixes of another well"

    spud = _dates(well["WELL_SPUD_DATE"])
    for column in date_columns:
        early = _dates(table[column]) < spud - SPUD_TOLERANCE
        assert (
            not early.any()
        ), f"{relpath}: {int(early.sum())} rows dated {column} before the spud date"


def test_each_survey_station_belongs_to_its_well(wells):
    """The survey sample was a Git LFS pointer until #2342 committed its bytes.

    Each well's first station sits at that well's surface location, and no
    station lies deeper than the well's total measured depth.
    """
    table = _read(SURVEYS)
    assert len(table) == 100
    api = table["API_WELL_NUMBER"].str.strip()
    missing = sorted(set(api) - set(wells.index))
    assert missing == [], f"survey wells not in well_data.csv: {missing}"
    for number, stations in table.groupby(api, sort=False):
        well = wells.loc[number]
        first = stations.iloc[0]
        for axis in ("SURF_LATITUDE", "SURF_LONGITUDE"):
            gap = abs(float(first[axis]) - float(well[axis]))
            assert gap < SURFACE_TOLERANCE_DEG, (number, axis, gap)
        depth = pd.to_numeric(stations["SURVEY_POINT_MD"])
        assert depth.is_monotonic_increasing, number
        assert depth.max() <= float(well["BH_TOTAL_MD"]), number


def _survey_dictionary_rows() -> dict[str, str]:
    """Column -> meaning, from the survey table of ``DATA_DICTIONARY.md``."""
    text = (CURRENT.parent / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    section = text.split(f"## `{SURVEYS}`", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0].startswith("`"):
            rows[cells[0].strip("`")] = cells[1]
    return rows


def test_survey_deltas_are_offsets_from_the_surface_location(wells):
    """``SURF_*`` of a station is the well's surface plus that station's delta.

    BSEE measures DELTA_X and DELTA_Y from the well's surface location, so the
    last two columns give the station's own coordinates. Summing the deltas
    station by station, as an offset from the previous station, misses the
    printed coordinates by up to 0.17 degrees.
    """
    table = _read(SURVEYS)
    api = table["API_WELL_NUMBER"].str.strip()
    for axis, delta in (("SURF_LONGITUDE", "DELTA_X"), ("SURF_LATITUDE", "DELTA_Y")):
        surface = wells.loc[api, axis].astype(float).to_numpy()
        station = surface + table[delta].astype(float).to_numpy()
        gap = abs(station - table[axis].astype(float).to_numpy())
        assert gap.max() < SURFACE_TOLERANCE_DEG, (axis, gap.max())

    meaning = _survey_dictionary_rows()
    for delta in ("DELTA_X", "DELTA_Y"):
        assert "from the well's surface location" in meaning[delta], meaning[delta]
    for column in ("SURF_LONGITUDE", "SURF_LATITUDE"):
        assert meaning[column].startswith("Station "), meaning[column]
