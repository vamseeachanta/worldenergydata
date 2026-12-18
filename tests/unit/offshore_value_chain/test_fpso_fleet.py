"""The FPSO table is sourced, has one row per unit and matches reported counts."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlparse

import pandas as pd
import pytest

from worldenergydata.offshore_value_chain import fpso_fleet

FLEET_COLUMNS = (
    "UNIT_NAME UNIT_TYPE FLEET OWNER OWNERSHIP OWNERSHIP_NOTE OPERATOR CLIENT FIELD "
    "COUNTRY FIRST_OIL_YEAR STATUS STATUS_DATE OIL_CAPACITY_BPD GAS_CAPACITY_MMSCFD "
    "STORAGE_BBL SOURCE_TYPE SOURCE_URL SOURCE_LOCATOR ACCESS_DATE NOTES"
).split()
OWNED = {"owned", "part_owned"}


@pytest.fixture(scope="module")
def fleet():
    return fpso_fleet.load_fleet()


@pytest.fixture(scope="module")
def counts():
    return fpso_fleet.load_counts()


def test_schema(fleet):
    assert list(fleet.columns) == FLEET_COLUMNS
    assert set(fleet["UNIT_TYPE"]) == {"FPSO", "FSO", "other"}
    assert set(fleet["OWNERSHIP"]) == OWNED | {
        "operated_only",
        "built_for_client",
        "not_stated",
    }
    assert set(fleet["STATUS"]) == {
        "operating",
        "idle",
        "decommissioning",
        "under_construction",
        "not_stated",
    }


def test_every_row_is_sourced(fleet, counts):
    for frame in (fleet, counts):
        assert frame["SOURCE_LOCATOR"].notna().all()
        for url in frame["SOURCE_URL"]:
            parts = urlparse(url)
            assert parts.scheme == "https" and parts.netloc
        for day in frame["ACCESS_DATE"]:
            date.fromisoformat(day)


def test_one_row_per_unit(fleet):
    names = (
        fleet["UNIT_NAME"].str.casefold().str.replace(r"^(fpso|fso) ", "", regex=True)
    )
    assert names.is_unique


def test_ranges(fleet):
    for column, low, high in (
        ("FIRST_OIL_YEAR", 1975, 2035),
        ("OIL_CAPACITY_BPD", 5_000, 300_000),
        ("GAS_CAPACITY_MMSCFD", 1, 1_000),
        ("STORAGE_BBL", 100_000, 3_000_000),
    ):
        assert fleet[column].dropna().between(low, high).all(), column
    producing = fleet[fleet["STATUS"] == "operating"]
    accessed = producing["ACCESS_DATE"].str[:4].astype(int)
    years = producing["FIRST_OIL_YEAR"]
    assert (years.isna() | (years <= accessed)).all()


def test_owner_is_named_only_when_the_source_supports_it(fleet):
    assert fleet.loc[fleet["OWNERSHIP"].isin(OWNED), "OWNER"].notna().all()
    unknown = fleet["OWNERSHIP"].isin(["built_for_client", "not_stated"])
    assert fleet.loc[unknown, "OWNER"].isna().all()
    sold = fleet.set_index("UNIT_NAME").loc["BW Pioneer"]
    assert sold["FLEET"] == "BW Offshore" and sold["OWNER"] == "Murphy Oil"


def test_units_add_up_to_the_count_each_company_reports(fleet, counts):
    checked = set()
    for row in counts.to_dict("records"):
        if pd.isna(row["TABLE_COUNT"]):
            with pytest.raises(ValueError):
                fpso_fleet.select_units(fleet, row)
            continue
        listed = len(fpso_fleet.select_units(fleet, row))
        assert listed == row["TABLE_COUNT"], row["COUNT_LABEL"]
        if pd.isna(row["REPORTED_COUNT"]):
            continue
        assert row["REPORTED_COUNT"] - listed == row["DIFFERENCE"]
        if row["DIFFERENCE"]:
            assert pd.notna(row["DIFFERENCE_REASON"]), row["COUNT_LABEL"]
        else:
            checked.add(row["COMPANY"])
    # CNOOC publishes no count, and Petrobras no list of units.
    assert set(fleet["FLEET"]) - checked == {"CNOOC"}


def test_modec_count_is_settled(fleet, counts):
    modec = counts[counts["COMPANY"] == "MODEC"].set_index("AS_OF")["REPORTED_COUNT"]
    assert modec["2026-04-30"] == 21 and modec["2024-12-31"] == 18
