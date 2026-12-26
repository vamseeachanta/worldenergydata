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


# ---------------------------------------------------------------------------
# Follow-up round 2 (the second reader, 23 Dec 2026)
# ---------------------------------------------------------------------------


def _assert_all_unreadable(report, n=10):
    assert report.dates_unreadable == n
    assert report.dates_missing == 0
    assert report.date_range == ("", "")
    assert math.isnan(report.years_covered)
    assert report.to_dataframe()["incidents_per_year"].isna().all()


@pytest.mark.parametrize("word", ["today", "now", " Today ", "NOW", "tomorrow"])
def test_words_for_the_current_time_are_unreadable(word):
    # Point 1: pandas reads "today" and "now" as the clock, which states no year.
    _assert_all_unreadable(_report(_incidents([word] * 10)))


@pytest.mark.parametrize(
    "text",
    [
        "2014-06-30T00:00:00+00:60",  # offset minutes run 00-59 (RFC 3339 5.6)
        "2014-06-30T00:00:00+25:00",  # offset hours beyond 24
        "30 June 2014 23:00:00 XYZ",  # zone name the parser cannot resolve
    ],
)
def test_unusable_time_zones_are_unreadable(text):
    # Point 2 (and the +25:00 note): no usable UTC offset, so no date.
    _assert_all_unreadable(_report(_incidents([text] * 10)))


