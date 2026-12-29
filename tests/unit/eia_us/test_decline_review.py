"""Independent synthetic well checks for #1604. See eia_us/docs/decline-review.md."""

from datetime import datetime, timedelta
from math import exp, fsum, log, sqrt
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import minimize

from worldenergydata.eia_us.analysis import basin_decline
from worldenergydata.eia_us.analysis.basin_decline import (
    HyperbolicDeclineModel,
    ShaleDeclineAnalyzer,
)

MONTHS = np.arange(36)
END = 156  # first excluded month
DAYS = 30.4  # normalized months, EIA AEO 2020
RETENTION = 0.992
LIMIT = -log(RETENTION)


def _volume(rate, crossing):
    """Sum monthly means from month 36, using a geometric series after the join."""
    first_tail = min(int(crossing) + 1, END)
    before = fsum(rate(t) for t in range(len(MONTHS), first_tail))
    if first_tail == END:
        return DAYS * before
    first_rate = rate(crossing) * RETENTION ** (first_tail - crossing)
    tail = first_rate * (1 - RETENTION ** (END - first_tail)) / (1 - RETENTION)
    return DAYS * (before + tail)


def _exponential_volume():
    # Half every 12 months. First unseen rate = 1200/8, last index = 155.
    return DAYS * 150 * (1 - 2**-10) / (1 - 2 ** (-1 / 12))


def _forecast(result):
    rates = result.predict(END)
    np.testing.assert_array_equal(result.predict(END + 120)[:END], rates)
    return DAYS * fsum(rates[len(MONTHS) :])


def _report(case, result, truth, volume, expected):
    """Print signed measurements for the review with pytest -s."""
    model = result.model
    errors = np.array([model.qi, model.di, model.b]) - truth
    print(
        f"{case}  Δ(qi,Di,b)={errors}  R²={result.r_squared:.8f}  "
        f"RMSE={result.rmse:.8g}  bbl={volume:.4f}  "
        f"Δbbl={volume - expected:+.4f} ({100 * (volume / expected - 1):+.6f}%)"
    )


@pytest.mark.parametrize(
    "case, b, bounds",
    [
        ("exponential", 0, (0, 1)),
        ("hyperbolic", 0.5, (0, 1)),
        ("shale", 2, (1.75, 2.25)),
        ("harmonic", 1, (0.5, 3)),
        ("gaps", 1, (0.5, 3)),
        ("shut-in", 1, (0.5, 3)),
    ],
)
def test_known_wells(case, b, bounds):
    # Special forms reduced by hand. No production function generates inputs.
    di = log(2) / 12 if b == 0 else 1 / 12
    rate = {
        0: lambda t: 1200 * 2 ** (-t / 12),
        0.5: lambda t: 1200 * (24 / (24 + t)) ** 2,
        1: lambda t: 14400 / (12 + t),
        2: lambda t: 1200 * sqrt(6 / (6 + t)),
    }[b]
    expected = _exponential_volume() if b == 0 else _volume(rate, (1 / LIMIT - 12) / b)
    history = np.array([rate(t) for t in MONTHS])
    if case in {"gaps", "shut-in"}:
        history[[5, 8, 9, 20]] = np.nan if case == "gaps" else 0

    result = ShaleDeclineAnalyzer().fit(history, b_min=bounds[0], b_max=bounds[1])
    volume = _forecast(result)
    truth = (1200, di, b)
    _report(case, result, truth, volume, expected)
    model = result.model
    # At b=0 bounded least squares approaches the solution from above.
    tol = 1e-5 if b == 0 else 1e-8
    np.testing.assert_allclose(
        [model.qi, model.di, model.b], truth, rtol=tol, atol=tol if b == 0 else 0
    )
    assert volume == pytest.approx(expected, rel=tol)
    assert result.rmse < 1200 * tol
    assert result.r_squared == pytest.approx(1, abs=tol**2)


def test_tiny_exponent_keeps_the_half_life():
    # log(q/q_exp) <= b*(Di*t)^2/2 < 5e-17 over the whole interval.
    model = HyperbolicDeclineModel(1200, log(2) / 12, 1e-18)
    assert model.predict(13)[12] == pytest.approx(600, rel=1e-14)
    assert _forecast(model) == pytest.approx(_exponential_volume(), rel=1e-14)


