"""Accepted domain of has_calendar_date: a stated year, month and day."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from worldenergydata.common.observation_dates import has_calendar_date


@pytest.mark.parametrize(
    "value",
    [
        "2024-01-07",
        "20240107",
        "1/7/2024",
        "14-Jan-2024",
        "Jan 14, 2024",
        "2024-02-29",
        "2024-01-07T12:00:00Z",
        "2024-01-07 12:00:00-06",
        "2024-01-07T12:00:00-0600",
        "2024-01-07T12:00:00+05:59",
        "2024-01-07T12:00:00+23:59",
        dt.date(2024, 1, 7),
        pd.Timestamp("2024-01-07"),
        np.datetime64("2024-01-07"),
        np.datetime64("2024-01-07T12", "h"),
    ],
)
def test_complete_dates_accepted(value):
    assert has_calendar_date(value)


@pytest.mark.parametrize(
    "value",
    [
        "12:34",
        "1:00 PM",
        "2024-01",
        "Jan-2024",
        "2024",
        "14-Jan",
        "2024-02-30",
        "not a date",
        "Mon, 1 Jan 2024 10:00:00 -0560 (CST)",
        "Mon, 1 Jan 2024 10:00:00 -05:060 (CST)",
        "Mon, 1 Jan 2024 10:00:00 -0600 (CST) -05:60",
        "2024-01-07T12:00:00-05:60",
        "2024-01-07T12:00:00-06+0100",
        "Mon, 1 Jan 2024 10:00:00 +0000 -0600 (CST)",
        "2024-01-07T12:00:00-05:90",
        "2024-01-07T12:00:00+0560",
        "2024-01-07T12:00:00-05:060",
        "2024-01-07T12:00:00+24:00",
        "2024-01-07T12:00:00-5",
        "",
        None,
        float("nan"),
        pd.NaT,
        np.datetime64("NaT"),
        np.datetime64("2024-01"),
        np.datetime64("2024", "Y"),
        np.timedelta64(1, "D"),
        dt.timedelta(days=1),
        True,
        np.bool_(True),
        20240107,
        np.int32(20240107),
        1j,
        np.ma.masked,
    ],
)
def test_incomplete_or_non_dates_refused(value):
    assert not has_calendar_date(value)
