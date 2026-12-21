"""PRO-142 rule 3: an undefined correlation is not a correlation of 0.

Hand calculation (synthetic, 10 daily points, lags -2 .. 2):
    observations = 1 every day (zero variance); incidents = 0, 1, ..., 9.
    Pearson r = cov(x, y) / (sd(x) sd(y)) with sd(x) = 0 is 0 / 0 at every lag,
    so no lag has a defined correlation. Main replaced each NaN with 0.0 and reported
    "peak r = 0.000 at lag -2" (the first lag).
"""

import math

import pandas as pd

from worldenergydata.safety_analysis.analysis.correlation import (
    LaggedCrossCorrelation,
)


def test_constant_series_has_no_peak_correlation():
    obs = pd.Series([1.0] * 10)
    inc = pd.Series([float(i) for i in range(10)])
    lcc = LaggedCrossCorrelation(lag_min=-2, lag_max=2, min_observations=5)
    result = lcc.compute(obs, inc, asset_id="SYN")
    assert all(math.isnan(c) for c in result.correlation_values)
    assert math.isnan(result.peak_correlation)
    assert result.peak_lag is None


def test_peak_is_taken_over_defined_lags_only():
    # x = 0..9, y = x: at lag 0, r = 1 exactly (y is x); every lag here is defined.
    x = pd.Series([float(i) for i in range(10)])
    lcc = LaggedCrossCorrelation(lag_min=-1, lag_max=1, min_observations=5)
    result = lcc.compute(x, x.copy(), asset_id="SYN")
    assert result.peak_lag in (-1, 0, 1)
    assert result.peak_correlation == 1.0 or abs(result.peak_correlation - 1.0) < 1e-12
