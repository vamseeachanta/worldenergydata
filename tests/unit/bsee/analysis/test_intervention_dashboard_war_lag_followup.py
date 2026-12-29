"""Follow-up to #2695 (after-merge read): lag text names only the lag years
inside each page range, and the year-over-year comparison never falls back to
an incomplete year.

Live BSEE WAR data now runs into 2026, while every range on the page stops at
2025 (2015-2025 totals, 2020-2025 operator, equipment and seasonal sections).
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from tests.unit.bsee.analysis.test_intervention_dashboard_war_lag import (
    _COUNTS,
    _dashboard,
)
from worldenergydata.bsee.analysis.intervention.war_reporting_lag import (
    lag_label,
    lag_years,
)

# Flat 100 a year 2015-2025, partial 2026 (30 records): reliable through 2025.
_FLAT_2026 = {**{y: 100 for y in range(2015, 2026)}, 2026: 30}
# Collapse 2023-2025 and partial 2026: reliable through 2022, lag 2023-2026.
_COLLAPSE_2026 = {**_COUNTS, 2026: 1}


def _frame(counts: dict[int, int]) -> pd.DataFrame:
    years = [y for y, n in counts.items() for _ in range(n)]
    return pd.DataFrame(
        {
            "RIG_NAME": ["W"] * len(years),
            "YEAR": years,
            "RIG_TYPE": ["wireline_unit"] * len(years),
            "API_WELL_NUMBER": [f"{y}-{i}" for i, y in enumerate(years)],
            "BOTM_LEASE_NUM": [f"G{y}-{i}" for i, y in enumerate(years)],
            "AREA_CODE": ["GC"] * len(years),
            # Spread over the 12 months so the seasonal index is drawn.
            "WAR_START_DT": [f"{y}-{i % 12 + 1:02d}-15" for i, y in enumerate(years)],
        }
    )


def _page(d) -> str:
    return d._html([d._s1(len(d._df), 2015, 2026)], len(d._df), 2015, 2026, "t")


# --- point 1: data into 2026 -------------------------------------------------


def test_flat_2026_partial_names_no_lag_year_inside_2015_2025():
    d = _dashboard(_frame(_FLAT_2026))
    assert d._rt() == 2025
    s3 = d._s3()["content"]
    assert "totals include" not in s3
    s8 = d._s8()["content"]
    assert "seasonal index includes" not in s8
    assert "left out" not in s8
    # Mean over 2015-2025: 11 years of 100 wells each.
    assert "<strong>100</strong> unique wells" in s8
    assert "11 of 11 years in 2015-2025" in s8
    assert "left out" not in d._s9()["content"]
    banner = d._caveat()
    assert "totals over year ranges include" not in banner
    assert "The 2015-2025 and 2020-2025 ranges stop before 2026." in banner
    assert "whole-record totals (2015-2026 record count" in banner


def test_collapse_2026_clips_lag_to_each_range():
    d = _dashboard(_frame(_COLLAPSE_2026))
    assert d._rt() == 2022
    s3 = d._s3()["content"]
    assert "include the incomplete years 2023-2025 " in s3
    assert "2023-2026" not in s3
    s8 = d._s8()["content"]
    assert "The seasonal index (2020-2025) includes 2023-2025 records" in s8
    assert "2023-2025 left out as incomplete" in s8
    assert "2023-2026" not in s8
    # 2015-2022 at 100 wells a year; the tail 20, 4, 1 is left out.
    assert "<strong>100</strong> unique wells" in s8
    assert "2023-2025 left out)" in d._s9()["content"]
    banner = d._caveat()
    assert "the 2015-2025 and 2020-2025 totals include 2023-2025." in banner
    assert "intervention share) include 2023-2026;" in banner
    assert "totals over year ranges include 2023-2026" not in banner


def test_addressable_market_shading_stops_at_2025():
    d = _dashboard(_frame(_COLLAPSE_2026))
    s8 = d._s8()["charts"][0]
    # vrect x1 = 2025 + 0.5; the chart's data stops at 2025.
    assert '"x1":2025.5' in s8
    assert '"x1":2026.5' not in s8
    # The full-range chart in section 2 reaches 2026 and is shaded to 2026.5.
    assert '"x1":2026.5' in d._s2()["charts"][0]


def test_banner_says_once_when_every_range_has_the_same_lag():
    # The PR's own frame: data stop at 2025, so every range holds 2023-2025.
    banner = _dashboard(_frame(_COUNTS))._caveat()
    assert "Every total on the page includes 2023-2025." in banner


# --- point 2: no complete year in 2015-2025 ---------------------------------


def test_override_2014_skips_growth_chart():
    d = _dashboard(_frame(_COUNTS))
    d._reliable_through_override = 2014
    s3 = d._s3()
    charts = "".join(s3["charts"])
    assert "Service Type Growth" not in charts
    assert "stops at" not in s3["content"]
    assert (
        "The year-over-year comparison is not established; no complete year "
        "in 2015-2025."
    ) in s3["content"]


def test_single_year_frame_skips_growth_chart():
    d = _dashboard(_frame({2020: 10}))
    assert d._rt() == 2019
    s3 = d._s3()
    assert "2020 vs 2020" not in "".join(s3["charts"])
    assert "not established; no complete year in 2015-2019" in s3["content"]


# --- input domain of lag_years / lag_label / the reliable-through override ---


def test_lag_years_window():
    assert lag_years(2022, 2026, lo=2015, hi=2025) == (2023, 2025)
    assert lag_years(2022, 2026, lo=2020, hi=2025) == (2023, 2025)
    assert lag_years(2025, 2026, lo=2015, hi=2025) is None
    assert lag_years(2014, 2025, lo=2020, hi=2025) == (2020, 2025)
    assert lag_years(2022, 2026) == (2023, 2026)
    assert lag_label(2022, 2026, hi=2025) == "2023-2025"
    assert lag_label(2024, 2026, hi=2025) == "2025"
    assert lag_years(np.int64(2022), np.int32(2026), lo=np.int16(2015)) == (
        2023,
        2026,
    )
    assert lag_years(None, 0) is None


_BAD = [
    True,
    np.bool_(False),
    np.timedelta64(2020),
    np.datetime64("2020-01-01"),
    2020.0,
    float("nan"),
    np.float64(2020),
    np.ma.masked,
    complex(2020, 0),
    "2020",
    "20x0",
    dt.timedelta(days=1),
    dt.datetime(2020, 1, 1),
]


@pytest.mark.parametrize("bad", _BAD, ids=repr)
def test_lag_years_refuses_non_integer_years(bad):
    with pytest.raises(ValueError):
        lag_years(bad, 2025)
    with pytest.raises(ValueError):
        lag_years(2022, bad)
    with pytest.raises(ValueError):
        lag_years(2022, 2025, lo=bad)
    with pytest.raises(ValueError):
        lag_label(2022, 2025, hi=bad)


def test_lag_years_refuses_none_last_year_and_reversed_window():
    with pytest.raises(ValueError):
        lag_years(2022, None)
    with pytest.raises(ValueError):
        lag_years(2022, 2025, lo=2025, hi=2020)


@pytest.mark.parametrize("bad", [*_BAD, 2020.5], ids=repr)
def test_dashboard_refuses_non_integer_reliable_through(bad):
    d = _dashboard(_frame(_COUNTS))
    d._reliable_through_override = bad
    with pytest.raises(ValueError):
        d._rt()


def test_dashboard_accepts_numpy_integer_reliable_through():
    d = _dashboard(_frame(_COUNTS))
    d._reliable_through_override = np.int64(2020)
    assert d._rt() == 2020


def test_dashboard_refuses_a_missing_year_column():
    d = _dashboard(_frame(_COUNTS).drop(columns="YEAR"))
    with pytest.raises(ValueError):
        d._rt()


def test_dashboard_refuses_nan_and_float_years():
    df = _frame({2020: 3, 2021: 3}).astype({"YEAR": float})
    df.loc[0, "YEAR"] = np.nan
    with pytest.raises(ValueError):
        _dashboard(df)._rt()
    with pytest.raises(ValueError):
        _dashboard(_frame({2020: 3, 2021: 3}).astype({"YEAR": float}))._rt()
