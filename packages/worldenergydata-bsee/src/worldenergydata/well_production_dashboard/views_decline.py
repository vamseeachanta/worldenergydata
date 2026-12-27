"""
Decline curve analysis views for well detail dashboard.

Contains decline curve fitting, forecasting, EUR calculation,
and type curve visualization.
"""

from datetime import datetime
from typing import Any, Dict

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.stats import linregress

from worldenergydata.common.decline import exponential_rate, hyperbolic_rate

from .views_utils import PLOTLY_AVAILABLE

# Import plotly components if available
if PLOTLY_AVAILABLE:
    import plotly.graph_objects as go


def _months(dates) -> np.ndarray:
    """Elapsed months from the first row, from dates or numeric months.

    Accepted: calendar dates (``datetime``, ``date``, ``pd.Timestamp``,
    ``np.datetime64``, with or without time zone) at most one per calendar
    month and in order, or finite real elapsed months (NumPy integer types
    included). Dates count calendar months, so a missing month is a gap of
    two: January to July 2025 is month 6, not row 5. Refused with
    ``ValueError``: missing entries (None, NaN, NaT, masked), booleans,
    timedeltas, complex numbers, times without a date, text, two rows in one
    month and dates out of order.
    """
    if np.ma.isMaskedArray(dates) and np.ma.is_masked(dates):
        raise ValueError("Decline dates have masked entries")
    values = pd.Index(np.ma.getdata(dates) if np.ma.isMaskedArray(dates) else dates)
    kind = values.inferred_type
    if kind in ("datetime64", "datetime", "date"):
        if values.hasnans:
            raise ValueError("Decline dates have missing entries")
        stamps = pd.DatetimeIndex(pd.to_datetime(values))
        calendar = np.asarray(stamps.year * 12 + stamps.month)
        if np.any(np.diff(calendar) <= 0):
            raise ValueError("Decline dates need one row a month, in order")
        return (calendar - calendar[:1]).astype(float)
    if kind in ("integer", "floating", "mixed-integer-float") or len(values) == 0:
        months = values.to_numpy(dtype=float)
        if not np.all(np.isfinite(months)):
            raise ValueError("Decline months must be finite")
        return months
    raise ValueError(f"Decline time must be dates or elapsed months, got {kind}")


