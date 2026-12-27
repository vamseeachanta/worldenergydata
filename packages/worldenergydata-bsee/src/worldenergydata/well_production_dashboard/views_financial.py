"""
Financial and economic views for well detail dashboard.

Contains economic metrics calculation, NPV, IRR, payback period,
and waterfall chart visualization.
"""

from typing import Any, Dict

import numpy as np
import pandas as pd

from worldenergydata.common.finance import (
    PAYBACK_NOT_APPLICABLE,
    internal_rate_of_return,
    net_present_value,
    payback_point,
)

from .views_utils import PLOTLY_AVAILABLE

# Dashboard rows are calendar months (BSEE OGOR-A reports production by month).
MONTHS_PER_YEAR = 12
# The dashboards' discount rate is 10 % a year; it was applied per row (PRO-142).
DEFAULT_ANNUAL_DISCOUNT_RATE = 0.10


def monthly_rate(annual_rate: float) -> float:
    """Monthly rate equivalent to a yearly rate: (1 + r) ** (1 / 12) - 1.

    Twelve monthly discount factors compound to one yearly factor, so a flow
    twelve rows after time zero is discounted by exactly (1 + r) (PRO-142).
    """
    return (1.0 + annual_rate) ** (1.0 / MONTHS_PER_YEAR) - 1.0


def discount_basis(
    annual_rate: float = DEFAULT_ANNUAL_DISCOUNT_RATE, period: str = "month"
) -> str:
    """State the rate and its period beside a result computed on rows of ``period``."""
    if period == "year":
        return f"{annual_rate * 100:.1f} % a year, applied to yearly rows"
    rate = period_rate(annual_rate, period)
    return (
        f"{annual_rate * 100:.1f} % a year, applied to {ROW_ADJECTIVE[period]} rows as "
        f"{rate * 100:.3f} % a {period}"
    )


#: Rows a year for each row period the dashboards accept (PRO-160).
ROWS_PER_YEAR = {"month": MONTHS_PER_YEAR, "quarter": 4, "year": 1}
ROW_ADJECTIVE = {"month": "monthly", "quarter": "quarterly", "year": "yearly"}
_PERIOD_BY_MONTHS = {1: "month", 3: "quarter", 12: "year"}


def period_rate(annual_rate: float, period: str) -> float:
    """Rate a row of ``period`` equivalent to a yearly rate: (1 + r) ** (1 / n) - 1."""
    return (1.0 + annual_rate) ** (1.0 / ROWS_PER_YEAR[period]) - 1.0


def row_period(dates) -> str:
    """Period of dated rows: ``"month"``, ``"quarter"`` or ``"year"``.

    The period is taken from the calendar months between consecutive dates.
    A table whose rows are not all one period apart (mixed periods, a gap, a
    repeated date or an unreadable date) is refused with ``ValueError``: its
    flows cannot be discounted or counted as months (PRO-160).
    """
    parsed = pd.to_datetime(pd.Series(list(dates)), errors="coerce")
    if parsed.isna().any():
        raise ValueError(
            f"row period: {int(parsed.isna().sum())} of {len(parsed)} dates are missing "
            "or unreadable; the period of the rows is not established"
        )
    ordered = parsed.sort_values().reset_index(drop=True)
    if len(ordered) < 2:
        raise ValueError(
            "row period: one dated row gives no period; supply two or more"
        )
    months = ordered.dt.year * 12 + ordered.dt.month
    steps = months.diff().iloc[1:].astype(int)
    found = sorted(set(steps))
    if len(found) == 1 and found[0] in _PERIOD_BY_MONTHS:
        return _PERIOD_BY_MONTHS[found[0]]
    counts = ", ".join(
        f"{step} month(s) x {int((steps == step).sum())}" for step in found
    )
    raise ValueError(
        f"row period: the rows are not one period apart (steps between dates: {counts}); "
        "mixed periods, gaps and repeated dates are refused"
    )


# Import plotly components if available
if PLOTLY_AVAILABLE:
    import plotly.graph_objects as go


