"""Decline-curve forecasts start after the history, not at its first point.

``forecast_production`` labels its values as periods ``len(history)`` onwards,
but evaluated the fitted curve at t = 0, 1, ... and so repeated the start of
the history: on an exact exponential with 10 points the "next" year read
1,000 instead of 367.9 (2.7 times too high). ``calculate_eur`` had the same
offset and was corrected by PRO-97; this covers the forecast routes (#2502).
"""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.sodir.forecasting import ProductionForecaster

QI, D, N = 1000.0, 0.1, 10


def _history(dtype=float):
    t = np.arange(N)
    return pd.Series((QI * np.exp(-D * t)).astype(dtype))


def _expected(start, years):
    return QI * np.exp(-D * np.arange(start, start + years))


def test_forecast_continues_after_last_history_point():
    data = pd.DataFrame({"oil_production": _history()})
    result = ProductionForecaster().forecast_production(data, forecast_years=3)
    assert result.forecast_periods == [10, 11, 12]
    np.testing.assert_allclose(result.forecast_values, _expected(N, 3), rtol=1e-4)


def test_forecast_after_nan_and_zero_rows_starts_after_fitted_points():
    # The fit drops NaN and zero rows; the forecast starts after the positive
    # points it fitted (the same origin calculate_eur uses).
    values = pd.concat([pd.Series([np.nan, 0.0]), _history()], ignore_index=True)
    data = pd.DataFrame({"oil_production": values})
    result = ProductionForecaster().forecast_production(data, forecast_years=2)
    np.testing.assert_allclose(result.forecast_values, _expected(N, 2), rtol=1e-4)


def test_forecast_int32_history():
    data = pd.DataFrame({"oil_production": _history(np.int32)})
    result = ProductionForecaster().forecast_production(data, forecast_years=1)
    # Truncated integers shift the fit slightly; the period-10 value is near
    # 367.9 and nowhere near the period-0 value of 1,000.
    assert result.forecast_values[0] == pytest.approx(_expected(N, 1)[0], rel=0.02)


def test_fully_missing_column_refused():
    data = pd.DataFrame({"oil_production": [np.nan] * N})
    with pytest.raises(ValueError, match="Insufficient data"):
        ProductionForecaster().forecast_production(data, forecast_years=3)


def test_backtest_compares_like_periods():
    # On an exact exponential the hold-out forecast must match the hold-out.
    data = pd.DataFrame({"oil_production": _history()})
    result = ProductionForecaster().forecast_production(data, forecast_years=3)
    assert result.accuracy_metrics["mape"] == pytest.approx(0.0, abs=1e-3)


def test_ensemble_decline_members_start_after_history():
    data = pd.DataFrame({"oil_production": _history()})
    out = ProductionForecaster().ensemble_forecast(
        data, models=["exponential"], forecast_years=3
    )
    np.testing.assert_allclose(
        out["individual_forecasts"]["exponential"], _expected(N, 3), rtol=1e-4
    )
