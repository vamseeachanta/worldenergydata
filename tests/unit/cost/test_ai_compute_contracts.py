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
    assert sum(bool(r["IT_MW"]) for r in rows) == 24
    assert sum(r["VERIFIED"] != "true" for r in rows) == 0


def test_source_line_counts():
    lines = _read("megaprojects_data_center_campuses_sources.csv")
    assert len(lines) == 357
    assert sum(s["ACCESS_RESULT"] == "unavailable" for s in lines) == 17
    assert sum(s["ACCESS_RESULT"] == "opened" for s in lines) == 340


def test_usd_cost_rows_without_a_basis(campuses):
    usd = [
        r
        for r in campuses.values()
        if r["COST_PER_MW_MM"] and r["CAPEX_CURRENCY"] == "USD"
    ]
    assert len(usd) == 23
    assert sum(r["CAPACITY_BASIS"] == "unspecified" for r in usd) == 8


def test_capacity_basis_changes(campuses):
    crusoe = campuses["crusoe_microsoft_abilene"]
    # Two buildings of 336 MW critical IT: 2 x 336 = 672.
    assert crusoe["PLANNED_CAPACITY_MW"] == str(2 * 336)
    assert (crusoe["CAPACITY_BASIS"], crusoe["IT_MW"]) == ("IT", "672")
    saline = campuses["stargate_saline_mi"]
    # USD 16,000 million over 1,383 MW of utility supply: 16000 / 1383 = 11.569, so 11.57.
    assert (saline["CAPACITY_BASIS"], saline["PLANNED_CAPACITY_MW"]) == (
        "facility",
        "1383",
    )
    assert saline["COST_PER_MW_MM"] == "11.57"
    assert campuses["meta_el_paso_tx"]["CAPACITY_BASIS"] == "facility"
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
    assert len(contracts) == 6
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
    assert contracts["nebius_contracts_2026q3"]["SOURCE_TYPE"] == "company"
    # Every rental price is far above any lease price per MW-year (about 1.9): chips are in the price.
    lease = 7000 / (245 * 15)
    assert all(float(c["PRICE_MM_PER_MW_YEAR_LOW"]) > 10 * lease for c in rentals)


def test_reference_class_subset_of_the_published_cost_comparison(campuses):
    """Filter copied from the published reference-class code: USD, a campus, capex and capacity
    present, basis stated or not, capex not including IT, four rows excluded as not comparable.
    """
    left_out = {
        "homer_city_energy_campus",
        "project_star_encinal_tx",
        "microsoft_fairwater_mount_pleasant_wi",
        "aws_new_carlisle_in",
    }
    kept = [
        r
        for r in campuses.values()
        if r["CAMPUS_ID"] not in left_out
        and r["RECORD_TYPE"] == "campus"
        and r["ANNOUNCED_CAPEX_MM"]
        and r["PLANNED_CAPACITY_MW"]
        and r["CAPEX_CURRENCY"] == "USD"
        and r["CAPEX_INCLUDES_IT"].lower() != "true"
    ]
    assert len(kept) == 19
    # 11 had no basis on 17 December; Saline, El Paso, Vantage NV1 and Buckeye now state one.
    assert sum(r["CAPACITY_BASIS"] == "unspecified" for r in kept) == 7
    it_load = sorted(
        float(r["COST_PER_MW_MM"]) for r in kept if r["CAPACITY_BASIS"] == "IT"
    )
    # Six campuses: the median is (13.39 + 16.63) / 2 = 15.01.
    assert it_load == [6.67, 10.0, 13.39, 16.63, 17.86, 40.82]
    every = sorted(float(r["COST_PER_MW_MM"]) for r in kept)
    assert every[9] == 11.57


def test_equipment_price_table_shape():
    cols = [
        "PRICE_ID",
        "CHIP_GENERATION",
        "SYSTEM",
        "PRICE_MM_PER_RACK_LOW",
        "PRICE_MM_PER_RACK_HIGH",
        "GPUS_PER_RACK",
        "SCOPE",
        "PRICE_TYPE",
        "PRICE_DATE",
        "ORIGINATOR",
        "SOURCE_ID",
        "NOTE",
    ]
    assert _header("ai_it_equipment_prices.csv") == cols
    rows = _read("ai_it_equipment_prices.csv")
    assert len(rows) == 6
    assert {r["CHIP_GENERATION"] for r in rows} == {
        "Blackwell",
        "Blackwell Ultra",
        "Rubin",
        "Rubin Ultra",
    }
    assert {r["PRICE_TYPE"] for r in rows} <= {
        "analyst_reported",
        "analyst_assumption",
        "small_order_review",
    }
    sources = {r["SOURCE_ID"] for r in _read("ai_it_equipment_prices_sources.csv")}
    assert {r["SOURCE_ID"] for r in rows} == sources
    assert _header("ai_it_equipment_prices_sources.csv") == SOURCE_COLUMNS
    for r in rows:
        date.fromisoformat(r["PRICE_DATE"])
        assert r["SCOPE"] and float(r["PRICE_MM_PER_RACK_LOW"]) > 0


