"""EIA well drilling cost series in the #844 component time-series.

Expected values are the 2002-2007 columns of the EIA summary table
``ng_enr_wellcost_s1_a.htm`` (fetched 26 Dec 2026), a different page from the
four history tables the module holds, so the check is not circular.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from worldenergydata.cost.timeseries.dataset import read_timeseries_csv
from worldenergydata.cost.timeseries.eia_well_costs import (
    EIA_WELL_COST_SERIES,
    build_eia_well_cost_observations,
)
from worldenergydata.cost.timeseries.normalization import (
    DeflatorBasis,
    build_deflator,
    compare_against_inflation,
)
from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    PriceBasis,
    Provenance,
)
from worldenergydata.cost.timeseries.series import annual_means

ROOT = Path(__file__).resolve().parents[3]
CSV = ROOT / "data/modules/cost/curated/cost_component_timeseries.csv"

# EIA summary table "Costs of Crude Oil and Natural Gas Wells Drilled",
# rows "All (Nominal)" and "All (Real*)", columns 2002-2007.
SUMMARY = {
    ("usd_thousand_per_well", "nominal"): [
        1054.2,
        1199.5,
        1673.1,
        1720.7,
        2101.7,
        4171.7,
    ],
    ("usd_thousand_per_well", "real"): [1011.9, 1127.4, 1528.5, 1522.3, 1801.3, 3481.8],
    ("usd_per_ft", "nominal"): [195.31, 216.27, 292.57, 306.50, 378.03, 688.30],
    ("usd_per_ft", "real"): [187.46, 203.25, 267.28, 271.16, 324.00, 574.46],
}


def _by_key():
    out = {}
    for obs in build_eia_well_cost_observations():
        out[(obs.unit, obs.price_basis.value, obs.year)] = obs
    return out


def test_four_series_of_38_years_each():
    rows = build_eia_well_cost_observations()
    assert len(rows) == 4 * 38
    assert {r.year for r in rows} == set(range(1970, 2008))
    assert len(EIA_WELL_COST_SERIES) == 4


@pytest.mark.parametrize("key", sorted(SUMMARY))
def test_history_matches_the_summary_table(key):
    rows = _by_key()
    unit, basis = key
    got = [rows[(unit, basis, year)].value for year in range(2002, 2008)]
    assert got == SUMMARY[key]


def test_real_equals_nominal_in_the_chained_2000_basis_year():
    rows = _by_key()
    for unit in ("usd_thousand_per_well", "usd_per_ft"):
        assert rows[(unit, "real", 2000)].value == rows[(unit, "nominal", 2000)].value


def test_rows_are_sourced_drilling_cost_with_basis_year_on_real_rows():
    for obs in build_eia_well_cost_observations():
        assert obs.provenance is Provenance.SOURCED
        assert obs.component is CostComponent.WELL_COST_DRILL
        assert obs.region == "US"
        assert obs.source_url.startswith("https://www.eia.gov/dnav/ng/hist/")
        assert str(obs.year) in obs.quoted_text
        if obs.price_basis is PriceBasis.REAL:
            assert obs.basis_year == 2000
        else:
            assert obs.basis_year is None


def test_curated_csv_holds_exactly_the_module_rows():
    held = [
        obs
        for obs in read_timeseries_csv(CSV)
        if obs.source_url
        and obs.source_url.startswith("https://www.eia.gov/dnav/ng/hist/e_ertw0")
    ]
    assert sorted(held, key=repr) == sorted(
        build_eia_well_cost_observations(), key=repr
    )


@pytest.fixture
def well_window():
    rows = read_timeseries_csv(CSV)
    return (
        [r for r in rows if 1998 <= r.year <= 2007],
        build_deflator(rows, DeflatorBasis.CPI),
    )


@pytest.mark.parametrize("selection", ["all", "nominal", "usd_per_ft"])
def test_refuse_mixed_well_costs(well_window, selection):
    rows, cpi = well_window
    if selection == "nominal":
        rows = [r for r in rows if r.price_basis is PriceBasis.NOMINAL]
    elif selection == "usd_per_ft":
        rows = [r for r in rows if r.unit == selection]
    with pytest.raises(ValueError, match="unit|price_basis"):
        annual_means(rows, CostComponent.WELL_COST_DRILL, region="US")
    with pytest.raises(ValueError, match="unit|price_basis"):
        compare_against_inflation(
            rows, cpi, CostComponent.WELL_COST_DRILL, 2000, region="US"
        )


@pytest.mark.parametrize(
    "unit,growth,excess",
    [("usd_thousand_per_well", 20.67, 18.0), ("usd_per_ft", 20.45, 17.7)],
)
def test_well_inflation_requires_nominal_prices(well_window, unit, growth, excess):
    rows, cpi = well_window
    component = CostComponent.WELL_COST_DRILL
    nominal = [
        r for r in rows if r.unit == unit and r.price_basis is PriceBasis.NOMINAL
    ]
    real = [r for r in rows if r.unit == unit and r.price_basis is PriceBasis.REAL]
    assert annual_means(real, component, region="US")[2007] == SUMMARY[unit, "real"][-1]
    verdict = compare_against_inflation(nominal, cpi, component, 2000, region="US")
    assert verdict.end_nominal == SUMMARY[unit, "nominal"][-1]
    assert verdict.nominal_cagr_pct == pytest.approx(growth, abs=0.005)
    assert verdict.excess_cagr_pct == pytest.approx(excess, abs=0.05)
    with pytest.raises(ValueError, match="nominal"):
        compare_against_inflation(real, cpi, component, 2000, region="US")
