"""Pin the committed LNG operating-plants table (refs #1092).

The curation review of 18 December 2026 lists
``cost/curated/lng_operating_plants.csv`` as confirmed row by row but with no
test that pins it. These checks keep every row cited and inside plain physical
bounds. Counts and totals are those of the committed table (accessed
2026-12-17, IGU World LNG Report 2025 Appendix 1); a deliberate data change
updates them in the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
TABLE = ROOT / "data" / "modules" / "cost" / "curated" / "lng_operating_plants.csv"
COLUMNS = [
    "PLANT_ID",
    "PLANT",
    "COUNTRY",
    "STATUS",
    "OPERATING_MTPA",
    "START_YEAR",
    "LAT",
    "LON",
    "CAP_SOURCE_URL",
    "CAP_SOURCE_LOCATOR",
    "COORD_SOURCE_URL",
    "LICENCE",
    "ACCESSED_DATE",
    "VERIFIED",
    "NOTE",
]


@pytest.fixture(scope="module")
def plants() -> pd.DataFrame:
    return pd.read_csv(TABLE, dtype={"PLANT_ID": str})


def test_columns_rows_and_keys(plants):
    assert list(plants.columns) == COLUMNS
    assert len(plants) == 54
    assert plants["PLANT_ID"].is_unique
    assert plants["PLANT_ID"].str.fullmatch(r"[a-z0-9_]+").all()


def test_every_row_is_cited_and_verified(plants):
    for column in ("CAP_SOURCE_URL", "COORD_SOURCE_URL"):
        assert plants[column].str.match(r"https://\S+$").all(), column
    for column in ("PLANT", "COUNTRY", "CAP_SOURCE_LOCATOR", "LICENCE"):
        assert plants[column].fillna("").str.strip().ne("").all(), column
    assert set(plants["VERIFIED"]) == {"yes"}
    assert (
        plants["ACCESSED_DATE"]
        .map(lambda v: bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v))))
        .all()
    )
    assert pd.to_datetime(plants["ACCESSED_DATE"]).le(pd.Timestamp("2026-12-31")).all()


def test_values_stay_in_physical_bounds(plants):
    assert set(plants["STATUS"]) <= {"operating", "idle", "shut"}
    # Nameplate capacity in million tonnes per annum: positive and finite.
    assert plants["OPERATING_MTPA"].gt(0).all()
    # The first commercial LNG export plant (Arzew, Algeria) started in 1964.
    assert plants["START_YEAR"].between(1964, 2026).all()
    assert plants["LAT"].between(-90, 90).all()
    assert plants["LON"].between(-180, 180).all()


def test_capacity_totals_by_status(plants):
    """Totals of the committed rows, in MTPA (sum of the OPERATING_MTPA column)."""
    totals = plants.groupby("STATUS")["OPERATING_MTPA"].sum().round(2).to_dict()
    assert totals == {"idle": 6.7, "operating": 514.94, "shut": 3.2}


def test_non_operating_rows_say_why(plants):
    """A shut or idle plant carries a note, so it is not read as capacity."""
    stopped = plants[plants["STATUS"] != "operating"]
    assert len(stopped) == 2
    assert stopped["NOTE"].fillna("").str.strip().ne("").all()