@pytest.mark.parametrize(
    "text",
    ["2014-06-30T00:00:00+00:60", "2014-06-30T00:00:00+25:00", "9999-12-31"],
)
def test_one_bad_value_among_dates_is_counted_not_raised(text):
    # Notes: a bad offset or a date beyond pandas' range (2262-04-11) is one
    # unreadable row, not an exception. Span 2015-2023 is 8 * 365 + 2 = 2922
    # days, 10 / (2922 / 365.25) = 1.2500 per year.
    report = _report(_incidents([text, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 / (2922 / 365.25)] * 2, abs=1e-4)
    assert round(10 / (2922 / 365.25), 4) == 1.25


@pytest.mark.parametrize("text", ["2014-W27-1", "2014W271", "2014-181", "2014181"])
def test_iso_week_and_ordinal_dates_are_read(text):
    # Point 3: week 27 Monday of 2014 and day 181 of 2014
    # (31 + 28 + 31 + 30 + 31 + 30 = 181) are both 30 June 2014.
    import datetime as dt

    assert dt.date.fromisocalendar(2014, 27, 1) == dt.date(2014, 6, 30)
    report = _report(_incidents([text, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([_NINE_YEAR_RATE] * 2, abs=1e-4)


def test_zone_examples_and_iso_forms_with_int32_neighbours_refused():
    # Unusual input: an int32 among new ISO forms is still refused as a number.
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["2014-W27-1", np.int32(2015), *TEN_YEARS[2:]])
        )


def test_empty_refit_clears_the_previous_calibration():
    # Note: refitting on no rows must not keep the last fit's data-driven scores.
    c = SafetyCalibrator().fit(_incidents(TEN_YEARS))
    assert c.assess("subsea_pipeline", "corrosion")["data_driven"] is True
    c.fit(_incidents([]))
    result = c.assess("subsea_pipeline", "corrosion")
    assert result["data_driven"] is False
    assert result["risk_score"] == pytest.approx(
        SafetyCalibrator._rule_based_score("subsea_pipeline", "corrosion")
    )


def test_date_object_beyond_pandas_range_is_counted():
    import datetime as dt

    report = _report(_incidents([dt.date(9999, 12, 31), *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 00:00 +00:60",
        "30 June 2014 00:00 +0060",
        "30 June 2014 00:00 -2500",
    ],
)
def test_written_dates_with_impossible_offsets_are_unreadable(text):
    # The generic parser accepts these (as +01:00 and -25:00); they are not offsets.
    _assert_all_unreadable(_report(_incidents([text] * 10)))


@pytest.mark.parametrize(
    "text",
    ["29 June 2014 19:00 -0500", "2014-06-30T05:30:00+05:30", "2014-06-29T24:00:00"],
)
def test_valid_offsets_and_end_of_day_resolve_to_midnight_utc(text):
    # 19:00 at -05:00 and 05:30 at +05:30 are 00:00 UTC on 30 June; ISO 24:00
    # on 29 June is the end of that day, also 30 June 00:00.
    report = _report(_incidents([text, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert report.years_covered == pytest.approx(3287 / 365.25)


# --- Second reader, round 3 -------------------------------------------------


def test_dashed_years_without_a_time_are_not_offsets():
    # "-1990" after "06-30" is a year, not a zone: no time precedes it.
    # 30 June 1990 to 30 June 1999 is 9 x 365 + 2 (1992, 1996) = 3287 days.
    report = _report(_incidents([f"06-30-{y}" for y in range(1990, 2000)]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("1990-06-30", "1999-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 00:00 UTC+00:60",
        "2014-06-30T00:00:00+0:60",
        "30 June 2014 00:00 GMT-24",
        "30 June 2014 00:00 +2:75",
    ],
)
def test_offsets_after_a_zone_name_or_one_digit_hour_are_checked(text):
    _assert_all_unreadable(_report(_incidents([text] * 10)))


@pytest.mark.parametrize(
    "text", ["30 June 2014 00:00 UTC+00:00", "30 June 2014 05:30 +5:30"]
)
def test_valid_offsets_after_a_zone_name_or_one_digit_hour_still_read(text):
    report = _report(_incidents([text, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")


@pytest.mark.parametrize("text", ["2014-W53-1", "2014W531", "2014-W53", "2014-W00-1"])
def test_nonexistent_iso_week_is_unreadable(text):
    # 2014 has 52 ISO weeks: 29 Dec 2014 is 2015-W01-1. Without it the span
    # is 2015-2023, 8 x 365 + 2 = 2922 days, 10 x 365.25 / 2922 = 1.2500.
    report = _report(_incidents([text, *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 2922] * 2, abs=1e-4)


def test_week_53_of_a_long_iso_year_is_read():
    # 2015 has 53 ISO weeks; 2015-W53-1 is Monday 28 Dec 2015.
    report = _report(_incidents(["2015-W53-1", *TEN_YEARS[2:]]))
    assert report.dates_unreadable == 0
    assert report.date_range == ("2015-12-28", "2023-06-30")


def test_nonexistent_ordinal_day_is_unreadable():
    report = _report(_incidents(["2014-366", *TEN_YEARS[1:]]))
    assert report.dates_unreadable == 1
    assert report.date_range == ("2015-06-30", "2023-06-30")


def test_nanoseconds_in_iso_text_are_kept():
    # 3287 days less 1 ns: .days gives 3286, so 10 x 365.25 / 3286 = 1.1115.
    dates = ["2014-06-30T00:00:00.000000001Z"]
    dates += [d + "T00:00:00.000000000Z" for d in TEN_YEARS[1:]]
    report = _report(_incidents(dates))
    assert report.dates_unreadable == 0
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3286] * 2, abs=1e-4)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2014-06-30T00:00:00.123456789Z", "2014-06-30 00:00:00.123456789"),
        ("2014-06-30T05:30:00,0000000019+05:30", "2014-06-30 00:00:00.000000001"),
        ("30 June 2014 00:00:00.1234567", "2014-06-30 00:00:00.123456700"),
        ("2014-06-30T00:00:00.5Z", "2014-06-30 00:00:00.500000000"),
    ],
)
def test_fractional_seconds_keep_nanoseconds(text, expected):
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp(expected)


# Round 4 of the second reader's review of #2642.


def _first(text):
    return _report(_incidents([text, *TEN_YEARS[1:]]))


def _ten(text):
    return _report(_incidents([text] * 10))


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 05:30 UTC+05:30",
        "30 June 2014 05:30 UTC +05:30",
        "30 June 2014 05:30 +05:30",
        "30 June 2014 03:00 GMT+0300",
        "29 June 2014 19:00 UTC-05:00",
        "29 June 2014 19:00 GMT-5",
    ],
)
def test_offset_after_utc_name_is_not_reversed(text):
    # 05:30 - 05:30, 03:00 - 03:00 and 19:00 + 5 h all give 30 June 00:00 UTC:
    # 3287 days to 2023-06-30, 10 x 365.25 / 3287 = 1.1112 (reversed: 1.1115).
    report = _first(text)
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert report.years_covered == pytest.approx(3287 / 365.25)
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)


@pytest.mark.parametrize(
    "text",
    [
        "2014-06-30T00:00:00+-1:00",
        "2014-06-30T00:00:00+00-60",
        "2014-06-30T00:00:00-+01",
        "2014-06-30T00:00:00+0:00",
        "2014-06-30T00:00:00+ 1:00",
    ],
)
def test_malformed_iso_offsets_are_unreadable(text):
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "20140630 000000.000000001",
        "20140630T000000.000000001",
        "20140630 000000,000000001",
    ],
)
def test_compact_time_keeps_nanoseconds_with_any_separator(text):
    # 3287 days less 1 ns: .days gives 3286, so 10 x 365.25 / 3286 = 1.1115.
    report = _first(text)
    assert report.dates_unreadable == 0
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3286] * 2, abs=1e-4)


