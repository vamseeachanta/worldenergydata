"""The support vessel table is sourced, unique and close to reported counts."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlparse

import pandas as pd
import pytest

from worldenergydata.offshore_value_chain import support_vessels

COLUMNS = (
    "VESSEL_NAME IMO_NUMBER VESSEL_TYPE SOURCE_LABEL FLEET OWNERSHIP "
    "REGISTERED_OWNER OPERATOR YEAR_BUILT FLAG DECK_AREA_M2 BOLLARD_PULL_T DP_CLASS "
    "SPEC_BASIS STATUS SOURCE_TYPE SOURCE_URL SOURCE_LOCATOR IMO_SOURCE_URL "
    "ACCESS_DATE NOTES"
).split()
TIDEWATER_MARGIN = 0.01


@pytest.fixture(scope="module")
def vessels():
    return support_vessels.load_vessels()


@pytest.fixture(scope="module")
def counts():
    return support_vessels.load_counts()


def test_schema(vessels):
    assert list(vessels.columns) == COLUMNS
    assert set(vessels["VESSEL_TYPE"]) <= {
        "PSV",
        "AHTS",
        "MPSV",
        "FSIV",
        "crew",
        "tug",
        "liftboat",
        "well_intervention",
        "other",
    }
    assert set(vessels["OWNERSHIP"]) == {"owned", "managed", "not_stated"}
    assert set(vessels["SPEC_BASIS"]) == {"own_source", "sister_vessel"}
    assert set(vessels["STATUS"]) == {"not_stated", "under_construction"}
    assert set(vessels["DP_CLASS"].dropna()) == {"DP-1", "DP-2", "DP-3"}


def test_every_row_is_sourced(vessels, counts):
    for frame in (vessels, counts):
        assert frame["SOURCE_LOCATOR"].notna().all()
        urls = list(frame["SOURCE_URL"])
        if "IMO_SOURCE_URL" in frame:
            urls += list(frame["IMO_SOURCE_URL"].dropna())
        for url in urls:
            parts = urlparse(url)
            assert parts.scheme == "https" and parts.netloc
        for day in frame["ACCESS_DATE"]:
            date.fromisoformat(day)


def test_imo_numbers(vessels):
    numbers = vessels["IMO_NUMBER"].dropna()
    assert numbers.is_unique
    assert numbers.map(support_vessels.imo_is_valid).all()
    assert (vessels["IMO_SOURCE_URL"].notna() == vessels["IMO_NUMBER"].notna()).all()


@pytest.mark.parametrize(
    "number",
    ["9644147", "964414", "IMO9644146", "", "²²²²²²²", None, False, float("nan")],
)
def test_bad_imo_numbers_are_rejected(number):
    assert support_vessels.imo_is_valid("9644146")
    assert not support_vessels.imo_is_valid(number)


def test_no_vessel_twice_in_a_fleet(vessels):
    names = vessels["VESSEL_NAME"].str.casefold()
    assert (
        not pd.DataFrame({"fleet": vessels["FLEET"], "name": names}).duplicated().any()
    )


def test_ranges(vessels):
    assert vessels["YEAR_BUILT"].dropna().between(1970, 2030).all()
    assert vessels["BOLLARD_PULL_T"].dropna().between(20, 500).all()
    crew = vessels["VESSEL_TYPE"] == "crew"
    assert vessels.loc[crew, "DECK_AREA_M2"].dropna().between(5, 200).all()
    assert vessels.loc[~crew, "DECK_AREA_M2"].dropna().between(30, 5_000).all()


def test_flags_are_country_names(vessels):
    flags = vessels["FLAG"].dropna()
    assert flags.str.fullmatch(r"[A-Z][A-Za-z ]{3,}( \(NIS\))?").all()


def test_listed_vessels_match_the_counts_table(counts):
    coverage = support_vessels.coverage().set_index("FLEET")
    stored = counts.set_index("FLEET")
    assert (coverage["LISTED_COUNT"] == stored["LISTED_COUNT"]).all()

    reported = stored["AVAILABILITY"] == "reported"
    assert (stored["REPORTED_COUNT"].notna() == reported).all()
    gaps = coverage["GAP"].fillna(0) != 0
    assert stored.loc[gaps | ~reported, "GAP_REASON"].notna().all()

    tidewater = coverage.loc["Tidewater"]
    assert abs(tidewater["GAP"]) / tidewater["REPORTED_COUNT"] <= TIDEWATER_MARGIN


def test_every_fleet_has_a_count_row(vessels, counts):
    assert set(vessels["FLEET"]) - set(counts["FLEET"]) == {
        "Solstad (group not stated)"
    }
