"""PRO-142 rule 3: a development without an NPV is not added to the total as 0.

Hand calculation (synthetic). NPVs are added at one valuation month, so
each carries the first month of its cash flow (r5.5).
    A: NPV 100, oil 10 bbl, revenue 50, CAPEX 20.  B: failed ("error"), no metrics.
    Main: total NPV = 100 + 0 = 100 "across 2 developments", total oil 10.
    The totals are not evaluated and name development B.
"""

from types import SimpleNamespace

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.analyzer import FinancialAnalyzer


def _summary(results):
    return FinancialAnalyzer._calculate_summary_metrics(None, results)


def test_total_with_a_failed_development_is_not_evaluated():
    summary = _summary(
        {
            "A": {
                "metrics": {
                    "npv": 100.0,
                    "total_oil_bbls": 10.0,
                    "total_revenue": 50.0,
                    "total_capex": 20.0,
                }
            },
            "B": {"error": "no production"},
        }
    )
    assert summary["total_npv"] is None
    assert summary["average_npv"] is None
    assert summary["total_oil_bbls"] is None
    assert summary["not_evaluated"]["total_npv"] == ["B"]


def _from(month):
    """A cash flow starting in the month, which dates the NPV (r5.5)."""
    return pd.DataFrame(index=pd.DatetimeIndex([month], name="YearMonth"))


def test_complete_totals_are_sums():
    # A: 100 + B: -40 = 60; average 60 / 2 = 30. Both NPVs are at January.
    summary = _summary(
        {
            "A": {
                "cash_flow": _from("2024-01-01"),
                "metrics": {
                    "npv": 100.0,
                    "total_oil_bbls": 10.0,
                    "total_revenue": 50.0,
                    "total_capex": 20.0,
                },
            },
            "B": {
                "cash_flow": _from("2024-01-01"),
                "metrics": {
                    "npv": -40.0,
                    "total_oil_bbls": 0.0,
                    "total_revenue": 0.0,
                    "total_capex": 40.0,
                },
            },
        }
    )
    assert summary["total_npv"] == 60.0
    assert summary["average_npv"] == 30.0
    assert summary["not_evaluated"] == {}


def test_npvs_of_different_months_are_added_at_the_earliest(monkeypatch):
    # B's 110 at February is 110 / 1.1 ** (1 / 12) = 109.1298 at January;
    # with A's 100 the total is 209.1298, not 210.
    analyzer = FinancialAnalyzer.__new__(FinancialAnalyzer)
    params = SimpleNamespace(get_monthly_discount_rate=lambda: 1.1 ** (1 / 12) - 1)
    analyzer.cash_flow_calculator = SimpleNamespace(params=params)
    summary = FinancialAnalyzer._calculate_summary_metrics(
        analyzer,
        {
            "A": {"cash_flow": _from("2024-01-01"), "metrics": {"npv": 100.0}},
            "B": {"cash_flow": _from("2024-02-01"), "metrics": {"npv": 110.0}},
        },
    )
    assert summary["npv_valuation_month"] == pd.Timestamp("2024-01-01")
    assert summary["total_npv"] == pytest.approx(100 + 110 / 1.1 ** (1 / 12))
    assert summary["total_npv"] == pytest.approx(209.1298, abs=1e-4)