@pytest.mark.parametrize(
    "text", ["2014-06-29T24:00:00.000000001Z", "2014-06-29T240000.0000000001Z"]
)
def test_time_past_2400_by_nanoseconds_is_unreadable(text):
    # The second has its nonzero digit tenth, which pandas cannot hold, but
    # it is still past 24:00, so it is refused.
    _assert_all_unreadable(_ten(text))


def test_exact_2400_with_nine_zero_digits_is_midnight():
    report = _first("2014-06-29T24:00:00.000000000Z")
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")


@pytest.mark.parametrize(
    "text, readable",
    [
        ("1677-09-21T00:12:43.145224193Z", True),  # pandas minimum
        ("1677-09-21T00:12:43.145224999Z", True),
        ("1677-09-21T00:12:43.145224192Z", False),  # 1 ns below it
        ("2262-04-11T23:47:16.854775807Z", True),  # pandas maximum
        ("2262-04-11T23:47:16.854775808Z", False),  # 1 ns above it
        ("21 September 1677 00:12:43.145224193", True),
    ],
)
def test_pandas_limits_apply_to_the_complete_time(text, readable):
    # Ten equal dates: zero span, floored to one year, 10 / 1 = 10.0 per year.
    report = _ten(text)
    if readable:
        assert report.dates_unreadable == 0
        assert list(_rates(report)) == pytest.approx([10.0] * 2)
    else:
        _assert_all_unreadable(report)


def test_round_4_inputs_beside_nan_and_none():
    dates = [
        "30 June 2014 05:30 UTC+05:30",
        np.nan,
        None,
        "2014-06-30T00:00:00+-1:00",
        "2014-06-29T24:00:00.000000001Z",
        *TEN_YEARS[5:],
    ]
    report = _report(_incidents(dates))
    assert report.dates_missing == 2
    assert report.dates_unreadable == 2
    assert report.date_range == ("2014-06-30", "2023-06-30")


def test_round_4_inputs_with_an_int32_neighbour_still_refused():
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["30 June 2014 05:30 UTC+05:30", np.int32(2015), *TEN_YEARS[2:]])
        )


# Round 5 of the second reader's review of #2642.


@pytest.mark.parametrize(
    "text",
    [
        "Mon, 30 Jun 2014 00:00:00 +0060 (UTC)",
        "30 June 2014 00:00 +25:00 (GMT)",
        "2014-06-30T00:00:00+00:60 (UTC)",
    ],
)
def test_trailing_zone_label_does_not_hide_an_impossible_offset(text):
    # dateutil let the UTC/GMT label reset the offset to zero: 10.0 per year.
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "2014-06-30T00:00:00+00:00 (UTC)",
        "2014-06-30T00:00:00 +00:00 (UTC)",
        "Mon, 30 Jun 2014 00:00:00 +0000 (UTC)",
        "30 June 2014 05:30 +05:30 (UTC)",
        "30 June 2014 05:30 +0530 (IST)",
    ],
)
def test_trailing_zone_label_after_a_valid_offset_is_read(text):
    # The numeric zone governs: 05:30 - 05:30 = 00:00 UTC on 30 June.
    # 3287 days to 2023-06-30, 10 x 365.25 / 3287 = 1.1112 (was 1.2500).
    report = _first(text)
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp("2014-06-30")


