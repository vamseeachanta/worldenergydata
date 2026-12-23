"""SafetyCalibrator observation span: dates left out are counted (#2511).

The span sets ``incidents_per_year``. Before this fix an unreadable date was
dropped without a count, a missing date column invented a one-year span, any
parse error was swallowed into that same one-year span, and integer years were
read as nanoseconds after 1970.
"""

from __future__ import annotations

import math
from decimal import Decimal
from fractions import Fraction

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


# ---------------------------------------------------------------------------
# Follow-up to #2633 (after-merge read)
# ---------------------------------------------------------------------------

# 2014-06-30 to 2023-06-30 is 9 * 365 + 2 leap days (2016, 2020) = 3287 days,
# 3287 / 365.25 = 8.999316 years, 10 / 8.999316 = 1.1112 per year.
_NINE_YEAR_RATE = 10 / (3287 / 365.25)


@pytest.mark.parametrize("first_last", ["first", "last"])
def test_mixed_iso_forms_parse_in_any_order(first_last):
    # Point 1: a date-only and nine date-time ISO strings after a blank. The
    # format must not be inferred from whichever value happens to come first.
    times = [d + "T00:00:00" for d in TEN_YEARS[1:]]
    dates = [TEN_YEARS[0], *times] if first_last == "first" else [*times, TEN_YEARS[0]]
    report = _report(_incidents([" ", *dates]))
    assert report.dates_unreadable == 0
    assert report.dates_missing == 1
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert report.years_covered == pytest.approx(3287 / 365.25)
    # Eleven rows count as incidents (the blank-dated one too); only the span
    # leaves it out: 11 / 8.999316 = 1.2223 per year.
    assert list(_rates(report)) == pytest.approx([11 / (3287 / 365.25)] * 2, abs=1e-4)
    assert round(11 / (3287 / 365.25), 4) == 1.2223


def test_mixed_iso_forms_with_nan_and_reviewer_example():
    # The reviewer's exact pair: one blank, 2014 date-only, eight date-times
    # (2016-2023). Nine dates, 2014-06-30 to 2023-06-30, in both orders.
    times = [d + "T00:00:00" for d in TEN_YEARS[2:]]
    a = _report(_incidents([" ", TEN_YEARS[0], *times]))
    b = _report(_incidents([np.nan, *times, TEN_YEARS[0]]))
    for report in (a, b):
        assert report.dates_unreadable == 0
        assert report.dates_missing == 1
        assert report.date_range == ("2014-06-30", "2023-06-30")
        assert list(_rates(report)) == pytest.approx([_NINE_YEAR_RATE] * 2, abs=1e-4)
    assert round(_NINE_YEAR_RATE, 4) == 1.1112


def test_other_written_dates_still_read():
    # Not ISO: still read one value at a time, so 06/30/2014 is not lost.
    dates = ["06/30/2014", *TEN_YEARS[1:]]
    report = _report(_incidents(dates))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")


@pytest.mark.parametrize("clock", ["12:00", "00:00:00", "3pm", "June 30"])
def test_text_without_a_year_is_unreadable(clock):
    # Point 2: the parser fills a missing year (and date) from today.
    report = _report(_incidents([clock] * 10))
    assert report.dates_unreadable == 10
    assert report.dates_missing == 0
    assert report.date_range == ("", "")
    assert math.isnan(report.years_covered)
    assert report.to_dataframe()["incidents_per_year"].isna().all()


def test_clock_times_among_dates_are_left_out():
    report = _report(_incidents(["12:00", *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")


@pytest.mark.parametrize(
    "number",
    [
        Decimal("2014"),
        Decimal("2014.0"),
        Fraction(2014, 1),
        np.int64(2014),
        np.uint16(2014),
    ],
)
def test_any_numeric_year_is_refused(number):
    # Point 3: Decimal and Fraction are numbers too.
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(_incidents([number, *TEN_YEARS[1:]]))


def test_decimal_nan_is_a_missing_date():
    report = _report(_incidents([Decimal("NaN"), *TEN_YEARS[1:]]))
    assert report.dates_missing == 1
    assert report.dates_unreadable == 0
    assert report.date_range == ("2015-06-30", "2023-06-30")


def test_no_rows_gives_no_rate_but_keeps_fallback_scores():
    # Point 4: no rows means no exposure, so no rate (not 0.0 per year).
    report = _report(_incidents([]))
    assert math.isnan(report.years_covered)
    assert report.date_range == ("", "")
    assert report.dates_missing == 0
    frame = report.to_dataframe()
    assert len(frame) == 36
    assert frame["incidents_per_year"].isna().all()
    assert (frame["calibrated_score"] > 0).all()
    assert not frame["data_driven"].any()


def test_rows_without_columns_count_missing_dates_by_row():
    report = _report(pd.DataFrame(index=range(10)))
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)
    assert report.to_dataframe()["incidents_per_year"].isna().all()
    # Same rule-based scores as an empty frame.
    pd.testing.assert_series_equal(
        report.to_dataframe()["calibrated_score"],
        _report(pd.DataFrame()).to_dataframe()["calibrated_score"],
    )


@pytest.mark.parametrize(
    "first",
    [
        "2014-06-30T00:00:00+00:00",
        "2014-06-30T03:00:00+03:00",
        "30 June 2014 00:00 UTC",
    ],
)
def test_dates_with_a_time_zone_sit_beside_plain_dates(first):
    # A time zone on one value must neither raise nor push the rest out.
    report = _report(_incidents([first, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert report.years_covered == pytest.approx(3287 / 365.25)


def test_date_objects_and_timestamps_mix_with_text():
    import datetime as dt

    dates = [dt.date(2014, 6, 30), np.datetime64("2015-06-30"), *TEN_YEARS[2:]]
    report = _report(_incidents(dates))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
