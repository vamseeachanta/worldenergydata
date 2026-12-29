"""SafetyCalibrator observation span: dates left out are counted (#2511).

The span sets ``incidents_per_year``. Before this fix an unreadable date was
dropped without a count, a missing date column invented a one-year span, any
parse error was swallowed into that same one-year span, and integer years were
read as nanoseconds after 1970.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.safety_analysis.calibrator import SafetyCalibrator


def _incidents(dates) -> pd.DataFrame:
    """Pipeline spills: two combinations, each data driven at ten incidents."""
    return pd.DataFrame(
        {
            "incident_type": ["spill"] * len(dates),
            "equipment_type": [None] * len(dates),
            "spill_location": ["pipeline"] * len(dates),
            "injury_type": [None] * len(dates),
            "severity": ["recordable"] * len(dates),
            "incident_date": dates,
        }
    )


TEN_YEARS = [f"{year}-06-30" for year in range(2014, 2024)]


def _report(df):
    return SafetyCalibrator().fit(df).calibration_report()


def _rates(report):
    rates = report.to_dataframe()["incidents_per_year"]
    return rates[rates.notna() & (rates > 0)]


def test_readable_dates_control():
    report = _report(_incidents(TEN_YEARS))
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert report.years_covered == pytest.approx(3287 / 365.25)
    assert report.dates_missing == 0
    assert report.dates_unreadable == 0
    assert report.total_incidents_used == 20
    assert list(_rates(report)) == pytest.approx([10 / (3287 / 365.25)] * 2, abs=1e-4)


def test_unreadable_dates_are_counted():
    dates = ["2014-13-45", "not a date"] + TEN_YEARS[2:]
    report = _report(_incidents(dates))
    assert report.dates_unreadable == 2
    assert report.dates_missing == 0
    # The span comes from the eight readable dates, and says so.
    assert report.date_range == ("2016-06-30", "2023-06-30")


@pytest.mark.parametrize("blank", [None, np.nan, pd.NA, pd.NaT, " ", ""])
def test_missing_dates_are_counted(blank):
    dates = [blank, blank, blank] + TEN_YEARS[3:]
    report = _report(_incidents(dates))
    assert report.dates_missing == 3
    assert report.dates_unreadable == 0
    assert report.date_range == ("2017-06-30", "2023-06-30")


@pytest.mark.parametrize("blank", [None, np.nan, pd.NA, " "])
def test_no_readable_date_gives_no_rate(blank):
    report = _report(_incidents([blank] * 10))
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)
    assert report.date_range == ("", "")
    rates = report.to_dataframe()["incidents_per_year"]
    # No span, so no rate: never the count divided by an invented one year.
    assert rates.isna().all()


def test_missing_date_column_gives_no_rate_but_keeps_scores():
    with_dates = _report(_incidents(TEN_YEARS))
    without = _report(_incidents(TEN_YEARS).drop(columns=["incident_date"]))
    assert math.isnan(without.years_covered)
    assert without.dates_missing == 10
    assert without.to_dataframe()["incidents_per_year"].isna().all()
    # Scores are relative frequencies, so they do not depend on the span.
    pd.testing.assert_series_equal(
        with_dates.to_dataframe()["calibrated_score"],
        without.to_dataframe()["calibrated_score"],
    )


@pytest.mark.parametrize("dtype", [np.int32, np.int64, np.float64, bool])
def test_numeric_dates_are_refused(dtype):
    df = _incidents(np.arange(2014, 2024).astype(dtype))
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(df)


def test_one_number_among_dates_is_refused():
    dates = [np.int32(2014)] + TEN_YEARS[1:]
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(_incidents(dates))


def test_datetime_column_with_nat_is_counted():
    dates = pd.to_datetime(TEN_YEARS)
    dates = dates.where(np.arange(10) >= 1)  # first becomes NaT
    report = _report(_incidents(dates))
    assert report.dates_missing == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")
    assert len(_rates(report)) == 2
