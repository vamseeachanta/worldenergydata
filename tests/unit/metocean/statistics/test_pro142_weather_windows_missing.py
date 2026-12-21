"""PRO-142 rule 3: an undefined window statistic is not 0.

Hand calculations (synthetic hourly Hs, threshold 2.5 m, minimum window 12 h):
    72 h at 5.0 m: no hour is below 2.5 m, so there are 0 windows and the mean window
        length does not exist. Main stored mean_window_hours = 0.0.
    48 h in January at 1.0 m: January is 48 of 48 h below 2.5 m = 100.0 %; February to
        December have no observations. Main stored 0.0 % for each of those months.
    A metocean-stats failure is not "zero windows": main swallowed the exception and
        stored total_windows = 0.
"""

import math

import pandas as pd

from worldenergydata.metocean.statistics import weather_windows as ww
from worldenergydata.metocean.statistics.weather_windows import WeatherWindowAnalysis


def test_no_window_has_no_mean_length():
    idx = pd.date_range("2020-01-01", periods=72, freq="h")
    result = WeatherWindowAnalysis().operability(pd.Series(5.0, index=idx, name="hs"))
    assert result.total_windows == 0
    assert math.isnan(result.mean_window_hours)


def test_month_without_observations_is_not_zero_percent():
    idx = pd.date_range("2020-01-01", periods=48, freq="h")
    monthly = WeatherWindowAnalysis().monthly_operability(
        pd.Series(1.0, index=idx, name="hs"), threshold=2.5
    )
    assert monthly.loc[1, "operability_pct"] == 100.0
    assert monthly.loc[2:12, "operability_pct"].isna().all()


def test_backend_failure_is_not_zero_windows(monkeypatch):
    def broken(**kwargs):
        raise IndexError("list index out of range")

    monkeypatch.setattr(ww.ms, "weather_window_length", broken)
    idx = pd.date_range("2020-01-01", periods=48, freq="h")
    series = pd.Series([1.0] * 24 + [5.0] * 24, index=idx, name="hs")
    result = WeatherWindowAnalysis().operability(series, threshold=2.5)
    assert result.total_windows is None
    assert math.isnan(result.mean_window_hours)
    assert result.windows_status.startswith("not evaluated: metocean-stats")
