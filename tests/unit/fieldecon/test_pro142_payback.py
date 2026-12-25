"""PRO-142 rule 2: payback with no investment is not applicable; a later dip is stated.

Hand calculations (synthetic annual streams):
    [100, 200, 300]: cumulative 100, 300, 600 is never below zero, so there is
        nothing to recover. Main returned (0, 0.0), which reads as an immediate payback.
    [-1000, 5000, -5000]: cumulative -1000, 4000, -1000. The first payback is
        period 1 (1.0 year); the cumulative falls below zero again at period 2.
        Main returned (1, 1.0) and said nothing about period 2.
    [0, -1000, 2000]: cumulative 0, -1000, 1000. The investment is at period 1 and is
        recovered at period 2. Main returned period 0 (cumulative 0 >= 0 before any
        investment).
"""

import numpy as np
import pytest

from worldenergydata.cli.commands.fieldecon import summary_metric_rows
from worldenergydata.fieldecon.core.financial import (
    PaybackNotApplicable,
    calculate_all_metrics,
    calculate_payback_period,
    payback_analysis,
)


def test_no_investment_is_not_applicable_not_zero():
    with pytest.raises(PaybackNotApplicable, match="not applicable"):
        calculate_payback_period(np.array([100.0, 200.0, 300.0]), "annual")
    result = payback_analysis(np.array([100.0, 200.0, 300.0]), "annual")
    assert result.status == "not_applicable"
    assert result.periods is None and result.years is None
    metrics = calculate_all_metrics(np.array([100.0, 200.0, 300.0]), 0.10, "annual")
    assert metrics["payback_years"] is None
    assert metrics["payback_status"] == "not_applicable"
    assert "never below zero" in metrics["payback_note"]


def test_cash_flow_that_turns_negative_again_reports_first_payback_and_dip():
    flows = np.array([-1000.0, 5000.0, -5000.0])
    assert calculate_payback_period(flows, "annual") == (1, 1.0)
    result = payback_analysis(flows, "annual")
    assert (result.status, result.periods, result.years) == ("reached", 1, 1.0)
    assert result.falls_below_zero_again_at == 2
    assert "falls below zero again at period 2" in result.note
    metrics = calculate_all_metrics(flows, 0.10, "annual")
    assert metrics["payback_years"] == 1.0
    assert "falls below zero again at period 2" in metrics["payback_note"]
    rows = dict(summary_metric_rows(metrics))
    assert "falls below zero again" in rows["Payback Period"]


def test_leading_zero_period_is_not_a_payback():
    assert calculate_payback_period(np.array([0.0, -1000.0, 2000.0]), "annual") == (
        2,
        2.0,
    )