def test_missing_and_idle_months_preserve_the_original_time_axis():
    history = 14400 / (12 + MONTHS)
    history[[0, 4, 35]] = np.nan
    history[[1, 10, 34]] = 0
    result = ShaleDeclineAnalyzer().fit(history)
    assert result.predict(37)[[0, 36]] == pytest.approx([1200, 300])
    assert result.rmse < 1e-8
    assert result.r_squared == pytest.approx(1)


def test_late_first_observation_does_not_cap_initial_rate():
    # q(12)=1200/13. Even ten times the first observation is below qi.
    history = 1200 / (1 + MONTHS)
    history[:12] = np.nan
    result = ShaleDeclineAnalyzer().fit(history)
    model = result.model
    volume = _forecast(result)
    expected = _volume(lambda t: 1200 / (1 + t), 1 / LIMIT - 1)
    _report("late start", result, (1200, 1, 1), volume, expected)
    np.testing.assert_allclose([model.qi, model.di, model.b], [1200, 1, 1], rtol=1e-7)
    assert volume == pytest.approx(expected, rel=1e-7)


def test_late_basin_observations_recover_ten_year_volume():
    history = 500_000 / (1 + 0.0075 * np.arange(24)) ** 2
    history[:12] = np.nan
    result = ShaleDeclineAnalyzer().fit(history)

    # D(t) = 0.015 / (1 + 0.0075 t). Continue at constant nominal decline.
    switch = (0.015 / LIMIT - 1) / 0.0075
    expected = DAYS * fsum(
        500_000 / (1 + 0.0075 * min(t, switch)) ** 2 * RETENTION ** max(0, t - switch)
        for t in range(24, 144)
    )
    assert DAYS * fsum(result.predict(144)[24:]) == pytest.approx(expected, rel=1e-6)
    model = result.model
    np.testing.assert_allclose(
        [model.qi, model.di, model.b], [500_000, 0.015, 0.5], rtol=1e-5
    )


def test_review_scores_historical_fit_on_both_month_sets():
    review = Path(basin_decline.__file__).parents[1] / "docs" / "decline-review.md"
    text = " ".join(review.read_text(encoding="utf-8").split())
    history = 14400 / (12 + MONTHS)
    history[[5, 8, 9, 20]] = 0
    # Parameters from the all-month fit at fcf774de, before excluding shut-ins.
    qi, di, b = 1271.75577193, 0.305279234216, 2.311080392094
    residual = history - qi / (1 + b * di * MONTHS) ** (1 / b)
    for mask, label in [(history >= 0, "calendar"), (history > 0, "producing")]:
        rmse = sqrt(np.mean(residual[mask] ** 2))
        assert f"{rmse:.3f} bbl/day over {mask.sum()} {label} months" in text


@pytest.mark.parametrize("invalid", [-1, np.inf, -np.inf])
def test_invalid_rate_is_neither_gap_nor_shut_in(invalid):
    with pytest.raises(ValueError, match="production"):
        ShaleDeclineAnalyzer().fit(np.array([10, 9, 8, invalid, 7, 6, 5]))


@pytest.mark.parametrize("field", ["production", "b_min", "b_max", "basin"])
def test_fit_rejects_invalid_types_before_conversion(field):
    analyzer = ShaleDeclineAnalyzer()
    history = np.arange(8, 1, -1, dtype=np.int32)
    assert analyzer.fit(history, b_min=np.int32(0), b_max=np.int32(2)).model.qi > 0
    if field == "basin":
        with pytest.raises(ValueError, match=field):
            analyzer.fit(history, basin="A\0B")
    for value in (
        True,
        np.bool_(True),
        None,
        np.ma.masked,
        np.ma.array(1, mask=True),
        datetime(2020, 1, 1),
        timedelta(days=1),
        np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"),
        1 + 0j,
        np.complex128(1),
        " ",
        "1" if field != "basin" else np.nan,
    ):
        args = {"production": history, field: value}
        if field == "production":
            args[field] = [*history, value]
        with pytest.raises(ValueError, match=field):
            analyzer.fit(**args)


