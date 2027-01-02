"""
Decline curve analysis views for well detail dashboard.

Contains decline curve fitting, forecasting, EUR calculation,
and type curve visualization.
"""

from collections.abc import Mapping
from datetime import date
from math import isfinite
from typing import Any, Dict

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.special import exprel
from scipy.stats import linregress

from worldenergydata.common.decline import exponential_rate, hyperbolic_rate
from worldenergydata.common.validation.rules import CommonRules, EnumRule, RequiredRule

from .views_utils import PLOTLY_AVAILABLE

# Import plotly components if available
if PLOTLY_AVAILABLE:
    import plotly.graph_objects as go


def _months(dates, production) -> np.ndarray:
    """Elapsed months for dates or numeric months, paired with rates.

    Production must supply one finite real rate per time.
    Zero and negative observations occupy time but are omitted from fits.

    Accepted: calendar dates (``datetime``, ``date``, ``pd.Timestamp``,
    ``np.datetime64``, with or without time zone) at most one per calendar
    month and in order, or ordered nonnegative real elapsed months (NumPy integer types
    included). Dates count calendar months, so a missing month is a gap of
    two: January to July 2025 is month 6, not row 5. Refused with
    ``ValueError``: missing entries (None, NaN, NaT, masked), booleans,
    timedeltas, complex numbers, times without a date, text, two rows in one
    month and dates out of order.
    """
    if not pd.api.types.is_list_like(dates) or np.ndim(dates) != 1:
        raise ValueError("Decline dates must be a vector")
    if (
        np.shape(production) != (len(dates),)
        or np.ma.is_masked(production)
        or pd.api.types.infer_dtype(production, skipna=False)
        not in ("integer", "floating", "mixed-integer-float")
        or not np.isfinite(np.asarray(production, dtype=float)).all()
    ):
        raise ValueError("Expected one finite real production rate per time")
    if np.ma.is_masked(dates):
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
        if (
            not np.all(np.isfinite(months))
            or np.any(months < 0)
            or np.any(np.diff(months) <= 0)
        ):
            raise ValueError(
                "Decline months must be finite, nonnegative and increasing"
            )
        return months
    raise ValueError(f"Decline time must be dates or elapsed months, got {kind}")


