"""Production tables stay sourced, and liquids never mix with oil equivalent."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlparse

import pandas as pd
import pytest

from worldenergydata.offshore_value_chain import production

YEARS = set(range(2019, 2026))
COMPANIES = {
    "Petrobras",
    "Shell",
    "ExxonMobil",
    "BP",
    "TotalEnergies",
    "Equinor",
    "Chevron",
    "CNOOC",
}


@pytest.fixture(scope="module")
def operated():
    return production.load_operated()


@pytest.fixture(scope="module")
def reported():
    return production.load_company_reported()


@pytest.fixture(scope="module")
def world():
    return production.load_world()


@pytest.fixture(scope="module")
def search_log():
    return pd.read_csv(production.CURATED / "world_offshore_search_log.csv")


def test_every_row_is_sourced(operated, reported, world, search_log):
    for frame in (operated, reported, world, search_log):
        for url in frame["SOURCE_URL"]:
            parts = urlparse(url)
            assert parts.scheme == "https" and parts.netloc and " " not in url
        for day in frame["ACCESS_DATE"]:
            date.fromisoformat(day)


def test_no_duplicates(operated, reported, world):
    assert not operated.duplicated(["REGION", "OPERATOR", "YEAR"]).any()
    assert not reported.duplicated(["COMPANY", "YEAR", "SCOPE"]).any()
    assert not world.duplicated(["YEAR", "PUBLISHER"]).any()


def test_operated_covers_three_regions_and_full_years(operated):
    for region in ("US Gulf", "Brazil", "Norway"):
        rows = operated[operated["REGION"] == region]
        assert set(rows["YEAR"]) == YEARS
    assert set(operated["BASIS"]) == {"operated"}
    assert set(operated["MONTHS_COVERED"]) == {12}
    volumes = operated[list(production.UNITS)]
    assert volumes.notna().all().all() and (volumes >= 0).all().all()
    assert operated["TOTAL_KBOED"].max() < 6000


def test_operators_add_up_to_the_published_region_total(operated):
    for _, rows in operated.groupby(["REGION", "YEAR"]):
        is_total = rows["ROW_TYPE"] == "region_total"
        published = rows[is_total].squeeze()
        for column in ("LIQUIDS_KBD", "TOTAL_KBOED"):
            added, _ = production.total(rows[~is_total], column)
            assert added == pytest.approx(published[column], rel=0.001)


def test_oil_equivalent_is_liquids_plus_gas(operated):
    added = operated["LIQUIDS_KBD"] + operated["GAS_KBOED"]
    assert (added - operated["TOTAL_KBOED"]).abs().max() < 0.01


def test_every_company_has_2025_and_a_basis(reported):
    whole = reported[reported["SCOPE"] == "total_company"]
    pairs = set(zip(whole["COMPANY"], whole["YEAR"]))
    assert pairs == {(name, year) for name in COMPANIES for year in YEARS}
    assert whole["TOTAL_KBOED"].between(1000, 6000).all()
    assert set(reported["BASIS"]) == {"company_share", "equity"}
    assert reported["BASIS_NOTE"].notna().all()


def test_liquids_never_exceed_oil_equivalent(reported):
    both = reported.dropna(subset=["LIQUIDS_KBD", "TOTAL_KBOED"])
    assert (both["LIQUIDS_KBD"] < both["TOTAL_KBOED"]).all()


def test_petrobras_layers_match_its_brazil_liquids(reported):
    rows = reported[(reported["COMPANY"] == "Petrobras") & (reported["YEAR"] == 2025)]
    liquids = rows.set_index("SCOPE")["LIQUIDS_KBD"]
    layers = liquids.drop(["Brazil", "total_company"])
    assert layers.sum() == pytest.approx(liquids["Brazil"], abs=2)


def test_world_totals_are_marked_as_estimates(world):
    assert set(world["IS_ESTIMATE"]) == {"yes"}
    assert world["LIQUIDS_MBD"].between(20, 35).all()
    assert not [name for name in world.columns if "BOE" in name]


def test_search_log_covers_the_three_agencies(search_log):
    publishers = " ".join(search_log["PUBLISHER"])
    for agency in ("Energy Information", "International Energy", "Energy Institute"):
        assert agency in publishers


def test_barrels_and_oil_equivalent_cannot_be_added():
    assert production.add_volumes([(1.5, "b/d"), (2.5, "b/d")]) == (4.0, "b/d")
    with pytest.raises(ValueError, match="units"):
        production.add_volumes([(28.0, "million b/d"), (50.0, "million boe/d")])


def test_totals_reject_rows_that_do_not_belong_together(operated, reported):
    gulf = operated[operated["REGION"] == "US Gulf"]
    latest = gulf[gulf["YEAR"] == 2025]
    operators = latest[latest["ROW_TYPE"] != "region_total"]
    value, unit = production.total(operators, "LIQUIDS_KBD")
    assert unit == "thousand b/d" and value > 1000

    company = reported[reported["YEAR"] == 2025]
    whole = company[company["SCOPE"] == "total_company"]
    for rows, column in (
        (latest, "LIQUIDS_KBD"),
        (gulf[gulf["ROW_TYPE"] == "operator"], "LIQUIDS_KBD"),
        (pd.concat([operators, whole]), "TOTAL_KBOED"),
        (whole, "TOTAL_KBOED"),
        (company[company["COMPANY"] == "CNOOC"], "TOTAL_KBOED"),
        (whole[whole["COMPANY"] == "Petrobras"], "LIQUIDS_KBD"),
        (operators, "YEAR"),
        (operators.iloc[:0], "LIQUIDS_KBD"),
    ):
        with pytest.raises(ValueError):
            production.total(rows, column)
