"""Retrospective offshore development screen in provisional 2026 USD millions.

Only water depth and recoverable volume are required at prediction time.
Ranges are empirical. This is not an investment recommendation.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from math import exp, hypot, isfinite, log
from statistics import mean, median

import numpy as np

from .capex_estimator import (
    conformal_radius,
    fit_log_cost,
    predict_log_cost,
    project_folds,
    validation_metrics,
)
from .field_register import Project

METHODS = ("per_boe", "by_type", "regression")


@dataclass(frozen=True)
class CostRange:
    lower: float
    estimate: float
    upper: float


@dataclass(frozen=True)
class Forecast:
    concepts: tuple[str, ...]
    frequency: tuple[str, ...]
    ranges: dict[str, CostRange]
    years: float | None
    schedule_count: int
    training_count: int
    calibration_count: int


@dataclass(frozen=True)
class Trial:
    project: Project
    forecast: Forecast | None
    reason: str = ""


def _complete(projects):
    if len({p.name for p in projects}) != len(projects):
        raise ValueError("duplicate project")
    return [
        p
        for p in projects
        if p.cost
        and isfinite(p.cost)
        and p.cost > 0
        and p.concept != "unknown"
        and all(v and isfinite(v) and v > 0 for v in (p.depth_m, p.volume_mmboe))
    ]


def _outside(rows, depth_m, volume_mmboe):
    gaps = []
    for key, value in (("depth_m", depth_m), ("volume_mmboe", volume_mmboe)):
        values = [getattr(p, key) for p in rows]
        low, high = min(values), max(values)
        if value is None or not low <= value <= high:
            gaps.append(f"{key}={value} outside [{low:g}, {high:g}]")
    return ", ".join(gaps)


def _centers(rows, depth_m, volume_mmboe):
    # Equal proportional changes in depth and volume have equal distance.
    neighbors = sorted(
        rows,
        key=lambda p: (
            hypot(log(p.depth_m / depth_m), log(p.volume_mmboe / volume_mmboe)),
            p.name,
        ),
    )
    # Ties go to the nearer project. Fill the remaining ranks by proximity.
    votes = Counter(p.concept for p in neighbors[:3])
    ranking = tuple(
        sorted(dict.fromkeys(p.concept for p in neighbors), key=lambda c: -votes[c])
    )
    concept = ranking[0]
    per_boe = volume_mmboe * median(p.cost / p.volume_mmboe for p in rows)
    by_type = median(p.cost for p in rows if p.concept == concept)

    # Drop one type for the intercept, relearning the vocabulary in each fold.
    categories = sorted({p.concept for p in rows})[1:]

    def features(depth, volume, kind):
        return [log(depth), log(volume), *(kind == c for c in categories)]

    x = np.array([features(p.depth_m, p.volume_mmboe, p.concept) for p in rows])
    fit = fit_log_cost(x, [p.cost for p in rows])
    target = np.array([features(depth_m, volume_mmboe, concept)])
    regression = exp(predict_log_cost(fit, target)[0])
    return ranking[:3], dict(per_boe=per_boe, by_type=by_type, regression=regression)


def _calibrate(rows):
    """Cross-fitted log errors inside training only. No split-coverage guarantee."""
    residuals = {key: [] for key in METHODS}
    for held, training in project_folds(rows):
        if _outside(training, held.depth_m, held.volume_mmboe):
            continue
        _, estimates = _centers(training, held.depth_m, held.volume_mmboe)
        for key, estimate in estimates.items():
            residuals[key].append(abs(log(held.cost / estimate)))
    if len(residuals["per_boe"]) < 4:
        raise ValueError("insufficient in-range calibration projects for an 80% range")
    return (
        {k: exp(conformal_radius(errors, 0.2)) for k, errors in residuals.items()},
        len(residuals["per_boe"]),
    )


def forecast(
    projects: list[Project],
    depth_m: float,
    volume_mmboe: float,
    *,
    cutoff: int | None = None,
) -> Forecast:
    """Screen a new offshore field. Raise with all unsupported input names."""
    rows = sorted(_complete(projects), key=lambda p: p.name)
    if cutoff is not None:
        rows = [p for p in rows if p.fid < cutoff and p.sanction.year < cutoff]
    if not rows:
        raise ValueError("no comparable projects")
    outside = _outside(rows, depth_m, volume_mmboe)
    if outside:
        raise ValueError(outside)
    factors, count = _calibrate(rows)
    ranking, centers = _centers(rows, depth_m, volume_mmboe)
    ranges = {
        k: CostRange(v / factors[k], v, v * factors[k]) for k, v in centers.items()
    }
    durations = [
        p.lead_years
        for p in rows
        if p.concept == ranking[0]
        and p.lead_years is not None
        and (cutoff is None or p.first_oil < cutoff)
    ]
    counts = Counter(p.concept for p in rows)
    frequency = tuple(sorted(counts, key=lambda c: (-counts[c], c))[:3])
    return Forecast(
        ranking,
        frequency,
        ranges,
        median(durations) if durations else None,
        len(durations),
        len(rows),
        count,
    )


def backtest(projects: list[Project], *, cutoff: int | None = None) -> list[Trial]:
    """Hold out every project once, or all FIDs from cutoff onward together."""
    rows = _complete(projects)
    if cutoff is None:
        folds = project_folds(rows)
    else:
        training = [p for p in rows if p.fid < cutoff]
        folds = ((p, training) for p in rows if p.fid >= cutoff)
    trials = []
    for held, peers in folds:
        try:
            prediction = forecast(peers, held.depth_m, held.volume_mmboe, cutoff=cutoff)
        except ValueError as exc:
            trials.append(Trial(held, None, str(exc)))
        else:
            trials.append(Trial(held, prediction))
    return trials


def score(trials: list[Trial]) -> dict:
    """Pair all methods on identical projects. Fractions use unrounded values."""
    scored = [t for t in trials if t.forecast is not None]
    result = dict(total=len(trials), scored=len(scored))
    for method in METHODS:
        result[method] = validation_metrics(
            [
                dict(
                    status="modeled",
                    observed=t.project.cost,
                    **asdict(t.forecast.ranges[method]),
                )
                for t in scored
            ]
            + [{"status": "NOT_EVALUATED"} for t in trials if t.forecast is None]
        )
    for label, key in (("nearest", "concepts"), ("frequency", "frequency")):
        result[label] = tuple(
            (
                mean(t.project.concept in getattr(t.forecast, key)[:k] for t in scored)
                if scored
                else None
            )
            for k in (1, 3)
        )
    return result
