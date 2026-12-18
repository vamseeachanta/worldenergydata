"""Company financials stay sourced, complete and comparable only like for like."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlparse

import pandas as pd
import pytest

from worldenergydata.offshore_value_chain import company_financials as cf

COMPANIES = {
    "SLB",
    "Baker Hughes",
    "Halliburton",
    "Weatherford",
    "TechnipFMC",
    "SLB OneSubsea",
    "Aker Solutions",
    "Subsea7",
    "Saipem",
    "McDermott",
    "Dril-Quip",
    "Innovex",
}
METRICS = list(cf.METRICS)


@pytest.fixture(scope="module")
def table():
    return cf.load_financials()


def _one(table, company, year, segment="Total company"):
    rows = table[
        (table["COMPANY"] == company)
        & (table["YEAR"] == year)
        & (table["REPORTED_SEGMENT"] == segment)
    ]
    assert len(rows) == 1
    return rows.iloc[0]


def test_every_company_has_a_total_row_for_every_year(table):
    totals = table[table["BASIS"] == "total_company"]
    found = set(zip(totals["COMPANY"], totals["YEAR"]))
    assert found == {(name, year) for name in COMPANIES for year in range(2019, 2026)}


def test_one_row_per_company_year_and_segment(table):
    assert not table.duplicated(["COMPANY", "YEAR", "REPORTED_SEGMENT"]).any()


def test_values_and_labels_are_in_range(table):
    assert set(table["BASIS"]) == set(cf.BASES)
    assert set(table["CURRENCY"]) == {"USD", "EUR", "NOK"}
    for metric in METRICS:
        assert (table[metric].dropna() > 0).all()
    dollars = table[table["CURRENCY"] == "USD"]
    assert dollars["REVENUE_M"].max() < 40_000
    assert (table["BACKLOG_M"].notna() == table["BACKLOG_MEASURE"].notna()).all()


def test_a_blank_figure_has_a_reason(table):
    filled = table[METRICS].notna().sum(axis=1)
    assert table.loc[filled < 3, "MISSING_REASON"].notna().all()
    assert set(table.loc[filled == 3, "STATUS"]) == {"reported"}
    assert set(table.loc[filled.isin([1, 2]), "STATUS"]) == {"partial"}
    assert set(table.loc[filled == 0, "STATUS"]) == {"not_published", "not_found"}


def test_every_row_is_sourced(table):
    links = [*table["SOURCE_URL"], *table["ORDERS_BACKLOG_SOURCE_URL"].dropna()]
    for url in links:
        parts = urlparse(url)
        assert parts.scheme == "https" and parts.netloc
    for day in table["ACCESS_DATE"]:
        date.fromisoformat(day)


def test_segments_are_smaller_than_the_company(table):
    totals = table[table["BASIS"] == "total_company"].set_index(["COMPANY", "YEAR"])
    parts = table[table["BASIS"] != "total_company"]
    for row in parts.itertuples():
        assert row.REVENUE_M < totals.loc[(row.COMPANY, row.YEAR), "REVENUE_M"]


def test_technipfmc_segments_add_up(table):
    for year in range(2019, 2026):
        total = _one(table, "TechnipFMC", year)["REVENUE_M"]
        subsea = _one(table, "TechnipFMC", year, "Subsea")["REVENUE_M"]
        surface = _one(table, "TechnipFMC", year, "Surface Technologies")["REVENUE_M"]
        assert subsea + surface == pytest.approx(total, abs=0.2)


def test_ranking_like_for_like(table):
    ranked = cf.rank_companies(table, "REVENUE_M", 2025, "total_company", "USD")
    assert ranked["COMPANY"].tolist()[:3] == ["SLB", "Baker Hughes", "Halliburton"]


@pytest.mark.parametrize(
    ("metric", "basis", "currency"),
    [
        ("REVENUE_M", None, "USD"),
        ("REVENUE_M", "total_company", None),
        ("BACKLOG_M", "total_company", "USD"),
        ("REVENUE_M", "segment", "USD"),
        ("PROFIT_M", "total_company", "USD"),
    ],
)
def test_ranking_across_bases_is_rejected(table, metric, basis, currency):
    with pytest.raises(ValueError):
        cf.rank_companies(table, metric, 2025, basis, currency)


def test_a_segment_is_never_ranked_against_a_product_line():
    frame = pd.DataFrame(
        {
            "COMPANY": ["A", "B"],
            "YEAR": [2025, 2025],
            "REPORTED_SEGMENT": ["Subsea", "Subsea and surface"],
            "BASIS": ["segment", "product_line"],
            "CURRENCY": ["USD", "USD"],
            "REVENUE_M": [10.0, 20.0],
        }
    )
    with pytest.raises(ValueError, match="BASIS"):
        cf.rank_companies(frame, "REVENUE_M", 2025)