def test_fit_refuses_masked_or_fully_missing_rates():
    analyzer = ShaleDeclineAnalyzer()
    with pytest.raises(ValueError, match="production"):
        analyzer.fit(np.ma.array(np.arange(8), mask=[True] + [False] * 7))
    with pytest.raises(ValueError, match="Insufficient"):
        analyzer.fit(np.full(8, np.nan))


def test_minimum_counts_only_producing_months():
    with pytest.raises(ValueError, match="Insufficient"):
        ShaleDeclineAnalyzer().fit(np.array([10, 9, np.nan, 8, 0, 7, 6]))


def _independent_fit(history):
    """Eliminate qi analytically, then minimize in two dimensions by simplex."""

    def shape(di, b):
        return (1 + b * di * MONTHS) ** (-1 / b)

    def objective(params):
        f = shape(*params)
        qi = (history @ f) / (f @ f)
        return np.sum((history - qi * f) ** 2)

    fit = minimize(
        objective,
        [1 / 12, 1],
        method="Nelder-Mead",
        tol=1e-10,
        bounds=[(1e-6, 2), (0.5, 3)],
    )
    assert fit.success
    f = shape(*fit.x)
    return (history @ f) / (f @ f), *fit.x


@pytest.mark.parametrize("case", ["noise", "steeper", "flatter"])
def test_disturbed_wells(case):
    history = 14400 / (12 + MONTHS)
    if case == "noise":
        history += np.random.default_rng(1604).normal(0, 12, len(history))
        expected = _volume(lambda t: 14400 / (12 + t), 1 / LIMIT - 12)
    else:
        # At t=24 q=400 and D=1/36. Double or halve D, preserving q.
        tau = 18 if case == "steeper" else 72
        history[24:] = 400 * tau / (tau + MONTHS[24:] - 24)
        expected = _volume(lambda t: 400 * tau / (tau + t - 24), 24 + 1 / LIMIT - tau)

    qi, di, b = _independent_fit(history)
    independent_volume = _volume(
        lambda t: qi / (1 + b * di * t) ** (1 / b), (1 / LIMIT - 1 / di) / b
    )
    result = ShaleDeclineAnalyzer().fit(history)
    volume = _forecast(result)
    _report(case, result, (1200, 1 / 12, 1), volume, expected)
    model = result.model
    # Two numerical solvers, different search spaces and stopping rules.
    np.testing.assert_allclose([model.qi, model.di, model.b], [qi, di, b], rtol=1e-5)
    assert volume - expected == pytest.approx(
        independent_volume - expected, abs=1e-5 * expected
    )


def test_fit_quality_precedes_even_an_immediate_switch():
    # D0=1/200 is below the terminal limit, so the forecast is exponential.
    history = 240000 / (200 + MONTHS)
    result = ShaleDeclineAnalyzer().fit(history)
    assert result.predict(36)[35] == pytest.approx(1200 * exp(-35 / 200))
    assert result.predict(36)[35] < history[-1]
    assert result.rmse < 1e-8
    assert result.r_squared == pytest.approx(1, abs=1e-12)


def test_rising_rates_score_worse_than_the_mean_on_producing_months():
    # A strictly decreasing fit to increasing data must lose to their mean.
    # At months 0,1,3,4,6,7 mean=3.5 and SST=2*(2.5²+1.5²+0.5²)=17.5.
    result = ShaleDeclineAnalyzer().fit(np.array([1, 2, np.nan, 3, 4, 0, 5, 6]))
    m = result.model
    sse = fsum(
        (q - m.qi / (1 + m.b * m.di * t) ** (1 / m.b)) ** 2
        for q, t in enumerate([0, 1, 3, 4, 6, 7], start=1)
    )
    assert result.r_squared < 0
    assert result.r_squared == pytest.approx(1 - sse / 17.5, abs=1e-12)
    assert result.rmse == pytest.approx(sqrt(sse / 6), rel=1e-12)