def test_zone_label_without_a_numeric_offset_is_still_unreadable():
    # No numeric zone to govern, so the comment is not dropped (as in r4).
    _assert_all_unreadable(_ten("30 June 2014 00:00 (EST)"))


@pytest.mark.parametrize(
    "text",
    [
        "2014-06-30T00:00:+1Z",
        "2014-06-30T00:+1:00Z",
        "2014-06-30T00:00:-1Z",
        "2014-06-30T00: 1:00Z",
        "2014-06-30T00:00: 1Z",
        "2014-06-30T00:1 :00Z",
    ],
)
def test_signed_or_spaced_iso_clock_fields_are_unreadable(text):
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text", ["2014-06-30T00:00:00Z", "2014-06-30T0000Z", "2014-06-30T00Z"]
)
def test_two_digit_iso_clock_fields_still_read(text):
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp("2014-06-30")


@pytest.mark.parametrize(
    "text", ["30 June 2014 00:00:0.000000001", "30 June 2014 00:00:00.000000001"]
)
def test_unpadded_free_text_seconds_keep_nanoseconds(text):
    # 3287 days less 1 ns gives 3286 whole days: 10 x 365.25 / 3286 = 1.1115.
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp(
        "2014-06-30 00:00:00.000000001"
    )
    assert list(_rates(_first(text))) == pytest.approx(
        [10 * 365.25 / 3286] * 2, abs=1e-4
    )


def test_span_wider_than_a_pandas_timedelta_is_counted():
    # 1677-09-21 00:12:43 to 2023-06-30: 126290 calendar days less the
    # 00:12:43 start is 126289 whole days, beyond Timedelta.max (106751 days).
    # 10 x 365.25 / 126289 = 0.0289 per year.
    report = _first("1677-09-21T00:12:43.145224193Z")
    assert report.date_range == ("1677-09-21", "2023-06-30")
    assert report.years_covered == pytest.approx(126289 / 365.25)
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 126289] * 2, abs=1e-4)


def test_round_5_inputs_beside_nan_none_and_a_missing_column():
    dates = [
        "2014-06-30T00:00:00+00:00 (UTC)",
        np.nan,
        None,
        "Mon, 30 Jun 2014 00:00:00 +0060 (UTC)",
        "2014-06-30T00:00:+1Z",
        *TEN_YEARS[5:],
    ]
    report = _report(_incidents(dates))
    assert report.dates_missing == 2
    assert report.dates_unreadable == 2
    assert report.date_range == ("2014-06-30", "2023-06-30")
    no_column = _incidents(dates).drop(columns="incident_date")
    report = _report(no_column)
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)


def test_round_5_inputs_with_an_int32_neighbour_still_refused():
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["2014-06-30T00:00:00+00:00 (UTC)", np.int32(2015), *TEN_YEARS[2:]])
        )


# Round 6 of the second reader's review of #2642.


@pytest.mark.parametrize(
    "text",
    [
        "2014-06-30 (EST)",
        "06-30-1990 (EST)",
        "2014-06-30 (EST) (local)",
        "30-06-2014 (India (IST))",
    ],
)
def test_date_dash_before_a_label_is_not_a_zone(text):
    # No clock time, so -30 or -1990 is part of the date, not a numeric zone,
    # and the unresolved label keeps the row unreadable (r5 gave 10.0 a year).
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 00:00 +25:00 +0000 (local time)",
        "30 June 2014 00:00 +25:00 +0000",
        "30 June 2014 00:00 +0060 +0000",
        "30 June 2014 00:00 +0000 +0060",
        "30 June 2014 00:00 +0000 +0000",
        "2014-06-30 00:00:00-05:00 +0000",
        "30 June 2014 05:30 UTC+05:30 -0100",
    ],
)
def test_competing_numeric_zones_are_unreadable(text):
    # dateutil keeps the last offset; RFC 5322 3.3 gives one zone per date.
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "Mon, 30 Jun 2014 05:30:00 +0530 (IST)",
        "Mon, 30 Jun 2014 05:30:00 +0530 (IST) (India)",
        "Mon, 30 Jun 2014 05:30:00 +0530 (India (IST))",
        "Mon, 30 Jun 2014 05:30:00 +0530  (IST)  (India (IST))  ",
        "2014-06-30T05:30:00+05:30 (IST) (India)",
    ],
)
def test_every_trailing_comment_after_a_numeric_zone_is_dropped(text):
    # 05:30 - 05:30 = 00:00 UTC on 30 June: 3287 days to 2023-06-30,
    # 10 x 365.25 / 3287 = 1.1112 a year (r5: 2922 days, 1.2500).
    report = _first(text)
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp("2014-06-30")


