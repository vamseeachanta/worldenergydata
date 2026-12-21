"""PRO-160: SODIR payback without an investment is not applicable, not year 0.

Hand reasoning (no source data):
    [50, 60, 70]: the cumulative cash flow is never below zero; there is
        nothing to recover. Main returned year 0 (an immediate payback).
    [-100, 60, 40, 10]: cumulative -100, -40, 0, 10. The rule of #2523
        (back at zero or above) gives year 2; main (strictly above zero) gave 3.
    [-100, 150, -80]: first payback year 1; the cumulative is -30 in year 2.
"""

import math

import pandas as pd

from worldenergydata.sodir.npv_norway import (
    NorwayNPVCalculator,
    NorwegianFinancialParameters,
)


def calculator():
    return NorwayNPVCalculator(NorwegianFinancialParameters())


def test_no_investment_is_not_applicable():
    payback, status, note = calculator()._payback(pd.Series([50.0, 60.0, 70.0]))
    assert payback is None
    assert status == "not_applicable"
    assert "no investment" in note
    assert calculator()._calculate_payback(pd.Series([50.0, 60.0, 70.0])) is None


def test_back_at_zero_counts_as_payback():
    assert calculator()._calculate_payback(pd.Series([-100.0, 60.0, 40.0, 10.0])) == 2


def test_never_reached_is_inf():
    payback, status, note = calculator()._payback(pd.Series([-100.0, 30.0, 30.0]))
    assert math.isinf(payback) and status == "not_reached"
    assert note == "not reached within 3 years"


def test_falling_below_zero_again_is_noted():
    payback, status, note = calculator()._payback(pd.Series([-100.0, 150.0, -80.0]))
    assert payback == 1 and status == "reached"
    assert "below zero again in year 2" in note
