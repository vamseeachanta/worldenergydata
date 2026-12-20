"""
Financial and economic views for well detail dashboard.

Contains economic metrics calculation, NPV, IRR, payback period,
and waterfall chart visualization.
"""

from typing import Any, Dict

import numpy as np

from worldenergydata.common.finance import (
    internal_rate_of_return,
    net_present_value,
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


def discount_basis(annual_rate: float = DEFAULT_ANNUAL_DISCOUNT_RATE) -> str:
    """State the rate and its period beside a result computed on monthly rows."""
    return (
        f"{annual_rate * 100:.1f} % a year, applied to monthly rows as "
        f"{monthly_rate(annual_rate) * 100:.3f} % a month"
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
        self, cash_flows: np.ndarray, discount_rate: float = 0.1
    ) -> float:
        """Calculate Net Present Value at ``discount_rate`` per row.

        The rate must match the row period: for monthly rows pass
        ``monthly_rate(annual_rate)`` (PRO-142).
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

    def calculate_payback_period(self, cash_flows: np.ndarray) -> float:
        """Calculate payback period in periods.

        Returns +inf when the cumulative cash flow never turns positive (the
        former series length read as a payback reached at the last period)
        and NaN when a cash flow is missing (PRO-123).
        """
        flows = np.asarray(cash_flows, dtype=float)
        if not np.all(np.isfinite(flows)):
            return float("nan")
        cumulative = np.cumsum(flows)
        positive_indices = np.where(cumulative > 0)[0]

        if len(positive_indices) == 0:
            return float("inf")  # Never pays back

        payback_index = positive_indices[0]

        # Interpolate for fractional period
        if payback_index > 0:
            prev_cumulative = cumulative[payback_index - 1]
            current_flow = flows[payback_index]
            fraction = -prev_cumulative / current_flow
            return float(payback_index - 1 + fraction)

        return float(payback_index)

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
