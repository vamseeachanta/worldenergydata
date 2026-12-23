"""Cross-check our hyperbolic Arps fit against petbox-dca (#2599).

petbox-dca (https://github.com/petbox-dev/dca, MIT) is an independent Arps
implementation. It is not a dependency: this test is skipped when it is absent.
Run it with ``uv run --with petbox-dca pytest <this file>``.

Parameter mapping (petbox ``MH`` docstring, petbox-dca 2.3.1):

- petbox works in days and ``volume / day``; ``ArpsDeclineCurve`` in months and
  bbl/month. One month is 365.25 / 12 days.
- petbox ``Di`` is the initial *secant effective* annual decline,
  ``1 - (1 + 365.25 * Dnom * b) ** (-1 / b)`` with ``Dnom`` in 1/day. Our ``Di``
  is the *nominal* decline in 1/month, so ``Dnom = Di / (365.25 / 12)``.
- ``Dterm = 0`` turns petbox's modified hyperbolic into a plain hyperbolic.

Two checks per well:

- Fit: an independent least-squares fit, run in petbox's own parameters
  (``qi`` per day, secant ``Di``, ``b``) through petbox's rate function from
  nine starting points, must not reach a lower sum of squared errors than our
  fit, and both fits must predict the same rates. A fitter that ignored the
  production would fail here.
- Rate and EUR for our fitted parameters: petbox's rate and ``cum`` must match
  our closed-form rate and EUR to the economic limit.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import least_squares

from worldenergydata.production.forecast import ArpsDeclineCurve

dca = pytest.importorskip("petbox.dca")

ROOT = Path(__file__).resolve().parents[4]
FIXTURE = (
    ROOT / "tests/fixtures/mock_repository/bsee/production/anchor/anchor_production.csv"
)
DAYS_PER_MONTH = 365.25 / 12
ECONOMIC_LIMIT_BBL_PER_MONTH = 100.0
# Both sides evaluate closed forms; the gap is floating-point rounding only.
RATE_RTOL = 1e-9
EUR_RTOL = 1e-6
# Two least-squares minimisations stop at slightly different points of a flat
# minimum: on the fixture their squared-error sums differ by under 1e-9 and
# their fitted rates by under 1e-5 (relative).
SSE_RTOL = 1e-6
FIT_RATE_RTOL = 1e-4
REFERENCE_STARTS = [(di, b) for di in (0.2, 0.6, 0.9) for b in (0.3, 1.0, 1.7)]


def _well_series() -> dict[str, pd.DataFrame]:
    """Monthly oil volume per well, indexed by calendar month from January 2020."""
    table = pd.read_csv(FIXTURE)
    series = {}
    for api, rows in table.groupby("API_WELL_NUMBER"):
        volume = rows.groupby("PRODUCTION_DATE")["MON_O_PROD_VOL"].sum()
        when = pd.to_datetime(volume.index.astype(str), format="%Y%m")
        month = (when.year - 2020) * 12 + when.month
        series[str(api)] = pd.DataFrame(
            {"month": month, "rate_bbl": volume.to_numpy(dtype=float)}
        )
    return series


SERIES = _well_series()


def _petbox_model(qi: float, di_nominal_month: float, b: float):
    dnom_day = di_nominal_month / DAYS_PER_MONTH
    secant = 1.0 - (1.0 + 365.25 * dnom_day * b) ** (-1.0 / b)
    return dca.MH(qi=qi / DAYS_PER_MONTH, Di=secant, bi=b, Dterm=0.0)


def test_fixture_has_ten_wells_of_22_months():
    assert len(SERIES) == 10
    assert {len(frame) for frame in SERIES.values()} == {22}


def _petbox_monthly_rate(params, months: np.ndarray) -> np.ndarray:
    qi_day, secant, b = params
    model = dca.MH(qi=qi_day, Di=secant, bi=b, Dterm=0.0)
    return model.rate(months * DAYS_PER_MONTH) * DAYS_PER_MONTH


def _reference_fit(months: np.ndarray, rates: np.ndarray) -> np.ndarray:
    """Least-squares fit in petbox's parameters; the best of nine starts."""

    def residuals(params):
        return _petbox_monthly_rate(params, months) - rates

    best = None
    for secant, b in REFERENCE_STARTS:
        attempt = least_squares(
            residuals,
            [rates.max() / DAYS_PER_MONTH, secant, b],
            bounds=([0.0, 1e-6, 1e-3], [np.inf, 1.0 - 1e-9, 2.0 - 1e-3]),
            x_scale="jac",
            xtol=1e-15,
            ftol=1e-15,
            gtol=1e-15,
            max_nfev=20_000,
        )
        if best is None or attempt.cost < best.cost:
            best = attempt
    return best.x


@pytest.mark.parametrize("api", sorted(SERIES))
def test_hyperbolic_fit_matches_independent_least_squares(api):
    production = SERIES[api]
    months = production["month"].to_numpy(dtype=float)
    observed = production["rate_bbl"].to_numpy(dtype=float)
    result = ArpsDeclineCurve().fit(
        production, model="hyperbolic", economic_limit=ECONOMIC_LIMIT_BBL_PER_MONTH
    )
    model = _petbox_model(result.qi, result.Di, result.b)
    ours = model.rate(months * DAYS_PER_MONTH) * DAYS_PER_MONTH
    reference = _petbox_monthly_rate(_reference_fit(months, observed), months)

    our_sse = float(((ours - observed) ** 2).sum())
    reference_sse = float(((reference - observed) ** 2).sum())
    assert our_sse <= reference_sse * (1.0 + SSE_RTOL), (our_sse, reference_sse)
    np.testing.assert_allclose(ours, reference, rtol=FIT_RATE_RTOL)


@pytest.mark.parametrize("api", sorted(SERIES))
def test_rate_and_eur_agree_with_petbox_for_fitted_parameters(api):
    production = SERIES[api]
    curve = ArpsDeclineCurve()
    result = curve.fit(
        production, model="hyperbolic", economic_limit=ECONOMIC_LIMIT_BBL_PER_MONTH
    )
    model = _petbox_model(result.qi, result.Di, result.b)

    months = production["month"].to_numpy(dtype=float)
    ours = curve._rate_fn("hyperbolic")(months, result.qi, result.Di, result.b)
    theirs = model.rate(months * DAYS_PER_MONTH) * DAYS_PER_MONTH
    np.testing.assert_allclose(theirs, ours, rtol=RATE_RTOL)

    # Time at which the hyperbolic rate reaches the economic limit (months).
    ratio = result.qi / ECONOMIC_LIMIT_BBL_PER_MONTH
    t_limit = (ratio**result.b - 1.0) / (result.b * result.Di)
    limit_rate = model.rate(np.array([t_limit * DAYS_PER_MONTH]))[0] * DAYS_PER_MONTH
    assert limit_rate == pytest.approx(ECONOMIC_LIMIT_BBL_PER_MONTH, rel=RATE_RTOL)

    petbox_eur = model.cum(np.array([t_limit * DAYS_PER_MONTH]))[0]
    assert petbox_eur == pytest.approx(result.eur_bbl, rel=EUR_RTOL)
