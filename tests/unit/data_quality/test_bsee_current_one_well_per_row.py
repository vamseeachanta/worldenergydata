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
    "wells/well_directional_surveys.csv": "Git LFS pointer, no rows (#2342)",
}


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
    assert tables == set(WELL_TABLES) | set(NOT_WELL_TABLES)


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
