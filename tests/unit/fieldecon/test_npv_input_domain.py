"""calculate_npv refuses a rate of -1 and non-numeric inputs (#2651).

At -1.0 the discount factor 1 / (1 + r)**t has no value. On main the rate
check let -1.0 through and common.finance raised a plain ValueError, which is
not the documented FinancialCalculationError.
"""

import datetime
import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.fieldecon.api import EconomicsQuery
from worldenergydata.fieldecon.core.financial import (
    FinancialCalculationError,
    calculate_npv,
    calculate_payback_period,
    calculate_trimmed_npv,
    excel_like_mirr,
)

CF = np.array([-1000.0, 300.0, 400.0, 500.0])


@pytest.mark.parametrize("period", ["annual", "monthly"])
@pytest.mark.parametrize("rate", [-1.0, -1, np.int32(-1), np.float32(-1.0), -1.5])
def test_rate_at_or_below_minus_one_is_refused(rate, period):
    # Monthly: (1 + -1) ** (1 / 12) - 1 is also -1.
    with pytest.raises(FinancialCalculationError, match="greater than -1.0"):
        calculate_npv(CF, rate, period)


def test_issue_reproduction_through_the_query_api():
    with pytest.raises(FinancialCalculationError):
        EconomicsQuery.npv([-1000.0, 300.0, 400.0, 500.0], -1.0, period="annual")


def test_rate_just_above_minus_one_is_accepted():
    # r = -0.5: 1 / 0.5**t = 2**t, so -1000 + 600 + 1600 + 4000 = 5200.
    assert calculate_npv(CF, -0.5, "annual") == pytest.approx(5200.0)


@pytest.mark.parametrize(
    "rate",
    [
        True,
        np.True_,
        None,
        "0.1",
        "ten percent",
        0.1 + 0j,
        datetime.timedelta(days=1),
        datetime.datetime(2020, 1, 1),
        np.ma.masked,
        math.nan,
        math.inf,
    ],
    ids=repr,
)
def test_non_numeric_rate_is_refused(rate):
    # On main True was taken as a 100 % rate (NPV -687.5) and None, text,
    # complex and date values raised TypeError.
    with pytest.raises(FinancialCalculationError, match="Invalid discount rate"):
        calculate_npv(CF, rate, "annual")


@pytest.mark.parametrize("rate", [np.int32(0), np.int64(0), 0])
def test_numpy_integer_rate_is_accepted(rate):
    # At a zero rate the NPV is the plain sum: -1000 + 300 + 400 + 500 = 200.
    assert calculate_npv(CF, rate, "annual") == pytest.approx(200.0)


BAD_CASHFLOWS = {
    "bool_array": np.array([True, False, True]),
    "bool_in_list": [-100, True, 110],
    "masked_entry": np.ma.array([-100.0, 50.0, 60.0], mask=[0, 1, 0]),
    "numeric_text": ["-100", "110"],
    "malformed_text": ["x", "110"],
    "complex_array": np.array([-100 + 0j, 110 + 0j]),
    "complex_in_list": [-100 + 1j, 110.0],
    "timedelta_array": np.array([1, 2], dtype="m8[D]"),
    "datetime_in_list": [datetime.datetime(2020, 1, 1), 110.0],
}

SHARED_CHECK = {
    "npv": lambda cf: calculate_npv(cf, 0.10, period="annual"),
    "trimmed_npv": lambda cf: calculate_trimmed_npv(cf, 0.10, period="annual"),
    "mirr": lambda cf: excel_like_mirr(cf, 0.10, period="annual"),
    "payback": lambda cf: calculate_payback_period(cf, period="annual"),
}


@pytest.mark.parametrize("function", SHARED_CHECK.values(), ids=SHARED_CHECK.keys())
@pytest.mark.parametrize("cashflows", BAD_CASHFLOWS.values(), ids=BAD_CASHFLOWS.keys())
def test_non_numeric_cashflow_is_refused(cashflows, function):
    # On main booleans, masked entries, numeric text, complex and timedelta
    # values were converted to floats without a word.
    with pytest.raises(FinancialCalculationError, match=r"cashflows"):
        function(cashflows)


@pytest.mark.parametrize("function", SHARED_CHECK.values(), ids=SHARED_CHECK.keys())
@pytest.mark.parametrize(
    "cashflows",
    [[-100.0, None, 110.0], pd.Series([math.nan, math.nan])],
    ids=["none_entry", "all_missing_column"],
)
def test_missing_cashflow_is_still_refused(cashflows, function):
    # Guard: main already refused these; the stricter check must keep doing so.
    with pytest.raises(FinancialCalculationError, match=r"cashflows\[\d\]"):
        function(cashflows)


def test_two_dimensional_row_is_refused_as_documented():
    # On main common.finance raised a plain ValueError for a (1, n) array.
    with pytest.raises(FinancialCalculationError, match="single cash-flow stream"):
        calculate_npv(np.array([[-100.0, 110.0]]), 0.10, "annual")


@pytest.mark.parametrize(
    "cashflows",
    [
        np.array([-100, 110], dtype=np.int32),
        [-100, 110],
        pd.Series([-100.0, 110.0]),
        np.ma.array([-100.0, 110.0], mask=[0, 0]),
        np.array([-100.0, 110.0], dtype=object),
    ],
    ids=["int32", "int_list", "series", "unmasked", "object_floats"],
)
def test_real_number_cashflows_are_accepted(cashflows):
    # -100 + 110 / 1.1 = 0.
    assert calculate_npv(cashflows, 0.10, "annual") == pytest.approx(0.0)
