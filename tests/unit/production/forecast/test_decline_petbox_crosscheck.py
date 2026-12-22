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

Our EUR integrates the rate to the economic limit in closed form; petbox's
``cum`` integrates its own rate to the same time. Both must agree.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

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


@pytest.mark.parametrize("api", sorted(SERIES))
def test_hyperbolic_fit_agrees_with_petbox(api):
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
