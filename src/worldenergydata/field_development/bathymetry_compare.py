"""Compare a coarse depth grid with a finer reference grid by block means.

Each candidate cell is a rectangle of the candidate's uniform spacing about
its centre. Reference cells are assigned to the candidate cell that contains
their centre, and their finite depths are averaged. Cells are paired only when
the candidate depth is finite, the cell lies inside the reference centre
cell extent and at least ``min_valid_fraction`` of its reference cells are finite.
Every excluded cell is counted by reason; nothing is filled or interpolated.

The statistics describe agreement between two representations. They do not
establish independence of the sources, survey accuracy or a vertical datum.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .bathymetry_grid import DepthGrid


def _uniform_step(axis: Any) -> float:
    values = np.asarray(axis, dtype=float)
    if len(values) < 2:
        raise ValueError("candidate axes need at least two cells")
    steps = np.diff(values)
    if not np.allclose(steps, steps[0], rtol=1e-6, atol=0.0):
        raise ValueError("candidate axis spacing is not uniform")
    return abs(float(steps[0]))


def _bin(reference_axis: Any, candidate_axis: Any, step: float) -> np.ndarray:
    """Candidate index holding each reference centre, or -1 when none does."""
    candidate = np.asarray(candidate_axis, dtype=float)
    low = float(candidate.min()) - step / 2.0
    index = np.floor((np.asarray(reference_axis, dtype=float) - low) / step)
    index = np.where((index >= 0) & (index < len(candidate)), index, -1).astype(int)
    if candidate[0] > candidate[-1]:
        index = np.where(index >= 0, len(candidate) - 1 - index, -1)
    return index


def _inside(candidate_axis: Any, step: float, reference_axis: Any) -> np.ndarray:
    """True where the candidate cell lies inside the reference cell extent."""
    centres = np.asarray(candidate_axis, dtype=float)
    reference = np.asarray(reference_axis, dtype=float)
    half = float(np.max(np.abs(np.diff(reference)))) / 2.0
    slack = 1e-9 * step
    return (centres - step / 2.0 >= reference.min() - half - slack) & (
        centres + step / 2.0 <= reference.max() + half + slack
    )


def _value(x: Any) -> float | None:
    return None if x is None else float(x)


def _pair(
    reference: DepthGrid, candidate: DepthGrid, min_valid_fraction: float
) -> dict[str, Any]:
    """Block means and the pairing masks, flattened in candidate row order."""
    if (
        isinstance(min_valid_fraction, bool)
        or not isinstance(min_valid_fraction, (int, float))
        or not math.isfinite(min_valid_fraction)
        or not 0.0 < min_valid_fraction <= 1.0
    ):
        raise ValueError("min_valid_fraction must be in (0, 1]")
    x_step = _uniform_step(candidate.longitude)
    y_step = _uniform_step(candidate.latitude)
    ref_x = np.abs(np.diff(np.asarray(reference.longitude, dtype=float)))
    ref_y = np.abs(np.diff(np.asarray(reference.latitude, dtype=float)))
    if (
        not len(ref_x)
        or not len(ref_y)
        or ref_x.max() >= x_step
        or ref_y.max() >= y_step
    ):
        raise ValueError("reference grid must be finer than the candidate grid")

    nx, ny = len(candidate.longitude), len(candidate.latitude)
    ix = _bin(reference.longitude, candidate.longitude, x_step)
    iy = _bin(reference.latitude, candidate.latitude, y_step)
    cell = np.where(
        (iy[:, None] >= 0) & (ix[None, :] >= 0), iy[:, None] * nx + ix[None, :], -1
    ).ravel()
    depth = np.ma.asarray(reference.depth_m, dtype=float).filled(np.nan).ravel()
    keep = cell >= 0
    cell, depth = cell[keep], depth[keep]
    finite = np.isfinite(depth)
    total = np.bincount(cell, minlength=nx * ny)
    count = np.bincount(cell[finite], minlength=nx * ny)
    sums = np.bincount(cell[finite], weights=depth[finite], minlength=nx * ny)
    squares = np.bincount(cell[finite], weights=depth[finite] ** 2, minlength=nx * ny)

    inside = (
        _inside(candidate.latitude, y_step, reference.latitude)[:, None]
        & _inside(candidate.longitude, x_step, reference.longitude)[None, :]
    ).ravel()
    cand = np.ma.asarray(candidate.depth_m, dtype=float).filled(np.nan).ravel()
    present = np.isfinite(cand)
    with np.errstate(invalid="ignore", divide="ignore"):
        covered = np.where(total > 0, count / total, 0.0) >= min_valid_fraction
        mean = sums / count
        std = np.sqrt(np.maximum(squares / count - mean**2, 0.0))
    return {
        "shape": (ny, nx),
        "total": total,
        "inside": inside,
        "present": present,
        "covered": covered,
        "paired": inside & present & covered,
        "cand": cand,
        "mean": mean,
        "std": std,
    }


def paired_cells(
    reference: DepthGrid,
    candidate: DepthGrid,
    *,
    min_valid_fraction: float = 1.0,
) -> np.ndarray:
    """Boolean mask[latitude, longitude] of the candidate cells that
    ``compare_depth_grids`` pairs for the same grids and coverage rule."""
    pair = _pair(reference, candidate, min_valid_fraction)
    return pair["paired"].reshape(pair["shape"])


def compare_depth_grids(
    reference: DepthGrid,
    candidate: DepthGrid,
    *,
    min_valid_fraction: float = 1.0,
) -> dict[str, Any]:
    """Return candidate-minus-reference depth statistics in metres.

    Positive differences mean the candidate is deeper. Relative differences
    divide the absolute difference by the reference block-mean depth.
    ``min_valid_fraction`` is a caller-chosen coverage rule in (0, 1], not a
    source accuracy criterion.
    """
    pair = _pair(reference, candidate, min_valid_fraction)
    ny, nx = pair["shape"]
    total, inside, present, covered = (
        pair["total"],
        pair["inside"],
        pair["present"],
        pair["covered"],
    )
    paired, cand, mean, std = pair["paired"], pair["cand"], pair["mean"], pair["std"]
    excluded = {
        "outside_reference_extent": int(np.sum(~inside)),
        "candidate_missing": int(np.sum(inside & ~present)),
        "reference_incomplete": int(np.sum(inside & present & ~covered)),
    }
    interior = total[inside]
    result: dict[str, Any] = {
        "candidate_cells": nx * ny,
        "paired_cells": int(np.sum(paired)),
        "paired_fraction": float(np.mean(paired)),
        "excluded": excluded,
        "min_valid_fraction": float(min_valid_fraction),
        "reference_cells_per_candidate_cell": (
            int(np.median(interior)) if len(interior) else None
        ),
    }
    stats: dict[str, Any] = dict.fromkeys(
        (
            "mean_difference_m",
            "median_difference_m",
            "std_difference_m",
            "rms_difference_m",
            "p95_abs_difference_m",
            "max_abs_difference_m",
            "median_abs_relative_difference",
            "p95_abs_relative_difference",
            "median_reference_sub_cell_std_m",
            "median_reference_depth_m",
        )
    )
    if not np.any(paired):
        result.update(stats, status="not established: no paired cells")
        return result
    diff = cand[paired] - mean[paired]
    absolute = np.abs(diff)
    ref_depth = mean[paired]
    with np.errstate(invalid="ignore", divide="ignore"):
        relative = absolute[ref_depth > 0] / ref_depth[ref_depth > 0]
    stats.update(
        mean_difference_m=float(np.mean(diff)),
        median_difference_m=float(np.median(diff)),
        std_difference_m=float(np.std(diff)),
        rms_difference_m=float(np.sqrt(np.mean(diff**2))),
        p95_abs_difference_m=float(np.percentile(absolute, 95)),
        max_abs_difference_m=float(np.max(absolute)),
        median_abs_relative_difference=(
            _value(np.median(relative)) if len(relative) else None
        ),
        p95_abs_relative_difference=(
            _value(np.percentile(relative, 95)) if len(relative) else None
        ),
        median_reference_sub_cell_std_m=float(np.median(std[paired])),
        median_reference_depth_m=float(np.median(ref_depth)),
    )
    result.update(stats, status="compared")
    return result
