"""Fixed-age field outcomes and small-sample prediction checks.

One row is one independent development, including all codes sharing its
approval. Monetary inputs are in millions of a *common real* currency.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit
from scipy.stats import rankdata

from worldenergydata.common.units import MCF_PER_BOE_REPORTING

FACTORS = (
    "size",
    "depth",
    "cost",
    "wells",
    "host",
    "distance",
    "lead",
    "experience",
    "reservoir",
    "price",
    "region",
)
CATEGORICAL = {"host", "reservoir", "region"}
MIN_FIELDS = 8


def production_window(
    rows: pd.DataFrame, codes: str, first: str, years: int
) -> pd.DataFrame | None:
    """Require each field-month from startup. Liquids include oil, in MMbbl.

    Gas is in million Mcf. Retain signed revisions and reported shut-ins.
    """
    months = pd.period_range(first, periods=years * 12, freq="M")
    keys = pd.MultiIndex.from_product([codes.split("+"), months])
    frame = rows.set_index(["code", "month"])[["oil", "liquids", "gas"]]
    if not frame.index.is_unique or not keys.is_unique:
        raise ValueError("duplicate field-month")
    frame = frame.reindex(keys)
    if not np.isfinite(frame.to_numpy()).all():
        return None
    return frame.groupby(level=1).sum()


def share(
    window: pd.DataFrame | None, promised: float | None, unit: str
) -> float | None:
    """Uncapped fraction of like-for-like promised volume at the given age."""
    if window is None or pd.isna(promised) or promised <= 0:
        return None
    if unit == "boe":
        return (
            window.liquids.sum() + window.gas.sum() / MCF_PER_BOE_REPORTING
        ) / promised
    if unit == "oil bbl":
        return window.oil.sum() / promised
    raise ValueError(f"unsupported promise unit {unit}")


def paired_npv(
    approval: int,
    volumes: pd.DataFrame,
    costs: pd.Series,
    prices: pd.DataFrame,
    rate: float = 0.10,
) -> tuple[float, float] | None:
    """Annual gross revenue less investment, discounted to the approval year.

    Pass complete annual histories (including zero years), or a single
    approval budget. Pre-approval spending is carried forward. Both price
    scenarios require identical coverage and use the same real costs.
    """
    if volumes.empty or costs.empty or volumes.index.min() < approval:
        return None
    for series in (volumes, costs):
        if list(series.index) != list(
            range(series.index.min(), series.index.max() + 1)
        ):
            return None
    if costs.index.max() > volumes.index.max() or costs.sum() <= 0:
        return None
    benchmarks = prices[["oil", "gas"]].reindex([approval, *volumes.index])
    output = volumes[["liquids", "gas"]].to_numpy()
    if not all(
        np.isfinite(x).all() for x in (benchmarks.to_numpy(), output, costs.to_numpy())
    ):
        return None
    pv_cost = (costs / (1 + rate) ** (costs.index - approval)).sum()
    discounted = output / ((1 + rate) ** (volumes.index.to_numpy() - approval))[:, None]
    return tuple(
        float((discounted * p).sum() - pv_cost)
        for p in (benchmarks.to_numpy()[0], benchmarks.to_numpy()[1:])
    )


def _fold_weights(frame: pd.DataFrame) -> np.ndarray:
    """Linear weights for training-median plus a ridge fit to deviations.

    Fit transforms inside each fold. Unknowns give a neutral contribution.
    Midranks avoid extrapolating beyond observed magnitudes. Unseen categories
    fall back to the median in a single-factor model.
    """
    n = len(frame)
    weights = np.zeros((n, n))
    columns = {k: v.to_numpy() for k, v in frame.items()}
    for i in range(n):
        train = np.arange(n) != i
        blocks = []
        for key, values in columns.items():
            seen = train & pd.notna(values)
            if not seen.any():
                continue
            known = values[seen]
            if key in CATEGORICAL:
                levels = np.unique(known)
                if len(levels) < 2:
                    continue
                block = (values[:, None] == levels).astype(float)
                block -= block[seen].mean(axis=0)
                block[pd.isna(values)] = 0
                if values[i] not in levels:
                    block[i] = 0
            else:
                ranks = rankdata(known)
                sd = ranks.std()
                if sd == 0:
                    continue
                # Mid-distribution ranks on the training empirical CDF.
                block = np.zeros((n, 1))
                block[seen, 0] = ranks - (len(known) + 1) / 2
                if not pd.isna(values[i]):
                    block[i, 0] = (
                        (known < values[i]).sum() - (known > values[i]).sum()
                    ) / 2
                block /= sd
            blocks.append(block)
        if blocks:
            x = np.column_stack(blocks)
            design = x[train]
            # Fixed penalty, no tuning on held-out outcomes. The centered
            # training columns make the weights sum to zero.
            gram = design.T @ design + len(design) * np.eye(x.shape[1])
            weights[i, train] = design @ np.linalg.solve(gram, x[i])
    return weights


def _binary_errors(draws, adjustment):
    rate = (draws.sum(axis=1, keepdims=True) - draws) / (draws.shape[1] - 1)
    forecast = np.clip(rate + adjustment, 0, 1)
    return ((draws - rate) ** 2).mean(axis=1), ((draws - forecast) ** 2).mean(axis=1)


def coverage_power(n: int, covered: int, comparisons: int, odds_ratio: float) -> float:
    """Illustrative conditional power for one complete, untied rank predictor.

    Use the same leave-one-out ridge fit and Bonferroni threshold as evaluate.
    Condition both simulations on the observed number covered. At this fixed
    count both baseline scores are constant, so only the model error varies.
    """
    rng = np.random.default_rng(42)
    ranks = np.arange(n, dtype=float)
    weights = _fold_weights(pd.DataFrame({"price": ranks}))
    logits = np.log(odds_ratio) * (ranks - ranks.mean()) / ranks.std()
    intercept = brentq(lambda a: expit(a + logits).sum() - covered, -50, 50)
    probability = expit(intercept + logits)

    def gain(draws):
        baseline, error = _binary_errors(draws, draws @ weights.T)
        return baseline - error

    y = (ranks < covered).astype(float)
    null = rng.permuted(np.broadcast_to(y, (49999, n)), axis=1)
    alternative = (rng.random((50000, n)) < probability).astype(float)
    observed = gain(alternative[alternative.sum(axis=1) == covered])
    exceed = len(null) - np.searchsorted(np.sort(gain(null)), observed - 1e-12)
    return float(np.mean((exceed + 1) * comparisons / (len(null) + 1) <= 0.05))


def _scores(
    y: np.ndarray,
    weights: np.ndarray,
    permutations: int,
    rng,
    binary: bool,
    regions: np.ndarray | None = None,
) -> dict:
    """Shuffle outcomes and repeat the complete prediction comparison.

    The design and fold membership are fixed under the null, so reuse their
    weights. Each fold median is recalculated, including for even training n.
    """
    n = len(y)
    source = np.broadcast_to(y, (permutations + 1, n))
    if regions is None:
        draws = rng.permuted(source, axis=1)
    else:
        draws = source.copy()
        for region in np.unique(regions):
            mask = regions == region
            draws[:, mask] = rng.permuted(source[:, mask], axis=1)
    draws[0] = y
    ordered = np.sort(y)
    # Deleting a value shifts each central order statistic by zero or one.
    medians = (
        sum(
            np.where(draws <= ordered[j], ordered[j + 1], ordered[j])
            for j in ((n - 2) // 2, (n - 1) // 2)
        )
        / 2
    )
    adjustment = draws @ weights.T
    base_rate_error = np.nan
    if binary:
        # A hard median (0 or 1) is a weak probability forecast. Also
        # require an improvement over the training frequency under Brier loss.
        guess = ((draws - medians) ** 2).mean(axis=1)
        baseline, error = _binary_errors(draws, adjustment)
        base_rate_error = baseline[0]
        gain = np.minimum(guess, base_rate_error) - error
    else:
        residual = draws - medians
        guess = np.abs(residual).mean(axis=1)
        error = np.abs(residual - adjustment).mean(axis=1)
        gain = guess - error
    return dict(
        guess=guess[0],
        error=error[0],
        base_rate_error=base_rate_error,
        p=(1 + np.count_nonzero(gain[1:] >= gain[0] - 1e-12)) / len(draws),
    )


def evaluate(
    data: pd.DataFrame,
    outcomes: list[str],
    *,
    permutations: int = 49999,
    seed: int = 42,
) -> pd.DataFrame:
    """Compare all factors alone and jointly, pooled and by eligible region.

    Errors are mean absolute errors in outcome units, or Brier scores for
    binary outcomes named positive_*. Adjust permutation
    probabilities over every scored model, region and outcome in this call.
    """
    if data.field.duplicated().any() or data.field.isna().any():
        raise ValueError("duplicate or missing field")
    if permutations < 1:
        raise ValueError("need positive permutation count")
    rng = np.random.default_rng(seed)
    # Keep the original pooled draws unchanged when adding the sensitivity.
    within_rng = np.random.default_rng([seed, 1])
    data = data.reset_index(drop=True)
    results = []
    for group, rows in [("All", data), *data.groupby("region")]:
        for target in outcomes:
            observed = rows.loc[rows[target].notna()]
            if len(observed) < MIN_FIELDS:
                continue
            if group == "All" and observed.region.nunique() == 1:
                continue
            binary = target.startswith("positive_")
            if binary and not observed[target].isin([0, 1]).all():
                raise ValueError("binary outcome must contain only 0 or 1")
            inputs = observed.reindex(columns=FACTORS)
            for name in (*FACTORS, "joint"):
                frame = inputs if name == "joint" else inputs[[name]].dropna()
                row = dict(
                    group=group,
                    outcome=target,
                    factor=name,
                    n=len(frame),
                    rho=np.nan,
                    guess=np.nan,
                    error=np.nan,
                    p=np.nan,
                    p_within=np.nan,
                    base_rate_error=np.nan,
                )
                results.append(row)
                if len(frame) < MIN_FIELDS or frame.nunique().max() < 2:
                    continue
                y = observed.loc[frame.index, target].to_numpy(dtype=float)
                if not np.isfinite(y).all() or np.ptp(y) == 0:
                    continue
                if name != "joint" and name not in CATEGORICAL:
                    row["rho"] = np.corrcoef(rankdata(frame[name]), rankdata(y))[0, 1]
                weights = _fold_weights(frame)
                row.update(_scores(y, weights, permutations, rng, binary))
                if group == "All":
                    regions = observed.loc[frame.index, "region"].to_numpy()
                    if len(np.unique(regions)) > 1:
                        row["p_within"] = _scores(
                            y, weights, permutations, within_rng, binary, regions
                        )["p"]
    result = pd.DataFrame(results)
    if result.empty:
        return result
    result["p_adjusted"] = (result.p * result.p.count()).clip(upper=1)
    result["p_within_adjusted"] = (result.p_within * result.p.count()).clip(upper=1)
    result["verdict"] = np.where(
        (result.error < result.guess)
        & (result.error < result.base_rate_error.fillna(np.inf))
        & (result.p_adjusted <= 0.05),
        "shown",
        "not shown",
    )
    return result.set_index(["group", "outcome", "factor"]).sort_index()