class EconomicMetricsCalculator:
    """Calculates economic metrics for wells."""

    def calculate_revenue(
        self,
        oil_production: np.ndarray,
        oil_price: np.ndarray,
        gas_production: np.ndarray,
        gas_price: np.ndarray,
    ) -> np.ndarray:
        """Calculate revenue in $ from oil (bbl, $/bbl) and gas (mcf, $/mcf)."""
        oil_revenue = oil_production * oil_price
        gas_revenue = gas_production * gas_price
        return oil_revenue + gas_revenue

    def calculate_npv(
        self,
        cash_flows: np.ndarray,
        discount_rate: float = monthly_rate(DEFAULT_ANNUAL_DISCOUNT_RATE),
    ) -> float:
        """Calculate Net Present Value at ``discount_rate`` per row.

        The default assumes monthly rows at 10% annually. Explicit rates
        must match the row period (PRO-142).
        """
        return net_present_value(cash_flows, discount_rate)

    def calculate_irr(self, cash_flows: np.ndarray) -> float:
        """Calculate Internal Rate of Return; NaN when there is no unique one.

        NaN is the documented "does not exist" sentinel; the former 0.0 read
        as a 0 % return (PRO-123). A missing (NaN) cash flow also gives NaN.
        """
        flows = np.asarray(cash_flows, dtype=float)
        if not np.all(np.isfinite(flows)):
            return float("nan")
        try:
            return internal_rate_of_return(flows)
        except (ValueError, np.linalg.LinAlgError):
            return float("nan")

    def calculate_payback_period(self, cash_flows: np.ndarray) -> float | None:
        """Calculate payback period in periods.

        The payback is where the cumulative cash flow, having been below zero,
        is back at zero or above (the rule of PRO-142, #2523), interpolated
        within that period. Returns +inf when it is never reached (the former
        series length read as a payback reached at the last period), NaN when
        a cash flow is missing (PRO-123) and ``None`` when the cumulative is
        never below zero: nothing to pay back, so not applicable (main returned
        0). :meth:`payback_status` gives the status and note (PRO-160).
        """
        flows = np.asarray(cash_flows, dtype=float)
        if not np.all(np.isfinite(flows)):
            return float("nan")
        status, position, _again = payback_point(flows)
        if status == PAYBACK_NOT_APPLICABLE:
            return None
        if position is None:
            return float("inf")  # Never pays back

        # Interpolate within the period; the cumulative before it is below zero.
        prev_cumulative = float(np.sum(flows[:position]))
        return float(position - 1 + (-prev_cumulative / flows[position]))

    def payback_status(
        self, cash_flows: np.ndarray, unit: str = "periods"
    ) -> tuple[str, str]:
        """(status, note) of the payback: reached, not_reached or not_applicable."""
        flows = np.asarray(cash_flows, dtype=float)
        if not np.all(np.isfinite(flows)):
            return "not_evaluated", "not evaluated: a cash flow is missing"
        status, position, again = payback_point(flows)
        if status == PAYBACK_NOT_APPLICABLE:
            return status, (
                "not applicable: the cumulative cash flow is never below zero "
                "(no investment to recover)"
            )
        if position is None:
            return status, f"not reached within {len(flows)} {unit}"
        if again is not None:
            return status, (
                f"the cumulative cash flow falls below zero again after the first "
                f"payback, at {unit} index {again}"
            )
        return status, "reached"

    def create_waterfall_chart(
        self, revenue: float, opex: float, capex: float, taxes: float, well_name: str
    ) -> Dict[str, Any]:
        """Create economic waterfall chart."""
        if not PLOTLY_AVAILABLE:
            return {"type": "waterfall", "error": "Plotly not available"}

        fig = go.Figure()

        # Calculate net income
        net_income = revenue - opex - capex - taxes

        fig.add_trace(
            go.Waterfall(
                name="Economic Waterfall",
                orientation="v",
                measure=["absolute", "relative", "relative", "relative", "total"],
                x=["Revenue", "OPEX", "CAPEX", "Taxes", "Net Income"],
                y=[revenue, -opex, -capex, -taxes, net_income],
                text=[
                    f"${revenue:,.0f}",
                    f"-${opex:,.0f}",
                    f"-${capex:,.0f}",
                    f"-${taxes:,.0f}",
                    f"${net_income:,.0f}",
                ],
                textposition="outside",
                connector={"line": {"color": "rgb(63, 63, 63)"}},
                increasing={"marker": {"color": "green"}},
                decreasing={"marker": {"color": "red"}},
                totals={"marker": {"color": "blue"}},
            )
        )

        fig.update_layout(
            title=f"{well_name} Economic Waterfall",
            yaxis_title="Value ($)",
            template="plotly_white",
            height=500,
            showlegend=False,
        )

        return {
            "type": "waterfall",
            "data": {
                "categories": ["Revenue", "OPEX", "CAPEX", "Taxes", "Net Income"],
                "values": [revenue, -opex, -capex, -taxes, net_income],
            },
            "figure": fig,
        }


# Export all public names
__all__ = ["EconomicMetricsCalculator"]
