"""EIA Gulf of Mexico platform operating costs in the #844 component time-series.

The module holds EIA workbook Table 5 (summary, per platform). The checks
below use other sheets of the same workbook (coststudy.xls, fetched 26 Dec
2026), so they are not circular:

* Table G1 component lines (12-slot, 100 ft) sum to the Table 5 value; the
  printed G1 total row differs for 2006-2008 and is not used.
* Table 5 "Aggregate Average" is the mean of the five platform rows, to the
  nearest 100 dollars.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from worldenergydata.cost.timeseries.dataset import read_timeseries_csv
from worldenergydata.cost.timeseries.eia_lease_operating_costs import (
    PLATFORMS,
    build_eia_platform_opex_observations,
)
from worldenergydata.cost.timeseries.schema import CostComponent, PriceBasis, Provenance

ROOT = Path(__file__).resolve().parents[3]
CSV = ROOT / "data/modules/cost/curated/cost_component_timeseries.csv"

# Table G1, 12-slot platform, 100 ft: Labor, Supervision, Payroll Overhead,
# Food, Labor Transportation, Surface Equipment, Operating Supplies,
# Workover, Communications, Administrative, Insurance (current dollars).
G1_LINES = {
    1976: [
        231000,
        34600,
        79700,
        39800,
        176800,
        49500,
        9900,
        273400,
        4300,
        116000,
        214400,
    ],
    2006: [
        1062700,
        159400,
        488800,
        95000,
        2323200,
        179200,
        35800,
        2832800,
        57800,
        511100,
        445800,
    ],
    2009: [
        1230200,
        184500,
        565900,
        122600,
        3461100,
        201400,
        40300,
        1804600,
        57800,
        588800,
        412400,
    ],
}
# Table 5 "Aggregate Average" row.
AGGREGATE = {1976: 1511800, 2006: 9630700, 2007: 9530400, 2008: 10155100, 2009: 9794200}


def _value(slots: int, depth_ft: int, year: int) -> float:
    for obs in build_eia_platform_opex_observations():
        if (
            obs.segment == f"gom_platform_{slots}_slot_{depth_ft}ft"
            and obs.year == year
        ):
            return obs.value
    raise KeyError((slots, depth_ft, year))


def test_five_platforms_by_five_years():
    rows = build_eia_platform_opex_observations()
    assert len(PLATFORMS) == 5
    assert len(rows) == 25
    assert {r.year for r in rows} == {1976, 2006, 2007, 2008, 2009}
    assert all(r.component is CostComponent.OPEX_FIXED for r in rows)
    assert all(
        r.price_basis is PriceBasis.NOMINAL and r.provenance is Provenance.SOURCED
        for r in rows
    )
    assert all(
        r.unit == "usd_per_platform_year" and r.region == "US Gulf of Mexico"
        for r in rows
    )


@pytest.mark.parametrize("year", sorted(G1_LINES))
def test_g1_component_lines_sum_to_the_summary_value(year):
    assert _value(12, 100, year) == sum(G1_LINES[year])


@pytest.mark.parametrize("year", sorted(AGGREGATE))
def test_aggregate_average_is_the_mean_of_the_five_platforms(year):
    mean = sum(_value(s, d, year) for s, d in PLATFORMS) / 5
    assert abs(mean - AGGREGATE[year]) <= 100


def test_curated_csv_holds_the_rows():
    held = [
        o for o in read_timeseries_csv(CSV) if o.component is CostComponent.OPEX_FIXED
    ]
    assert sorted((o.segment, o.year, o.value) for o in held) == sorted(
        (o.segment, o.year, o.value) for o in build_eia_platform_opex_observations()
    )
