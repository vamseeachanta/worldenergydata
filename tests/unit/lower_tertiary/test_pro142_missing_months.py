"""PRO-142 rule 3: a month without an operating cash flow is not a zero month.

Hand calculation (synthetic, yearly rate 10 %, CAPEX 100 USD MM, first oil 2024-01):
    Months 2024-01, 2024-02, 2024-03 at t = 0, 1, 2.
    Complete case, cash flow 100, 0, 50 USD MM (the zero is a stated zero):
        PV = 100 + 0 + 50 / 1.10 ** (2/12) = 100 + 49.212 = 149.212 USD MM,
        project NPV = 149.212 - 100 = 49.212 USD MM.
    Missing case, cash flow 100, blank, 50: main filled the blank with 0 and printed the
    same 49.212. The NPV is not evaluated and the result names month 2024-02.
"""

import math

import pandas as pd
import pytest

from worldenergydata.lower_tertiary.npv import summarize_field_financials

ECON = {"financial_metrics": {"discount_rates": {"primary_discount_rate": 0.10}}}
PROFILE = {"first_oil": "2024-01-01", "capex": {"total_mm_usd": 100.0}}
DATES = pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"])


def test_stated_zero_month_is_evaluated():
    monthly = pd.DataFrame({"date": DATES, "operating_cash_flow": [100e6, 0.0, 50e6]})
    summary = summarize_field_financials(monthly, PROFILE, ECON)
    assert summary["NPV Project ($MM)"] == pytest.approx(49.212, abs=1e-3)
    assert summary["NPV Status"] == "evaluated"


def test_missing_month_is_not_evaluated_and_named():
    monthly = pd.DataFrame(
        {"date": DATES, "operating_cash_flow": [100e6, float("nan"), 50e6]}
    )
    summary = summarize_field_financials(monthly, PROFILE, ECON)
    assert math.isnan(summary["NPV Project ($MM)"])
    assert math.isnan(summary["NPV Operations ($MM)"])
    assert math.isnan(summary["PI"])
    assert summary["NPV Status"] == (
        "not evaluated: operating cash flow missing in 1 of 3 months (2024-02)"
    )