class DeclineCurveAnalyzer:
    """Analyzes production decline curves."""

    def fit_exponential_decline(
        self, production: np.ndarray, dates: np.ndarray
    ) -> Dict[str, float]:
        """Fit paired finite rates and ordered calendar dates or elapsed months."""
        time = _months(dates, production)
        production = np.asarray(production, dtype=float)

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
        """Fit varying positive rates at three or more distinct times.

        Supply one finite real rate per ordered calendar date or elapsed
        month. Nonpositive rows preserve time without contributing a residual.
        The upper bounds follow the monthly ShaleDeclineAnalyzer fit in
        eia_us (nominal decline 2/month, exponent 3). These are modeling
        assumptions. A plateau can otherwise drive both parameters to
        extremes that overflow the recovery integral.
        """
        time = _months(dates, production)
        production = np.asarray(production, dtype=float)
        mask = production > 0
        t, rates = time[mask], production[mask]
        if len(t) < 3 or np.ptp(rates) == 0:
            raise ValueError(
                "Hyperbolic fit needs varying rates at three distinct times"
            )

        (qi, monthly_decline, b), _ = curve_fit(
            hyperbolic_rate,
            t,
            rates,
            p0=(rates.max(), 0.1, 0.5),
            bounds=(0, [np.inf, 2.0, 3.0]),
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
        params: Mapping[str, float],
        periods: int = 12,
        decline_type: str = "exponential",
    ) -> np.ndarray:
        """Forecast monthly rates after the last elapsed month.

        Supply a nonnegative integer horizon and finite real parameters.
        Initial production, last_month (default zero) and b_factor
        (default 0.5) must be nonnegative. Annual decline may be signed
        for exponential fits and must be nonnegative for hyperbolic fits.
        Accept Python and NumPy numeric scalars except booleans and durations.
        """
        if not isinstance(params, Mapping):
            raise ValueError("params must be a mapping of decline parameters")
        models = EnumRule("decline_type", {"exponential", "hyperbolic"})
        if (
            not isinstance(decline_type, str)
            or not models.validate(decline_type).is_valid
        ):
            raise ValueError("decline_type must be exponential or hyperbolic")
        horizon = CommonRules.positive_number("periods")
        if (
            not pd.api.types.is_integer(periods)
            or not horizon.validate(periods).is_valid
        ):
            raise ValueError("periods must be a nonnegative integer")

        qi = params["initial_production"]
        decline = params["decline_rate"]
        last = params.get("last_month", 0)
        b = params.get("b_factor", 0.5)
        for name, value in (
            ("initial_production", qi),
            ("decline_rate", decline),
            ("last_month", last),
            ("b_factor", b),
        ):
            if not (
                pd.api.types.is_integer(value) or pd.api.types.is_float(value)
            ) or not isfinite(value):
                raise ValueError(f"{name} must be a finite real number")
            if name == "decline_rate" and decline_type == "exponential":
                continue
            if not CommonRules.positive_number(name).validate(value).is_valid:
                raise ValueError(f"{name} must be nonnegative")

        future_time = float(last) + np.arange(1, int(periods) + 1)
        monthly = float(decline) / 12
        if decline_type == "exponential":
            return exponential_rate(future_time, float(qi), monthly)
        return hyperbolic_rate(future_time, float(qi), monthly, float(b))

    def calculate_eur(
        self,
        params: Mapping[str, float],
        economic_limit: float = 100,
        decline_type: str = "exponential",
    ) -> float:
        """Integrate exponential or hyperbolic production to the economic limit.

        Supply a mapping of finite Python or NumPy real scalars. Initial
        production and the limit are nonnegative monthly volumes. Nominal
        annual decline must be positive. The optional nonnegative b_factor
        defaults to 0.5 for hyperbolic decline. For b >= 1 a positive limit
        is required for finite recovery from positive production.
        """
        if not isinstance(params, Mapping):
            raise ValueError("params must be a mapping of decline parameters")
        models = EnumRule("decline_type", {"exponential", "hyperbolic"})
        if (
            not isinstance(decline_type, str)
            or not models.validate(decline_type).is_valid
        ):
            raise ValueError("decline_type must be exponential or hyperbolic")

        qi = params["initial_production"]
        decline = params["decline_rate"]
        b = params.get("b_factor", 0.5)
        for name, value in (
            ("initial_production", qi),
            ("decline_rate", decline),
            ("b_factor", b),
            ("economic_limit", economic_limit),
        ):
            if (
                not (pd.api.types.is_integer(value) or pd.api.types.is_float(value))
                or not isfinite(value)
                or not CommonRules.positive_number(name).validate(value).is_valid
            ):
                raise ValueError(f"{name} must be a finite nonnegative real number")

        qi, q_lim = float(qi), float(economic_limit)
        monthly = float(decline) / 12
        if monthly == 0:
            raise ValueError("decline_rate must be positive")
        if qi <= q_lim:
            return 0.0
        if decline_type == "exponential" or b == 0:
            return (qi - q_lim) / monthly
        b = float(b)
        if q_lim == 0:
            if b >= 1:
                raise ValueError("b >= 1 has no finite EUR without an economic limit")
            return qi / monthly / (1 - b)

        # Arps cumulative production (Whitson §2.3). exprel(x) = expm1(x)/x
        # with value 1 at zero, so the same expression covers harmonic fits.
        log_ratio = np.log1p((qi - q_lim) / q_lim)
        return float(qi / monthly * log_ratio * exprel((b - 1) * log_ratio))

    def create_decline_curve_chart(
        self, production: np.ndarray, dates: np.ndarray, well_name: str
    ) -> Dict[str, Any]:
        """Plot paired finite rates and dates or elapsed months for a named well.

        The nonblank well name labels the chart. Calendar forecasts start
        at the next local month end. Numeric months stay on a numeric axis.
        """
        if (
            not isinstance(well_name, str)
            or not RequiredRule("well_name").validate(well_name).is_valid
        ):
            raise ValueError("well_name must be nonblank text")
        if not PLOTLY_AVAILABLE:
            return {"type": "decline_curve", "error": "Plotly not available"}

        time = _months(dates, production)
        if not len(time):
            raise ValueError("A decline chart requires production observations")
        params = self.fit_exponential_decline(production, time)
        fitted_values = exponential_rate(
            time, params["initial_production"], params["decline_rate"] / 12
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

        last = pd.Index(dates)[-1]
        calendar = isinstance(last, (date, np.datetime64))
        if calendar:
            forecast_dates = pd.date_range(
                start=pd.Timestamp(last) + pd.DateOffset(months=1),
                periods=len(forecast),
                freq="ME",
            )
        else:
            forecast_dates = time[-1] + np.arange(1, len(forecast) + 1)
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
            xaxis_title="Date" if calendar else "Time (months)",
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
                "actual_production": np.asarray(production).tolist(),
                "fitted_curve": fitted_values.tolist(),
                "forecast": forecast.tolist(),
            },
            "parameters": params,
            "figure": fig,
        }

    def create_type_curve(
        self, production: np.ndarray, dates: np.ndarray, well_name: str
    ) -> Dict[str, Any]:
        """Plot finite rates with at least one positive observation.

        Supply a nonblank well name and one ordered calendar date or
        numeric elapsed month per observation, as for the decline chart.
        """
        if (
            not isinstance(well_name, str)
            or not RequiredRule("well_name").validate(well_name).is_valid
        ):
            raise ValueError("well_name must be nonblank text")
        if not PLOTLY_AVAILABLE:
            return {"type": "type_curve", "error": "Plotly not available"}

        time = _months(dates, production)
        params = self.fit_exponential_decline(production, time)
        production = np.asarray(production, dtype=float)
        positive = production[production > 0]
        if not len(positive):
            raise ValueError("A type curve needs positive production")
        normalized_production = production / positive[0]
        fitted_values = exponential_rate(
            time,
            params["initial_production"] / positive[0],
            params["decline_rate"] / 12,
        )

        fig = go.Figure()

        # Add normalized actual data
        fig.add_trace(
            go.Scatter(
                x=time,
                y=normalized_production,
                name="Actual (Normalized)",
                mode="markers",
                marker=dict(color="blue", size=6),
            )
        )

        # Add fitted type curve
        fig.add_trace(
            go.Scatter(
                x=time,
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
