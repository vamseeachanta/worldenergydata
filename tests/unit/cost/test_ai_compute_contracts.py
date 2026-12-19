"""Counts, hand-calculated prices and table shape for the AI campus evidence of 19 Dec 2026."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

CURATED = Path(__file__).resolve().parents[3] / "data" / "modules" / "cost" / "curated"

CONTRACT_COLUMNS = [
    "CONTRACT_ID",
    "OPERATOR",
    "COUNTERPARTY",
    "CONTRACT_TYPE",
    "SOURCE_TYPE",
    "TOTAL_VALUE_MM",
    "TERM_YEARS_MIN",
    "TERM_YEARS_MAX",
    "CAPACITY_MW",
    "CAPACITY_BOUND",
    "CAPACITY_BASIS",
    "PRICE_MM_PER_MW_YEAR_LOW",
    "PRICE_MM_PER_MW_YEAR_HIGH",
    "PRICE_BOUND",
    "PREPAYMENT",
    "CHIP",
    "CONTRACT_DATE",
    "SOURCE_ID",
    "NOTE",
]
SOURCE_COLUMNS = [
    "SOURCE_ID",
    "PUBLISHER",
    "TITLE",
    "PUBLISHED_DATE",
    "URL",
    "ACCESSED_DATE",
    "QUOTE",
    "ACCESS_RESULT",
    "LICENCE_OR_TERMS",
]


def _read(name: str) -> list[dict[str, str]]:
    with (CURATED / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _header(name: str) -> list[str]:
    with (CURATED / name).open(newline="", encoding="utf-8") as handle:
        return next(csv.reader(handle))


@pytest.fixture(scope="module")
def campuses() -> dict[str, dict[str, str]]:
    return {r["CAMPUS_ID"]: r for r in _read("megaprojects_data_center_campuses.csv")}


@pytest.fixture(scope="module")
def contracts() -> dict[str, dict[str, str]]:
    return {r["CONTRACT_ID"]: r for r in _read("ai_compute_contracts.csv")}


def test_campus_counts(campuses):
    rows = list(campuses.values())
    assert len(rows) == 108
    assert sum(r["RECORD_TYPE"] == "campus" for r in rows) == 104
    assert sum(bool(r["IT_MW"]) for r in rows) == 22
    assert sum(r["VERIFIED"] != "true" for r in rows) == 0


def test_source_line_counts():
    lines = _read("megaprojects_data_center_campuses_sources.csv")
    assert len(lines) == 343
    assert sum(s["ACCESS_RESULT"] == "unavailable" for s in lines) == 17
    assert sum(s["ACCESS_RESULT"] == "opened" for s in lines) == 326


def test_usd_cost_rows_without_a_basis(campuses):
    usd = [
        r
        for r in campuses.values()
        if r["COST_PER_MW_MM"] and r["CAPEX_CURRENCY"] == "USD"
    ]
    assert len(usd) == 23
    assert sum(r["CAPACITY_BASIS"] == "unspecified" for r in usd) == 12


def test_capacity_basis_changes(campuses):
    crusoe = campuses["crusoe_microsoft_abilene"]
    # Two buildings of 336 MW critical IT: 2 x 336 = 672.
    assert crusoe["PLANNED_CAPACITY_MW"] == str(2 * 336)
    assert (crusoe["CAPACITY_BASIS"], crusoe["IT_MW"]) == ("IT", "672")
    saline = campuses["stargate_saline_mi"]
    # USD 16,000 million over 1,400 MW of utility supply: 16000 / 1400 = 11.43 (2 places).
    assert (saline["CAPACITY_BASIS"], saline["PLANNED_CAPACITY_MW"]) == (
        "facility",
        "1400",
    )
    assert saline["COST_PER_MW_MM"] == "11.43"
    tesla = campuses["tesla_cortex_giga_texas"]
    assert (tesla["CAPACITY_BASIS"], tesla["IT_MW"]) == ("unspecified", "")


@pytest.mark.parametrize(
    "campus_id", ["reliance_jamnagar_ai", "microsoft_g42_kenya_olkaria"]
)
def test_withdrawn_capacity_is_blank_and_says_so(campuses, campus_id):
    row = campuses[campus_id]
    assert row["PLANNED_CAPACITY_MW"] == "" and row["CAPACITY_BASIS"] == ""
    assert "WITHDRAWN" in row["NOTES"]


def test_unavailable_lines_are_recorded_not_worked_around():
    for line in _read("megaprojects_data_center_campuses_sources.csv"):
        if line["ACCESS_RESULT"] == "unavailable":
            assert line["URL"].startswith("https://")


def test_contract_table_shape(contracts):
    assert _header("ai_compute_contracts.csv") == CONTRACT_COLUMNS
    assert len(contracts) == 5
    assert {r["CONTRACT_TYPE"] for r in contracts.values()} == {
        "compute_rental",
        "building_lease",
    }
    for row in contracts.values():
        assert row["SOURCE_TYPE"] in {"company", "secondary"}
        assert row["CAPACITY_BOUND"] in {"", "exact", "floor"}
        assert row["PRICE_BOUND"] in {"", "range", "floor"}
        assert row["CAPACITY_BASIS"] in {"", "IT"}
        date.fromisoformat(
            (row["CONTRACT_DATE"] + "-01")[:10]
            if len(row["CONTRACT_DATE"]) == 7
            else row["CONTRACT_DATE"]
        )
        assert "\u2014" not in "".join(row.values()) and "\u2013" not in "".join(
            row.values()
        )


def test_contract_sources_shape(contracts):
    assert _header("ai_compute_contracts_sources.csv") == SOURCE_COLUMNS
    sources = {r["SOURCE_ID"]: r for r in _read("ai_compute_contracts_sources.csv")}
    assert len(sources) == 4
    assert {c["SOURCE_ID"] for c in contracts.values()} == set(sources)
    for source in sources.values():
        assert source["URL"].startswith("https://")
        assert source["ACCESS_RESULT"] == "opened"
        assert source["ACCESSED_DATE"] == "2026-12-19"
        assert source["QUOTE"] and source["LICENCE_OR_TERMS"] and source["PUBLISHER"]


def test_building_lease_price_per_mw_year(contracts):
    hut8 = contracts["hut8_river_bend_fluidstack"]
    # USD 7,000 million / (245 MW x 15 years) = 7000 / 3675 = 1.9048 million per MW-year.
    price = float(hut8["TOTAL_VALUE_MM"]) / (
        float(hut8["CAPACITY_MW"]) * float(hut8["TERM_YEARS_MIN"])
    )
    assert price == pytest.approx(1.9048, abs=1e-4)
    cipher = contracts["cipher_barber_lake_fluidstack"]
    # USD 3,000 million / (160 MW x 10 years) = 3000 / 1600 = 1.875, a ceiling because 160 MW is a floor.
    price = float(cipher["TOTAL_VALUE_MM"]) / (
        float(cipher["CAPACITY_MW"]) * float(cipher["TERM_YEARS_MIN"])
    )
    assert price == pytest.approx(1.875)
    assert cipher["CAPACITY_BOUND"] == "floor"


def test_compute_rental_prices_are_stated_by_the_source(contracts):
    rentals = [c for c in contracts.values() if c["CONTRACT_TYPE"] == "compute_rental"]
    assert {c["OPERATOR"] for c in rentals} == {"CoreWeave", "Nebius"}
    long = contracts["coreweave_long_contracts_2026q3"]
    # 4 to 5 year contracts: USD 20 to 25 million per MW a year; five years of the top price is 5 x 25 = 125.
    assert (long["PRICE_MM_PER_MW_YEAR_LOW"], long["PRICE_MM_PER_MW_YEAR_HIGH"]) == (
        "20",
        "25",
    )
    assert 5 * float(long["PRICE_MM_PER_MW_YEAR_HIGH"]) == 125
    assert contracts["coreweave_short_contracts_2026q3"]["PRICE_BOUND"] == "floor"
    assert contracts["nebius_contracts_2026q3"]["SOURCE_TYPE"] == "secondary"
    # Every rental price is far above any lease price per MW-year (about 1.9): chips are in the price.
    lease = 7000 / (245 * 15)
    assert all(float(c["PRICE_MM_PER_MW_YEAR_LOW"]) > 10 * lease for c in rentals)