@pytest.mark.parametrize(
    "text",
    [
        "Mon, 30 Jun 2014 05:30:00 +0530 (IST",
        "Mon, 30 Jun 2014 05:30:00 +0530 IST)",
        "Mon, 30 Jun 2014 05:30:00 +0530 (India (IST)",
    ],
)
def test_unbalanced_comment_stays_unreadable(text):
    _assert_all_unreadable(_ten(text))


def test_round_6_inputs_beside_nan_none_and_a_missing_column():
    dates = [
        "Mon, 30 Jun 2014 05:30:00 +0530 (India (IST))",
        np.nan,
        None,
        "2014-06-30 (EST)",
        "30 June 2014 00:00 +25:00 +0000 (local time)",
        *TEN_YEARS[5:],
    ]
    report = _report(_incidents(dates))
    assert report.dates_missing == 2
    assert report.dates_unreadable == 2
    assert report.date_range == ("2014-06-30", "2023-06-30")
    report = _report(_incidents(dates).drop(columns="incident_date"))
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)


def test_round_6_inputs_with_an_int32_neighbour_still_refused():
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["2014-06-30 (EST)", np.int32(2015), *TEN_YEARS[2:]])
        )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("00:00 30-06-2014", "2014-06-30 00:00"),
        ("00:00 2014-06-30 +0000", "2014-06-30 00:00"),
        ("12:00 30-06-2014 -0500", "2014-06-30 17:00"),
        ("Mon Jun 30 00:00:00 -0500 2014", "2014-06-30 05:00"),
        ("2014-06-30 00:00:00-05:00", "2014-06-30 05:00"),
    ],
)
def test_one_zone_or_date_dashes_after_the_time_still_read(text, expected):
    # Dashes inside a date after the clock are not a second zone.
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp(expected)


# Round 7 of the second reader's review of #2642.


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 12:00 AM +0060 (UTC)",
        "20140630 000000 +0060 (UTC)",
        "30 June 2014 12:00 AM +2500 (GMT)",
    ],
)
def test_zone_comment_after_any_clock_does_not_hide_a_bad_offset(text):
    # r6 dropped comments only after H:MM or T-clocks, so "(UTC)" reset the
    # +0060 to zero after AM/PM or compact clocks: 10.0 a year.
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 05:30 AM +0530 (UTC)",
        "20140630 053000 +0530 (UTC)",
        r"Mon, 30 Jun 2014 05:30:00 +0530 (India \) IST)",
        r"Mon, 30 Jun 2014 05:30:00 +0530 (India \( IST)",
        r"Mon, 30 Jun 2014 05:30:00 +0530 (a \\) (b)",
    ],
)
def test_numeric_zone_governs_after_any_clock_and_escaped_brackets(text):
    # 05:30 - 05:30 = 00:00 UTC: 3287 days, 10 x 365.25 / 3287 = 1.1112
    # (r6: 05:30 UTC, 3286 days, 1.1115; or 2014 dropped, 2922 days, 1.2500).
    report = _first(text)
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp("2014-06-30")


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 00:00 +0060+0000",
        "20140630 000000 +0060 +0000",
        "20140630 000000 +0000 +0000",
        "30 June 2014 12:00 AM -0500+0000",
        "30 June 2014 05:30 GMT+3 +0000",
    ],
)
def test_adjacent_or_compact_competing_zones_are_unreadable(text):
    # dateutil keeps the last offset; every offset it reads is counted.
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        r"Mon, 30 Jun 2014 05:30:00 +0530 (IST\)",
        r"Mon, 30 Jun 2014 05:30:00 +0530 (India (IST\)",
        "Mon, 30 Jun 2014 05:30:00 +0530 (IST))",
        "2014-06-30 (EST",
    ],
)
def test_escaped_bracket_does_not_close_a_comment(text):
    # RFC 5322 3.2.1: a backslash pair is literal, so these never close.
    _assert_all_unreadable(_ten(text))


