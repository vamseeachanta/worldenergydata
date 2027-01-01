"""Lifecycle dates that cannot be read raise instead of vanishing (#2511).

``aggregate_lifecycle`` read ``completion_date`` and ``permit_issued_date``
with ``to_datetime(errors="coerce")``. An unreadable date became NaT without a
message: the well still counted in ``completion_count`` (the text is not
blank) but left ``completion_dates`` and ``median_permit_to_completion_days``.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from worldenergydata.texas_rrc.field_development.metrics import (
    _aggregate_lifecycle,
    build_field_development_metrics,
)
from worldenergydata.texas_rrc.field_development.sources import (
    FieldDevelopmentInputs,
)
from worldenergydata.texas_rrc.lifecycle.io import load_lifecycle_spine


def _well(api, permit="2020-01-01", completion="2020-01-11"):
    return {
        "api14": api,
        "district": "08",
        "field_number": "00010001",
        "field_name": "SPRABERRY",
        "lease_number": "02001",
        "operator_number": "300001",
        "well_status": "PRODUCING",
        "permit_number": "100",
        "permit_issued_date": permit,
        "completion_date": completion,
    }


def _three_wells(column, bad):
    rows = [
        _well("42001000010000"),
        _well("42001000020000", completion="2020-01-31"),
        _well("42001000030000"),
    ]
    rows[2][column] = bad
    frame = pd.DataFrame(rows)
    frame[column] = frame[column].astype(object)
    frame.at[2, column] = bad
    return frame


@pytest.mark.parametrize("column", ["completion_date", "permit_issued_date"])
@pytest.mark.parametrize(
    "bad",
    [
        "2020-13-01",
        "2021-02-29",
        "not a date",
        "nan",
        "now",
        "today",
        "12:34",
        "7:30 a. m.",
        "1:23 p. m.",
        "7:30 a . m .",
        "1:23:45.678 p m",
        "1:23:45.678 PM",
        "2020-03-09 12:00 CDT",
        "2020-03-09T12:00EST",
        "2020-01-11\x00",
        "2020-01-11T00:00+05:00",
        pd.Timestamp("2020-01-11", tz="UTC"),
        "1500-01-01",
        dt.date(1500, 1, 1),
        np.datetime64("1500-01-01"),
        True,
        np.bool_(False),
        20200111,
        np.int32(20200111),
        1.5,
        complex(1, 0),
        dt.timedelta(days=1),
        np.ma.masked,
    ],
)
def test_unreadable_date_raises(column, bad):
    with pytest.raises(ValueError, match=column):
        _aggregate_lifecycle(_three_wells(column, bad))


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, pd.NaT, "", "  "])
def test_missing_date_stays_missing(missing):
    out = _aggregate_lifecycle(_three_wells("completion_date", missing))

    assert out["completion_count"].tolist() == [2]
    assert len(out.at[0, "completion_dates"]) == 2
    # 10 and 30 days; the median is 20.
    assert out.at[0, "median_permit_to_completion_days"] == 20.0


@pytest.mark.parametrize(
    "value",
    [
        "2020-02-29",
        "20200229",
        "2020-02-29 12:00 AM",
        dt.date(2020, 2, 29),
        dt.datetime(2020, 2, 29),
        pd.Timestamp("2020-02-29"),
        np.datetime64("2020-02-29"),
    ],
)
def test_readable_dates_are_counted(value):
    out = _aggregate_lifecycle(_three_wells("completion_date", value))

    # Leap day: 2020-01-01 to 2020-02-29 is 59 days; median of 10, 30, 59.
    assert out["completion_count"].tolist() == [3]
    assert pd.Timestamp("2020-02-29") in out.at[0, "completion_dates"]
    assert out.at[0, "median_permit_to_completion_days"] == 30.0


@pytest.mark.parametrize(
    "value",
    ["12:34 20200229", "12:34 29.02.2020", "12:34,29.02.2020", "12:34,02.29.2020"],
)
@pytest.mark.parametrize("column", ["completion_date", "permit_issued_date"])
def test_time_first_timestamp_preserves_calendar_date(tmp_path, column, value):
    frame = _three_wells(column, value)
    if column == "permit_issued_date":
        # Leap day at 12:34 to March 2 at midnight is one full day.
        frame.at[2, "completion_date"] = "2020-03-02"
    path = tmp_path / "spine.csv"
    frame.to_csv(path, index=False)
    out = _aggregate_lifecycle(load_lifecycle_spine(path))
    assert out.at[0, "completion_count"] == 3
    if column == "completion_date":
        assert pd.Timestamp("2020-02-29 12:34") in out.at[0, "completion_dates"]
        assert out.at[0, "median_permit_to_completion_days"] == 30  # 10, 30, 59
    else:
        assert out.at[0, "median_permit_to_completion_days"] == 10  # 1, 10, 30


def test_complete_dates_with_hour_and_meridiem(tmp_path):
    row = _well(
        "42001000010000", permit="2020-03-01 12 PM", completion="2020-03-03 11 AM"
    )
    path = tmp_path / "spine.csv"
    pd.DataFrame([row]).to_csv(path, index=False)

    out = _aggregate_lifecycle(load_lifecycle_spine(path))

    assert out.at[0, "completion_dates"] == (pd.Timestamp("2020-03-03 11:00"),)
    assert out.at[0, "median_permit_to_completion_days"] == 1  # 47 hours


@pytest.mark.parametrize(
    "value",
    [
        "12:34 30s",
        "12:34 30 s",
        "12:34 2020",
        "2020-03 12 PM",
        "2020-03 12 AM",
        "12pm 2020-03",
        "2020-03 12 p. m.",
        "2020-03 12h",
        "2020-03",
    ],
)
@pytest.mark.parametrize("column", ["completion_date", "permit_issued_date"])
def test_text_requires_a_complete_calendar_date(tmp_path, column, value):
    path = tmp_path / "spine.csv"
    _three_wells(column, value).to_csv(path, index=False)
    with pytest.raises(ValueError, match=rf"{column} has 1 unreadable"):
        _aggregate_lifecycle(load_lifecycle_spine(path))


def test_first_last_and_month_end_dates_read_exactly():
    rows = [
        _well("42001000010000", permit="2020-01-01", completion="2020-01-01"),
        _well("42001000020000", permit="2020-01-01", completion="2020-12-31"),
    ]
    out = _aggregate_lifecycle(pd.DataFrame(rows))

    assert out.at[0, "completion_dates"] == (
        pd.Timestamp("2020-01-01"),
        pd.Timestamp("2020-12-31"),
    )
    # 0 and 365 days (2020 is a leap year).
    assert out.at[0, "median_permit_to_completion_days"] == 182.5


def test_fully_missing_date_column_is_not_an_error():
    frame = pd.DataFrame([_well("42001000010000")]).drop(columns=["completion_date"])

    out = _aggregate_lifecycle(frame)

    assert out["completion_count"].tolist() == [0]
    assert out.at[0, "completion_dates"] == ()


def test_metrics_table_refuses_an_unreadable_date():
    inputs = FieldDevelopmentInputs(
        lifecycle=_three_wells("completion_date", "2020-02-30"),
        production=pd.DataFrame(),
        lifecycle_quality={"row_count": 3},
        production_quality={"metric_gaps": []},
        source_gaps=(),
    )

    with pytest.raises(ValueError, match=r"completion_date has 1 unreadable"):
        build_field_development_metrics(inputs)
