"""Input-sweep corrections (PRO-74, worldenergydata #2500): fieldecon cashflows.

The Excel-style trimming tested abs(cf) > 1e-6, which is false for NaN, so a
missing month at either end was trimmed away like a zero month.
"""

import math

import numpy as np
import pytest

from worldenergydata.fieldecon.core.financial import (
    FinancialCalculationError,
    calculate_npv,
    calculate_payback_period,
    calculate_trimmed_npv,
    excel_like_mirr,
    validate_cashflow_stream,
)


def test_trimmed_npv_hand_case():
    # Trimmed to [-100, 110]; at 10 % a year: -100 + 110 / 1.1 = 0.
    cf = np.array([0.0, -100.0, 110.0, 0.0])
    assert calculate_trimmed_npv(cf, 0.10, period="annual") == pytest.approx(0.0)


@pytest.mark.parametrize(
    "function",
    [
        lambda cf: calculate_trimmed_npv(cf, 0.10, period="annual"),
        lambda cf: calculate_npv(cf, 0.10, period="annual"),
        lambda cf: excel_like_mirr(cf, 0.10, period="annual"),
        lambda cf: calculate_payback_period(cf, period="annual"),
    ],
    ids=["trimmed_npv", "npv", "mirr", "payback"],
)
def test_refuses_missing_cashflow(function):
    # On main the trimmed NPV of [0, -100, 110, NaN] was 0.0 and the payback
    # of [NaN, -100, 110] was 3 periods (never), not an error.
    cf = np.array([0.0, -100.0, 110.0, math.nan])
    with pytest.raises(FinancialCalculationError, match=r"cashflows\[3\]"):
        function(cf)


def test_payback_hand_case():
    # Cumulative -100, -50, 10: first non-negative at period 2.
    assert calculate_payback_period(np.array([-100.0, 50.0, 60.0]), "annual") == (
        2,
        2.0,
    )


def test_validation_counts_missing_entry():
    # A trailing NaN is an entry, not a zero: last index 2, one missing value.
    # On main last_nonzero_index was 1 and the missing value was not reported.
    info = validate_cashflow_stream(np.array([-100.0, 50.0, math.nan]))
    assert info["missing_count"] == 1
    assert info["first_nonzero_index"] == 0
    assert info["last_nonzero_index"] == 2
    assert math.isnan(info["sum"])
