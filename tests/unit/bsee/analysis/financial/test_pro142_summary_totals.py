"""PRO-142 rule 3: a development without an NPV is not added to the total as 0.

Hand calculation (synthetic):
    A: NPV 100, oil 10 bbl, revenue 50, CAPEX 20.  B: failed ("error"), no metrics.
    Main: total NPV = 100 + 0 = 100 "across 2 developments", total oil 10.
    The totals are not evaluated and name development B.
"""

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


def test_complete_totals_are_sums():
    # A: 100 + B: -40 = 60; average 60 / 2 = 30.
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
            "B": {
                "metrics": {
                    "npv": -40.0,
                    "total_oil_bbls": 0.0,
                    "total_revenue": 0.0,
                    "total_capex": 40.0,
                }
            },
        }
    )
    assert summary["total_npv"] == 60.0
    assert summary["average_npv"] == 30.0
    assert summary["not_evaluated"] == {}