def test_round_7_inputs_beside_nan_none_and_a_missing_column():
    dates = [
        r"Mon, 30 Jun 2014 05:30:00 +0530 (India \) IST)",
        np.nan,
        None,
        "20140630 000000 +0060 (UTC)",
        "20140630 000000 +0060 +0000",
        *TEN_YEARS[5:],
    ]
    report = _report(_incidents(dates))
    assert report.dates_missing == 2
    assert report.dates_unreadable == 2
    assert report.date_range == ("2014-06-30", "2023-06-30")
    report = _report(_incidents(dates).drop(columns="incident_date"))
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)


@pytest.mark.parametrize("number", [np.int32(2014), np.int64(2014), np.uint16(2014)])
def test_round_7_inputs_with_numpy_integer_neighbours_still_refused(number):
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["20140630 000000 +0060 (UTC)", number, *TEN_YEARS[2:]])
        )


# Round 8 of the second reader's review of #2642.


@pytest.mark.parametrize(
    "text",
    [
        "30 June 2014 00:00 +0060 (UTC) +0000",
        "30 June 2014 00:00 +0000 (UTC) +0060",
        "Mon Jun 30 00:00:00 +0060 (UTC) 2014",
        "Mon Jun 30 00:00:00 +0060 2014",
        "Mon Jun 30 00:00:00 +2500 (GMT) 2014",
        "2014-06-30T00:00:00+00:00 (UTC) +0060",
    ],
)
def test_comment_between_zones_or_before_the_year_hides_no_offset(text):
    # Every comment becomes a space, so both offsets are counted and an
    # impossible one is seen (r7: 10.0 per year from equal dates).
    _assert_all_unreadable(_ten(text))


@pytest.mark.parametrize(
    "text",
    [
        "2014-W27-1T00:00:00+00:00 (UTC)",
        "2014-181T00:00:00+00:00 (UTC)",
        "2014W271T000000+0000 (UTC)",
        "Mon Jun 30 05:30:00 +0530 (UTC) 2014",
        "Mon Jun 30 05:30:00 (IST) +0530 2014",
    ],
)
def test_commented_week_ordinal_and_year_last_dates_read(text):
    # All mean 30 June 2014 00:00 UTC: 3287 days, 10 x 365.25 / 3287 = 1.1112
    # (r7: 1.2500 for week and ordinal, 1.1115 for the year-last +0530 form).
    report = _first(text)
    assert report.dates_unreadable == 0
    assert report.date_range == ("2014-06-30", "2023-06-30")
    assert list(_rates(report)) == pytest.approx([10 * 365.25 / 3287] * 2, abs=1e-4)
    assert SafetyCalibrator._read_text_date(text) == pd.Timestamp("2014-06-30")


@pytest.mark.parametrize(
    "text",
    ["2014-W53-1T00:00:00+00:00 (UTC)", "2014-W27-1T00:00:00+00:60 (UTC)"],
)
def test_commented_invalid_week_or_offset_stays_unreadable(text):
    _assert_all_unreadable(_ten(text))


def test_round_8_inputs_beside_nan_none_and_a_missing_column():
    dates = [
        "2014-W27-1T00:00:00+00:00 (UTC)",
        np.nan,
        None,
        "30 June 2014 00:00 +0060 (UTC) +0000",
        "Mon Jun 30 00:00:00 +0060 (UTC) 2014",
        *TEN_YEARS[5:],
    ]
    report = _report(_incidents(dates))
    assert report.dates_missing == 2
    assert report.dates_unreadable == 2
    assert report.date_range == ("2014-06-30", "2023-06-30")
    report = _report(_incidents(dates).drop(columns="incident_date"))
    assert report.dates_missing == 10
    assert math.isnan(report.years_covered)


@pytest.mark.parametrize("number", [np.int32(2014), np.int64(2014), np.uint16(2014)])
def test_round_8_inputs_with_numpy_integer_neighbours_still_refused(number):
    with pytest.raises(ValueError, match="incident_date"):
        SafetyCalibrator().fit(
            _incidents(["2014-181T00:00:00+00:00 (UTC)", number, *TEN_YEARS[2:]])
        )