def test_equipment_price_per_accelerator_arithmetic():
    by_id = {r["PRICE_ID"]: r for r in _read("ai_it_equipment_prices.csv")}
    # USD 4.3 million / 72 GPUs = 59,722 per GPU (the source rounds to 60 thousand).
    gb300 = by_id["blackwell_ultra_gb300_nvl72_wolfe"]
    assert 4.3e6 / float(gb300["GPUS_PER_RACK"]) == pytest.approx(59_722, abs=1)
    # Deployed 5.68 less ex-works 5.0 = 0.68 million (13.6 percent) is the install and network scope.
    ex = float(by_id["blackwell_ultra_gb300_nvl72_exworks"]["PRICE_MM_PER_RACK_LOW"])
    dep = float(by_id["blackwell_ultra_gb300_nvl72_deployed"]["PRICE_MM_PER_RACK_LOW"])
    assert dep - ex == pytest.approx(0.68)
    # Rubin 5 to 6 over GB300 4.3: ratio 1.16 to 1.40.
    rub = by_id["rubin_rack_wolfe"]
    assert float(rub["PRICE_MM_PER_RACK_LOW"]) / 4.3 == pytest.approx(1.163, abs=1e-3)
    assert float(rub["PRICE_MM_PER_RACK_HIGH"]) / 4.3 == pytest.approx(1.395, abs=1e-3)


def test_lead_time_table_shape():
    cols = [
        "LEAD_ID",
        "EQUIPMENT",
        "LEAD_WEEKS_MIN",
        "LEAD_WEEKS_MAX",
        "LEAD_WEEKS_AVERAGE",
        "MAX_IS_OPEN_ENDED",
        "LEAD_DESCRIPTION",
        "BUYER_SCOPE",
        "AS_OF_DATE",
        "DATE_MEANING",
        "SOURCE_ID",
        "NOTE",
    ]
    assert _header("ai_data_center_lead_times.csv") == cols
    rows = _read("ai_data_center_lead_times.csv")
    assert len(rows) == 8
    assert {r["BUYER_SCOPE"] for r in rows} == {
        "mixed_data_center_bess_industrial",
        "data_center_framed",
        "all_buyers",
    }
    sources = {r["SOURCE_ID"] for r in _read("ai_data_center_lead_times_sources.csv")}
    assert {r["SOURCE_ID"] for r in rows} == sources and len(sources) == 4
    assert _header("ai_data_center_lead_times_sources.csv") == SOURCE_COLUMNS
    for r in rows:
        assert r["AS_OF_DATE"].startswith("2026-")
        assert r["DATE_MEANING"] == "published"
        if r["LEAD_WEEKS_MIN"]:
            assert 0 < float(r["LEAD_WEEKS_MIN"]) <= float(r["LEAD_WEEKS_MAX"])
        else:
            assert r["LEAD_DESCRIPTION"]


def test_lead_time_arithmetic():
    by_id = {r["LEAD_ID"]: r for r in _read("ai_data_center_lead_times.csv")}
    sw = by_id["mv_switchgear_15kv_terrapin"]
    # 52 to 80 weeks is 1.0 to 1.5 years (52/52 and 80/52 = 1.54).
    assert float(sw["LEAD_WEEKS_MIN"]) / 52 == 1.0
    assert float(sw["LEAD_WEEKS_MAX"]) / 52 == pytest.approx(1.538, abs=1e-3)
    # An average is not a minimum, and "84 or more" is not a limit.
    chillers = by_id["chillers_esi"]
    assert chillers["LEAD_WEEKS_MIN"] == ""
    assert (chillers["LEAD_WEEKS_AVERAGE"], chillers["LEAD_WEEKS_MAX"]) == ("35", "60")
    open_ended = [k for k, r in by_id.items() if r["MAX_IS_OPEN_ENDED"] == "true"]
    assert open_ended == ["breaker_switchboards_esi"]
