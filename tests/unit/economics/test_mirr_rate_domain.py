"""calculate_mirr refuses a rate it cannot use (#2653).

Accepted: a real number (Python or NumPy) that is finite and greater than -1,
for both the finance and the reinvestment rate. Hand values are in comments.
"""

import datetime
import json
import math

import numpy as np
import pytest

from worldenergydata.economics.dcf import CashFlowSchedule, calculate_mirr


def _schedule(capex, revenue):
    zeros = [0.0] * len(capex)
    return CashFlowSchedule(
        years=list(range(len(capex))),
        capex=capex,
        revenue=revenue,
        opex=zeros,
        carbon_cost=zeros,
    )


# Net flows -100, 60, 60: the only outflow is at t = 0.
ISSUE = _schedule([100.0, 0.0, 0.0], [0.0, 60.0, 60.0])
# Net flows -10, -5, 20: a later outflow, so the finance rate matters.
LATER = _schedule([10.0, 5.0, 0.0], [0.0, 0.0, 20.0])
RATES = ["finance_rate", "reinvestment_rate"]


@pytest.mark.parametrize("name", RATES)
@pytest.mark.parametrize("value", [math.nan, np.float64("nan"), math.inf, -math.inf])
def test_refuses_non_finite_rate(name, value):
    # Before the fix a NaN finance rate on ISSUE gave MIRR 0.1225:
    # (1 + nan) ** 0 = 1, so PV- = 100, FV+ = 60 x 1.1 + 60 = 126, sqrt(1.26) - 1.
    rates = {"finance_rate": 0.1, "reinvestment_rate": 0.1, name: value}
    with pytest.raises(ValueError, match=name):
        calculate_mirr(ISSUE, **rates)


@pytest.mark.parametrize("name", RATES)
@pytest.mark.parametrize("value", [-1, -1.0, -1.5, np.int32(-1), np.float32(-2.0)])
def test_refuses_rate_at_or_below_minus_one(name, value):
    rates = {"finance_rate": 0.1, "reinvestment_rate": 0.1, name: value}
    with pytest.raises(ValueError, match=name):
        calculate_mirr(LATER, **rates)


@pytest.mark.parametrize("name", RATES)
@pytest.mark.parametrize(
    "value",
    [
        True,
        np.True_,
        None,
        "0.1",
        "ten",
        0.1 + 0j,
        datetime.timedelta(days=1),
        datetime.datetime(2026, 1, 1),
        np.ma.masked,
        np.array([0.1]),
    ],
    ids=repr,
)
def test_refuses_non_number_rate(name, value):
    rates = {"finance_rate": 0.1, "reinvestment_rate": 0.1, name: value}
    with pytest.raises(TypeError, match=name):
        calculate_mirr(ISSUE, **rates)


@pytest.mark.parametrize("schedule", [None, [-100.0, 60.0, 60.0]])
def test_refuses_schedule_that_is_not_a_cash_flow_schedule(schedule):
    with pytest.raises(TypeError, match="schedule"):
        calculate_mirr(schedule, 0.1, 0.1)


@pytest.mark.parametrize(
    "schedule, finance, reinvest, expected",
    [
        # PV- = 10, FV+ = 6 + 6 = 12 at 0 %: sqrt(1.2) - 1 = 0.0954451.
        (
            _schedule([10.0, 0.0, 0.0], [0.0, 6.0, 6.0]),
            np.int32(0),
            np.int64(0),
            math.sqrt(1.2) - 1.0,
        ),
        # Just above -1: PV- = 10 + 5 / 0.5 = 20, FV+ = 20, MIRR = 1 ** 0.5 - 1 = 0.
        (LATER, np.float32(-0.5), np.int32(0), 0.0),
    ],
)
def test_accepts_numpy_rates_and_reports_plain_floats(
    schedule, finance, reinvest, expected
):
    result = calculate_mirr(schedule, finance, reinvest)
    assert result.mirr == pytest.approx(expected, abs=1e-12)
    # The rates come back as plain floats, so the result serialises as given.
    assert type(result.finance_rate) is float
    assert type(result.reinvestment_rate) is float
    assert json.loads(json.dumps(result.__dict__))["finance_rate"] == float(finance)
