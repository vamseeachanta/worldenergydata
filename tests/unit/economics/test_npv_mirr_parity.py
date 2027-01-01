"""The repo's NPV, IRR and MIRR implementations give one answer (refs #832).

Several stacks compute the same measure: economics.dcf, fdas.core.financial
(behind fdas.api and the CLI), bsee cash_flow_calculator and
common.finance. Until one is chosen as the standard and callers move to it,
this test pins them to each other and to numpy-financial on the same flows,
so a change to one that the others do not share fails here.

The one known convention difference is kept visible: fdas excel_like_mirr
trims leading and trailing zero periods, the others do not.
"""

import numpy as np
import numpy_financial as npf
import pytest

from worldenergydata.bsee.analysis.financial.cash_flow_calculator import (
    calculate_mirr as bsee_mirr,
)
from worldenergydata.bsee.analysis.financial.cash_flow_calculator import (
    calculate_npv as bsee_npv,
)
from worldenergydata.common.finance import internal_rate_of_return, net_present_value
from worldenergydata.economics.dcf import CashFlowSchedule
from worldenergydata.economics.dcf import calculate_mirr as dcf_mirr
from worldenergydata.economics.dcf import calculate_npv as dcf_npv
from worldenergydata.fdas.api import EconomicsQuery
from worldenergydata.fdas.core.financial import calculate_irr as fdas_irr
from worldenergydata.fdas.core.financial import calculate_npv as fdas_npv
from worldenergydata.fdas.core.financial import excel_like_mirr

# Streams without leading or trailing zero periods, so trimming changes nothing.
FLOWS = {
    "conventional": [-1000.0, 100.0, 200.0, 300.0, 400.0, 500.0],
    "two_outlays_and_abandonment": [-500.0, -500.0, 400.0, 400.0, 400.0, -100.0],
    "single_payoff": [-1000.0, 0.0, 0.0, 1500.0],
}
FINANCE, REINVEST = 0.10, 0.12


def _schedule(flows):
    n = len(flows)
    return CashFlowSchedule(
        years=list(range(n)),
        revenue=[max(f, 0.0) for f in flows],
        capex=[max(-f, 0.0) for f in flows],
        opex=[0.0] * n,
        carbon_cost=[0.0] * n,
    )


@pytest.mark.parametrize("name", sorted(FLOWS))
def test_npv_agrees_across_implementations(name):
    flows = np.array(FLOWS[name])
    expected = npf.npv(FINANCE, flows)
    assert dcf_npv(_schedule(FLOWS[name]), FINANCE).npv == pytest.approx(expected)
    assert fdas_npv(flows, FINANCE, period="annual") == pytest.approx(expected)
    assert EconomicsQuery.npv(flows, FINANCE, period="annual") == pytest.approx(
        expected
    )
    assert bsee_npv(flows, FINANCE) == pytest.approx(expected)
    assert net_present_value(flows, FINANCE) == pytest.approx(expected)


def test_monthly_npv_uses_the_compounded_monthly_rate():
    flows = np.array(FLOWS["conventional"])
    monthly = 1.10 ** (1 / 12) - 1
    expected = npf.npv(monthly, flows)
    assert fdas_npv(flows, 0.10, period="monthly") == pytest.approx(expected)
    assert bsee_npv(flows, monthly) == pytest.approx(expected)


@pytest.mark.parametrize("name", sorted(FLOWS))
def test_mirr_agrees_across_implementations(name):
    flows = np.array(FLOWS[name])
    expected = npf.mirr(flows, FINANCE, REINVEST)
    assert dcf_mirr(_schedule(FLOWS[name]), FINANCE, REINVEST).mirr == pytest.approx(
        expected
    )
    assert bsee_mirr(flows, FINANCE, REINVEST) == pytest.approx(expected)
    period_mirr, annual_mirr = excel_like_mirr(
        flows, FINANCE, REINVEST, period="annual"
    )
    assert period_mirr == pytest.approx(expected)
    assert annual_mirr == pytest.approx(expected)


def test_annual_mirr_keeps_zero_years_and_monthly_mirr_trims_them():
    # Since #2950 annual cashflows define the whole horizon, as in Excel and
    # numpy-financial. Monthly streams keep the older trimming of zero padding.
    padded = np.array([0.0, 0.0, -1000.0, 300.0, 300.0, 300.0, 300.0, 0.0])
    trimmed = padded[2:7]
    untrimmed = npf.mirr(padded, FINANCE, REINVEST)
    assert bsee_mirr(padded, FINANCE, REINVEST) == pytest.approx(untrimmed)
    assert dcf_mirr(_schedule(list(padded)), FINANCE, REINVEST).mirr == (
        pytest.approx(untrimmed)
    )
    annual, _ = excel_like_mirr(padded, FINANCE, REINVEST, period="annual")
    assert annual == pytest.approx(untrimmed)

    finance, reinvest = ((1 + rate) ** (1 / 12) - 1 for rate in (FINANCE, REINVEST))
    monthly, _ = excel_like_mirr(padded, FINANCE, REINVEST, period="monthly")
    assert monthly == pytest.approx(npf.mirr(trimmed, finance, reinvest))
    assert monthly != pytest.approx(npf.mirr(padded, finance, reinvest))


@pytest.mark.parametrize("name", ["conventional", "single_payoff"])
def test_irr_agrees_across_implementations(name):
    flows = np.array(FLOWS[name])
    expected = npf.irr(flows)
    assert internal_rate_of_return(flows) == pytest.approx(expected)
    period_irr, annual_irr = fdas_irr(flows, period="annual")
    assert period_irr == pytest.approx(expected)
    assert annual_irr == pytest.approx(expected)
    assert EconomicsQuery.irr(flows, period="annual")[0] == pytest.approx(expected)
