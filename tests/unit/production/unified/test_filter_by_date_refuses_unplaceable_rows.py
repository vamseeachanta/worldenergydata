"""The unified date filter must not drop a row it cannot place (#2511).

With a start or end month set, a row with no year or month failed both
comparisons and left every total without a message; a month of 13 or 0, or
a fractional month, was placed in a period that does not exist.
"""

from __future__ import annotations

import datetime
import decimal

import numpy as np
import pandas as pd
import pytest

from worldenergydata.production.unified.adapters.base import (
    AbstractProductionAdapter,
)

flt = AbstractProductionAdapter._filter_by_date


def _frame(years, months):
    return pd.DataFrame(
        {"year": years, "month": months, "oil_bbl": [10.0] * len(years)}
    )


@pytest.mark.parametrize(
    ("column", "bad"),
    [
        ("year", np.nan),
        ("year", None),
        ("year", pd.NA),
        ("year", pd.NaT),
        ("month", np.nan),
        ("month", None),
        ("month", 13),
        ("month", 0),
        ("month", -1),
        ("month", 1.5),
        ("month", np.float64(2.5)),
        ("year", 2024.5),
        ("month", True),
        ("month", np.bool_(True)),
        ("year", "2024"),
        ("month", "1,2"),
        ("month", complex(1, 0)),
        ("month", datetime.timedelta(days=1)),
        ("year", datetime.date(2024, 1, 1)),
        ("year", np.datetime64("2024-01-01")),
        ("month", np.inf),
        ("month", decimal.Decimal("1.5")),
        ("month", decimal.Decimal("sNaN")),
        ("month", decimal.Decimal("NaN")),
        ("month", np.timedelta64(1, "D")),
        ("year", pd.Timestamp("2024-01-01")),
        ("month", b"1"),
        ("month", np.array(1)),
    ],
)
@pytest.mark.parametrize(("start", "end"), [("2024-01", None), (None, "2024-12")])
def test_unplaceable_row_raises_when_a_bound_is_set(column, bad, start, end):
    years = [2024, 2024, 2024]
    months = [1, 2, 3]
    (years if column == "year" else months)[1] = bad
    frame = _frame(years, months)
    with pytest.raises(ValueError, match=column):
        flt(frame, start, end)


def test_unplaceable_row_count_is_named():
    frame = _frame([2024, np.nan, np.nan, 2024], [1, 2, 3, 4])
    with pytest.raises(ValueError, match="2 row"):
        flt(frame, "2024-01", "2024-12")


def test_no_bound_returns_rows_unchanged():
    frame = _frame([2024, np.nan], [1, 2])
    assert len(flt(frame, None, None)) == 2


@pytest.mark.parametrize(
    "dtype", [np.int8, np.int16, np.int32, np.int64, np.uint16, np.float32, "Int64"]
)
def test_integer_and_integral_float_types_are_placed(dtype):
    frame = _frame([2023, 2024, 2024, 2024], [12, 1, 2, 12])
    frame["year"] = frame["year"].astype(dtype) if dtype != np.int8 else frame["year"]
    frame["month"] = frame["month"].astype(dtype)
    out = flt(frame, "2024-01", "2024-12")
    assert len(out) == 3
    assert list(out["month"].astype(int)) == [1, 2, 12]


def test_whole_month_built_from_decimal_steps_is_placed():
    month = 0.1 * 3 * 10  # 3.0000000000000004
    assert month != 3
    frame = _frame([2024.0, 2024.0], [month, 0.1 * 120])  # 3 and 12
    assert len(flt(frame, "2024-03", "2024-03")) == 1
    assert len(flt(frame, "2024-12", "2024-12")) == 1
    assert len(flt(frame, "2024-04", "2024-11")) == 0


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-01", "2024-01", 1),  # first month alone
        ("2024-12", "2024-12", 1),  # last month alone
        ("2024-02", "2024-02", 1),  # leap February
        ("2024-1", "2024-2", 2),  # one-digit month, as accepted before
        ("2023-12", "2024-01", 2),  # year end
        ("2025-01", None, 1),  # last row alone
        ("2025-02", None, 0),  # after the data
        (None, "2023-11", 0),  # before the data
        ("", "", 14),  # empty text is no bound
    ],
)
def test_bounds_are_inclusive_on_each_edge(start, end, expected):
    frame = _frame([2023] + [2024] * 12 + [2025], [12, *range(1, 13), 1])
    assert len(flt(frame, start, end)) == expected


@pytest.mark.parametrize(
    "bound",
    [
        "2024-13",
        "2024-00",
        "2024",
        "2024-01-01",
        "24-01",
        "2024-1x",
        " 2024-01",
        "２０２４-０１",
        "2024-01\x00",
        202401,
        True,
        np.nan,
        datetime.date(2024, 1, 1),
    ],
)
@pytest.mark.parametrize("side", ["start", "end"])
def test_malformed_bound_raises(bound, side):
    frame = _frame([2024], [1])
    kwargs = {"start": None, "end": None, side: bound}
    with pytest.raises(ValueError, match=side):
        flt(frame, **kwargs)


def test_start_after_end_raises_rather_than_returning_nothing():
    frame = _frame([2024], [6])
    with pytest.raises(ValueError, match="after"):
        flt(frame, "2024-07", "2024-06")


def test_empty_frame_still_checks_bounds():
    with pytest.raises(ValueError, match="start"):
        flt(_frame([], []), "2024-13", None)
