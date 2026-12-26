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

import datetime as dt

import numpy as np
import pytest

from worldenergydata.cost.scope_check import _number
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv
from worldenergydata.cost.timeseries.eia_lease_operating_costs import (
    INDEX_YEARS,
    PLATFORMS,
    TABLE5_DOLLARS,
    TABLE5_INDEX,
    build_eia_platform_opex_observations,
    dollars_from_index,
)
from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    DisclosureConfidence,
    PriceBasis,
    Provenance,
)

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


def test_five_platforms_by_seventeen_years():
    rows = build_eia_platform_opex_observations()
    assert len(PLATFORMS) == 5
    assert len(rows) == 85
    assert {r.year for r in rows} == {1976, *range(1994, 2010)}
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


def _mean_to_nearest_100(values: list[float]) -> int:
    """Mean of whole-dollar values, half-up to the nearest 100 dollars.

    Accepted input: a nonempty list or tuple of finite, nonnegative, whole
    dollar amounts (``int`` or ``float``), checked by the cost package's
    ``scope_check._number``; bool, NumPy bool and integer types (and so
    ``np.timedelta64``), NaN, None, masked entries, complex, ``datetime``,
    ``timedelta`` and text raise ``ValueError``.

    Integer arithmetic: mean / 100 = total / (100 n), and half-up rounding
    of total / (100 n) is (2 total + 100 n) // (200 n).
    """
    if not isinstance(values, (list, tuple)) or not values:
        raise ValueError("values must be a nonempty list of dollar amounts")
    total = sum(int(_number(v, "value", integer=True)) for v in values)
    n = len(values)
    return (2 * total + 100 * n) // (200 * n) * 100


@pytest.mark.parametrize("year", sorted(AGGREGATE))
def test_aggregate_average_is_the_mean_of_the_five_platforms(year):
    values = [_value(s, d, year) for s, d in PLATFORMS]
    assert _mean_to_nearest_100(values) == AGGREGATE[year]


@pytest.mark.parametrize("year", sorted(AGGREGATE))
@pytest.mark.parametrize("step", [-100, 100])
def test_aggregate_check_rejects_a_one_step_discrepancy(year, step):
    # Regression for the after-merge read of #2846: the old check passed a
    # published aggregate that was off by one 100-dollar rounding step.
    values = [_value(s, d, year) for s, d in PLATFORMS]
    assert _mean_to_nearest_100(values) != AGGREGATE[year] + step


def test_mean_to_nearest_100_rounds_half_up():
    assert _mean_to_nearest_100([1511840.0] * 5) == 1511800
    assert _mean_to_nearest_100([10155080.0] * 5) == 10155100
    assert _mean_to_nearest_100([150.0]) == 200
    assert _mean_to_nearest_100([149.0]) == 100
    assert _mean_to_nearest_100([100.0, 200.0]) == 200  # mean 150 -> 200
    assert _mean_to_nearest_100((np.float64(149.0),)) == 100


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.int64(1500),
        np.timedelta64(1500),
        float("nan"),
        float("inf"),
        None,
        np.ma.masked,
        1500 + 0j,
        dt.datetime(2009, 1, 1),
        dt.date(2009, 1, 1),
        dt.timedelta(days=1),
        "1500",
        "1,500",
        -100.0,
        1500.5,
    ],
    ids=repr,
)
def test_mean_to_nearest_100_refuses_values_outside_its_domain(bad):
    with pytest.raises(ValueError):
        _mean_to_nearest_100([1500.0, bad])


@pytest.mark.parametrize("bad", [[], (), None, 1500.0, "1500", np.array([1500.0])])
def test_mean_to_nearest_100_refuses_a_missing_or_malformed_column(bad):
    with pytest.raises(ValueError):
        _mean_to_nearest_100(bad)


def test_curated_csv_holds_the_rows():
    held = [
        o for o in read_timeseries_csv(CSV) if o.component is CostComponent.OPEX_FIXED
    ]
    assert sorted((o.segment, o.year, o.value) for o in held) == sorted(
        (o.segment, o.year, o.value) for o in build_eia_platform_opex_observations()
    )


# Table 5 prints dollars for 1976 and 2006-2009 and an index (1976 = 100) for
# 1994-2009. Where both are printed, 1976 dollars x index / 100, to the nearest
# 100 dollars, gives the printed dollars: that is the check on the method used
# for 1994-2005, where only the index is printed.
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("year", [2006, 2007, 2008, 2009])
def test_index_times_1976_dollars_gives_the_printed_dollars(platform, year):
    assert dollars_from_index(platform, year) == TABLE5_DOLLARS[platform][year]


def test_index_years():
    assert INDEX_YEARS == tuple(range(1994, 2006))
    for platform in PLATFORMS:
        assert set(TABLE5_INDEX[platform]) == set(range(1994, 2010))


def test_derived_years_spot_values():
    # Table 5, 12-Slot, 100 Foot: 1976 = 1,229,400 dollars; 1994 index cell
    # 252.5134 -> 3,104,400 dollars. 18-Slot, 600 Foot: 1976 = 1,845,300
    # dollars; 2005 index cell 489.4164 -> 9,031,200 dollars.
    assert _value(12, 100, 1994) == 3104400.0
    assert _value(18, 600, 2005) == 9031200.0


def test_derived_years_say_so():
    for row in build_eia_platform_opex_observations():
        if row.year in INDEX_YEARS:
            assert row.confidence is DisclosureConfidence.MEDIUM
            assert "x index / 100" in row.notes
            assert "(1976=100)" in row.page_reference
        else:
            assert row.confidence is DisclosureConfidence.HIGH