class DeclineCurveAnalyzer:
    """Analyzes production decline curves."""

    def fit_exponential_decline(
        self, production: np.ndarray, dates: np.ndarray
    ) -> Dict[str, float]:
        """Fit exponential decline curve to production data."""
        time = _months(dates)

        # Remove zeros and negative values
        mask = production > 0
        time_clean = time[mask]
        production_clean = production[mask]

        if len(production_clean) < 2:
            return {"initial_production": 0, "decline_rate": 0, "r_squared": 0}

        # Linearize: ln(q) = ln(qi) - D*t
        log_production = np.log(production_clean)

        # Perform linear regression
        slope, intercept, r_value, _, _ = linregress(time_clean, log_production)

        initial_production = np.exp(intercept)
        decline_rate = -slope * 12  # Convert to annual rate

        return {
            "initial_production": initial_production,
            "decline_rate": decline_rate,
            "r_squared": r_value**2,
            "last_month": float(time.max()),
        }

    def fit_hyperbolic_decline(
        self, production: np.ndarray, dates: np.ndarray
    ) -> Dict[str, float]:
        """Fit hyperbolic decline curve to production data."""
        time = _months(dates)
        mask = production > 0
        t, rates = time[mask], production[mask]
        if len(np.unique(t)) < 3 or np.ptp(rates) == 0:
            raise ValueError(
                "Hyperbolic fit needs varying rates at three distinct times"
            )

        (qi, monthly_decline, b), _ = curve_fit(
            hyperbolic_rate,
            t,
            rates,
            p0=(rates.max(), 0.1, 0.5),
            bounds=(0, np.inf),
            x_scale="jac",
        )
        residuals = rates - hyperbolic_rate(t, qi, monthly_decline, b)
        return {
            "initial_production": qi,
            "decline_rate": monthly_decline * 12,
            "b_factor": b,
            "r_squared": 1 - np.sum(residuals**2) / np.sum((rates - rates.mean()) ** 2),
            "last_month": float(time.max()),
        }

    def calculate_fitted_values(
        self, params: Dict[str, float], periods: int
    ) -> np.ndarray:
        """Calculate fitted values from decline parameters."""
        qi = params["initial_production"]
        D = params["decline_rate"] / 12  # Convert to monthly

        time = np.arange(periods)
        fitted = exponential_rate(time, qi, D)

        return fitted

    def forecast_production(
        self,
        params: Dict[str, float],
        periods: int = 12,
        decline_type: str = "exponential",
    ) -> np.ndarray:
        """Forecast future production."""
        qi = params["initial_production"]
        D = params["decline_rate"] / 12  # Convert to monthly

        future_time = params.get("last_month", 0) + np.arange(1, periods + 1)
        if decline_type == "exponential":
            return exponential_rate(future_time, qi, D)
        return hyperbolic_rate(future_time, qi, D, params.get("b_factor", 0.5))

    def calculate_eur(
        self,
        params: Dict[str, float],
        economic_limit: float = 100,
        decline_type: str = "exponential",
    ) -> float:
        """Calculate Estimated Ultimate Recovery.

        ``initial_production`` and ``economic_limit`` are monthly volumes and
        ``decline_rate`` is per year, as in ``calculate_fitted_values``; the EUR
        is the Arps rate integral from qi down to the limit, in the same volume
        unit. Before PRO-97 a per-day rate was mixed with monthly time and
        multiplied by 365 (EUR 365**2/12 times too large), and a qi below the
        limit or b >= 1 gave a negative EUR.
        """
        qi = float(params["initial_production"])
        D = float(params["decline_rate"]) / 12  # per month
        q_lim = float(economic_limit)
        if not (D > 0) or q_lim < 0:
            raise ValueError(
                "decline_rate must be positive and economic_limit nonnegative"
            )
        if qi <= q_lim:
            return 0.0
        b = 0.0 if decline_type == "exponential" else float(params.get("b_factor", 0.5))
        if b == 0:
            return (qi - q_lim) / D
        if b == 1:
            if q_lim == 0:
                raise ValueError(
                    "harmonic decline has no finite EUR without an economic limit"
                )
            return qi / D * np.log(qi / q_lim)
        if b > 1 and q_lim == 0:
            raise ValueError("b > 1 has no finite EUR without an economic limit")
        return qi**b / ((1 - b) * D) * (qi ** (1 - b) - q_lim ** (1 - b))

    def create_decline_curve_chart(
        self, production: np.ndarray, dates: np.ndarray, well_name: str
    ) -> Dict[str, Any]:
        """Create decline curve analysis chart."""
        if not PLOTLY_AVAILABLE:
            return {"type": "decline_curve", "error": "Plotly not available"}

        # Fit decline curve
        params = self.fit_exponential_decline(production, dates)
        # Fitted values sit at the elapsed months of the dated rows.
        fitted_values = exponential_rate(
            _months(dates), params["initial_production"], params["decline_rate"] / 12
        )
        forecast = self.forecast_production(params, periods=12)

        fig = go.Figure()

        # Add actual production
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=production,
                name="Actual Production",
                mode="markers",
                marker=dict(color="blue", size=6),
                hovertemplate="Actual: %{y:,.0f}<extra></extra>",
            )
        )

        # Add fitted curve
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=fitted_values,
                name="Fitted Decline Curve",
                mode="lines",
                line=dict(color="red", width=2),
                hovertemplate="Fitted: %{y:,.0f}<extra></extra>",
            )
        )

        # Add forecast
        # Handle different date types properly
        if isinstance(dates[0], (pd.Timestamp, datetime)):
            last_date = dates[-1]
        elif hasattr(dates, "dtype") and pd.api.types.is_datetime64_any_dtype(
            dates.dtype
        ):
            last_date = pd.Timestamp(dates[-1])
        else:
            # If dates are numeric, create synthetic forecast dates
            last_date = pd.Timestamp("2023-01-01")

        forecast_dates = pd.date_range(
            start=last_date + pd.DateOffset(months=1),
            periods=12,
            freq="ME",  # Use 'ME' instead of deprecated 'M'
        )
        fig.add_trace(
            go.Scatter(
                x=forecast_dates,
                y=forecast,
                name="Forecast",
                mode="lines",
                line=dict(color="green", width=2, dash="dash"),
                hovertemplate="Forecast: %{y:,.0f}<extra></extra>",
            )
        )

        fig.update_layout(
            title=f"{well_name} Decline Curve Analysis",
            xaxis_title="Date",
            yaxis_title="Production Rate (bbl/d)",
            hovermode="x unified",
            template="plotly_white",
            height=500,
        )

        # Add decline rate annotation
        fig.add_annotation(
            text=f"Decline Rate: {params['decline_rate']*100:.1f}%/year<br>"
            f"R-squared: {params['r_squared']:.3f}",
            xref="paper",
            yref="paper",
            x=0.02,
            y=0.98,
            showarrow=False,
            bgcolor="rgba(255, 255, 255, 0.8)",
            bordercolor="black",
            borderwidth=1,
        )

        return {
            "type": "decline_curve",
            "data": {
                "actual_production": production.tolist(),
                "fitted_curve": fitted_values.tolist(),
                "forecast": forecast.tolist(),
            },
            "parameters": params,
            "figure": fig,
        }

    def create_type_curve(
        self, production: np.ndarray, dates: np.ndarray, well_name: str
    ) -> Dict[str, Any]:
        """Create type curve visualization."""
        if not PLOTLY_AVAILABLE:
            return {"type": "type_curve", "error": "Plotly not available"}

        # Normalize production to initial rate
        initial_rate = (
            production[0] if production[0] > 0 else production[production > 0][0]
        )
        normalized_production = production / initial_rate

        # Fit decline curve to normalized data
        params = self.fit_exponential_decline(normalized_production, dates)
        fitted_values = self.calculate_fitted_values(params, len(production))

        fig = go.Figure()

        # Add normalized actual data
        fig.add_trace(
            go.Scatter(
                x=np.arange(len(production)),
                y=normalized_production,
                name="Actual (Normalized)",
                mode="markers",
                marker=dict(color="blue", size=6),
            )
        )

        # Add fitted type curve
        fig.add_trace(
            go.Scatter(
                x=np.arange(len(fitted_values)),
                y=fitted_values,
                name="Type Curve",
                mode="lines",
                line=dict(color="red", width=2),
            )
        )

        fig.update_layout(
            title=f"{well_name} Type Curve",
            xaxis_title="Time (months)",
            yaxis_title="Normalized Production",
            yaxis_type="log",
            template="plotly_white",
            height=500,
        )

        return {
            "type": "type_curve",
            "data": {
                "actual_data": normalized_production.tolist(),
                "fitted_curve": fitted_values.tolist(),
            },
            "figure": fig,
        }


# Export all public names
__all__ = ["DeclineCurveAnalyzer"]
