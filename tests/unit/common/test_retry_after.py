"""Retry-After parsing, RFC 9110 (2022) section 10.2.3 (refs #431)."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from worldenergydata.common.retry_after import retry_after_seconds

NOW = datetime(2015, 10, 21, 7, 28, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("120", 120.0),
        (" 7 ", 7.0),
        ("0", 0.0),
        (None, 60.0),
        ("Wed, 21 Oct 2015 07:30:00 GMT", 120.0),
        ("Wed, 21 Oct 2015 07:28:00 GMT", 0.0),  # exactly now: on the edge
        ("Wed, 21 Oct 2015 07:27:59 GMT", 0.0),  # past: no wait
        ("Wed, 21 Oct 2015 07:30:00 -0000", 120.0),  # no zone: read as UTC
        ("Wed, 21 Oct 2015 09:30:00 +0200", 120.0),
        ("1.5", 60.0),
        ("-5", 60.0),
        ("+5", 60.0),
        ("nan", 60.0),
        ("", 60.0),
        ("\u0663", 60.0),  # Arabic-Indic digit: not an ASCII DIGIT
        ("Wed, 99 Foo 2015 07:28:00 GMT", 60.0),
    ],
)
def test_value_forms(value, expected):
    assert retry_after_seconds(value, now=NOW) == expected


@pytest.mark.parametrize("default", [0, 0.0, 15, np.int32(15), np.float64(1.5)])
def test_default_accepts_real_numbers(default):
    assert retry_after_seconds(None, default=default) == float(default)


@pytest.mark.parametrize(
    "default, error",
    [
        (True, TypeError),
        (np.bool_(True), TypeError),
        ("60", TypeError),
        (1 + 2j, TypeError),
        (timedelta(seconds=60), TypeError),
        (np.timedelta64(60), TypeError),  # a NumPy integer subclass
        (np.timedelta64(60, "s"), TypeError),
        (np.datetime64("2015-10-21"), TypeError),
        (np.ma.masked, TypeError),
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (-1, ValueError),
    ],
)
def test_default_refuses_other_values(default, error):
    with pytest.raises(error):
        retry_after_seconds("5", default=default)


@pytest.mark.parametrize(
    "value", [120, 1.5, True, np.int32(120), b"120", datetime(2015, 1, 1)]
)
def test_value_refuses_non_text(value):
    with pytest.raises(TypeError):
        retry_after_seconds(value)


@pytest.mark.parametrize(
    "now, error",
    [
        (datetime(2015, 10, 21, 7, 28), ValueError),  # naive
        ("2015-10-21", TypeError),
        (0, TypeError),
    ],
)
def test_now_refuses_naive_or_non_datetime(now, error):
    with pytest.raises(error):
        retry_after_seconds("5", now=now)
