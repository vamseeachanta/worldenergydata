# ABOUTME: Tests for subsea layout optimization (issue #579).
# ABOUTME: Clustering correctness, objective improvement vs naive, determinism.
"""Tests for ``worldenergydata.field_development.layout_optimization``."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta

import numpy as np
import pytest

from worldenergydata.field_development import (
    LayoutSolution,
    Well,
    improvement_vs_naive,
    naive_layout,
    optimize_layout,
)
from worldenergydata.field_development.layout_optimization import _geometric_median


def _two_clusters():
    # Cluster A near (0,0), cluster B near (10,10).
    return [
        Well("a1", 0.0, 0.0),
        Well("a2", 1.0, 0.0),
        Well("a3", 0.0, 1.0),
        Well("b1", 10.0, 10.0),
        Well("b2", 11.0, 10.0),
        Well("b3", 10.0, 11.0),
    ]


# --------------------------------------------------------------------------- #
# Clustering correctness
# --------------------------------------------------------------------------- #
def test_two_manifolds_separate_two_clusters():
    sol = optimize_layout(_two_clusters(), n_manifolds=2)
    assert sol.n_manifolds == 2
    # The three A-wells share one manifold, the three B-wells the other.
    a_mf = {sol.assignment[w] for w in ("a1", "a2", "a3")}
    b_mf = {sol.assignment[w] for w in ("b1", "b2", "b3")}
    assert len(a_mf) == 1 and len(b_mf) == 1 and a_mf != b_mf


def test_manifold_accounts_for_flowline_to_free_host():
    sol = optimize_layout(_two_clusters(), n_manifolds=2)
    # For cluster A the four connections intersect at (0.5, 0.5).
    assert sol.manifolds[sol.assignment["a1"]] == pytest.approx((0.5, 0.5))


def test_each_well_assigned_to_nearest_manifold():
    sol = optimize_layout(_two_clusters(), n_manifolds=2)
    for w in _two_clusters():
        assigned = sol.manifolds[sol.assignment[w.id]]
        nearest = min(
            sol.manifolds.values(), key=lambda p: math.hypot(w.x - p[0], w.y - p[1])
        )
        assert math.isclose(
            math.hypot(w.x - assigned[0], w.y - assigned[1]),
            math.hypot(w.x - nearest[0], w.y - nearest[1]),
        )


# --------------------------------------------------------------------------- #
# Objective: optimization beats the naive baseline
# --------------------------------------------------------------------------- #
def test_two_manifolds_reduce_total_length_vs_one():
    wells = _two_clusters()
    one = optimize_layout(wells, n_manifolds=1).total_length_km
    two = optimize_layout(wells, n_manifolds=2).total_length_km
    assert two < one


def test_improvement_vs_naive_positive_for_clustered_field():
    assert improvement_vs_naive(_two_clusters(), n_manifolds=2) > 0.0


def test_naive_is_single_manifold():
    sol = naive_layout(_two_clusters())
    assert sol.n_manifolds == 1
    assert len(set(sol.assignment.values())) == 1


# --------------------------------------------------------------------------- #
# Host handling
# --------------------------------------------------------------------------- #
def test_given_host_is_used():
    sol = optimize_layout(_two_clusters(), n_manifolds=2, host=(5.0, 50.0))
    assert sol.host == (5.0, 50.0)


def test_standalone_host_at_manifolds_centroid():
    sol = optimize_layout(_two_clusters(), n_manifolds=2)
    cx = sum(p[0] for p in sol.manifolds.values()) / len(sol.manifolds)
    cy = sum(p[1] for p in sol.manifolds.values()) / len(sol.manifolds)
    assert math.isclose(sol.host[0], cx) and math.isclose(sol.host[1], cy)


# --------------------------------------------------------------------------- #
# Robustness + determinism
# --------------------------------------------------------------------------- #
def test_empty_wells_is_graceful():
    sol = optimize_layout([], n_manifolds=3)
    assert isinstance(sol, LayoutSolution) and sol.n_manifolds == 0


def test_n_manifolds_capped_at_well_count():
    sol = optimize_layout([Well("a", 0, 0), Well("b", 1, 1)], n_manifolds=5)
    assert sol.n_manifolds == 2


def test_deterministic_same_wells_same_solution():
    wells = _two_clusters()
    a = optimize_layout(wells, n_manifolds=2)
    b = optimize_layout(wells, n_manifolds=2)
    assert a.manifolds == b.manifolds
    assert a.assignment == b.assignment
    assert a.total_length_km == b.total_length_km


def test_single_manifold_minimizes_length():
    wells = [Well("a", 0, 0), Well("b", 0.1, 0), Well("c", 0.8, 0)]
    sol = optimize_layout(wells)
    assert sol.total_length_km == 0.8
    assert sol.manifolds["mf-1"] == pytest.approx((0.1, 0))
    assert sol.host == sol.manifolds["mf-1"]


def test_fixed_host_is_part_of_length_objective():
    wells = [Well("a", 0, 0), Well("b", 2, 0), Well("c", 0, 2)]
    sol = optimize_layout(wells, host=(2, 2))
    assert sol.manifolds["mf-1"] == pytest.approx((1, 1))
    assert sol.total_length_km == pytest.approx(4 * math.sqrt(2))


def test_duplicate_well_ids_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        optimize_layout([Well("A", 0, 0), Well("A", 10, 0)], 2, host=(0, 0))


def test_slow_approach_to_optimal_well():
    wells = [
        Well("A", 3.6, 3.7),
        Well("B", -6.0, -5.9),
        Well("C", 4.2, 0.4),
        Well("D", -3.8, -3.9),
    ]
    # At D the other unit directions sum to (0.838501, 0.517242).
    # Their norm is less than one, so D can cancel the residual.
    sol = optimize_layout(wells)
    assert sol.manifolds["mf-1"] == (-3.8, -3.9)
    assert sol.total_length_km == 22.663159  # sqrt(112.52) + sqrt(8.84) + sqrt(82.49)


def test_balanced_directions_at_a_well_on_a_diagonal():
    # From the first well, (2.4, 1.8) and (-0.8, -0.6) are opposite.
    # The fourth connection contributes exactly one unit of residual.
    points = [(3.1, -1.6), (5.5, 0.2), (2.3, -2.2), (-3.6, 1.5)]
    assert _geometric_median(points) == points[0]


def test_median_escapes_centroid_near_nonoptimal_well():
    # The centroid is just 8e-9 km from the origin. At (0.1, 0) the
    # vertical components cancel and the horizontal sum is 2(0.6 - 0.1) - 1.
    offset = 1.7 - 2e-8
    height = offset * math.sqrt(99)
    points = [
        (0, 0),
        (1.6, 2),
        (1.6, -2),
        (0.1 - offset, height),
        (0.1 - offset, -height),
    ]
    sol = optimize_layout([Well(str(i), *p) for i, p in enumerate(points)])
    assert sol.host == pytest.approx((0.1, 0), abs=1e-10)
    assert sol.total_length_km == round(0.1 + 2 * 2.5 + 2 * 10 * offset, 6)


def test_elongated_layout_attains_both_diagonal_lengths():
    # The two straight diagonals give a lower bound attained where
    # y = 0.03x and y = 0.1 - 0.01x intersect.
    wells = [Well("A", 0, 0), Well("B", 10, 0), Well("C", 0, 0.1)]
    sol = optimize_layout(wells, host=(10, 0.3))
    manifold = sol.manifolds["mf-1"]
    assert manifold == pytest.approx((2.5, 0.075), abs=1e-10)
    assert math.dist(manifold, sol.host) == pytest.approx(math.hypot(7.5, 0.225))
    assert sol.total_length_km == round(math.sqrt(100.09) + math.sqrt(100.01), 6)


@pytest.mark.parametrize("vertical", [False, True])
def test_narrow_diagonals_keep_their_intersection(vertical):
    # The horizontal unit components round to +/-1 before cancellation.
    points = [(0, 0), (10, 0), (0, 1e-8), (10, 3e-8)]
    expected = (2.5, 7.5e-9)
    if vertical:
        points = [(y, x) for x, y in points]
        expected = expected[::-1]
    assert _geometric_median(points) == pytest.approx(expected, abs=1e-12)


def test_median_promotes_numpy_integers_before_arithmetic():
    x = np.int32(2_000_000_000)
    y = np.float32(1)
    points = [(x, y), (x + np.int32(2), y), (x + np.int32(4), y)]
    assert _geometric_median(points) == (2_000_000_002, 1)


def test_near_coincident_centroid_is_not_the_median():
    # The first centroid rounds one ulp above D. C is the middle of five endpoints.
    for d, length in [(2.6, 10.9), (2.601, 10.901)]:
        wells = [
            Well("A", 0.1, 0),
            Well("B", 0.4, 0),
            Well("C", 1.1, 0),
            Well("D", d, 0),
        ]
        sol = optimize_layout(wells, host=(8.8, 0))
        assert sol.total_length_km == length
        assert sol.manifolds["mf-1"] == pytest.approx((1.1, 0))


def test_near_coincident_centroid_off_axis():
    # At C the four other unit directions sum to a vector of norm < 1.
    wells = [
        Well("A", 0.1, 1),
        Well("B", 0.4, -1),
        Well("C", 1.1, 0),
        Well("D", 2.6, 0),
    ]
    sol = optimize_layout(wells, host=(8.8, 0))
    assert sol.manifolds["mf-1"] == pytest.approx((1.1, 0))
    assert sol.total_length_km == round(
        math.sqrt(2) + math.hypot(0.7, 1) + 1.5 + 7.7, 6
    )


def test_near_coincident_repeated_wells_count_separately():
    xs = [0.1, 0.4, 1.1, 2.6, 1.1, 2.6]
    sol = optimize_layout(
        [Well(str(i), x, 0) for i, x in enumerate(xs)], host=(10.3, 0)
    )
    # At 2.6 the imbalance is 4 - 1, too much for two coincident wells.
    assert sol.total_length_km == 13.9
    assert sol.manifolds["mf-1"] == pytest.approx((1.1, 0))


def test_close_distinct_points_preserve_the_majority_at_zero():
    points = [(0, 0)] * 3 + [(1e-12, 0), (2e-12, 0)]
    assert _geometric_median(points) == (0, 0)


def test_numpy_integer_coordinates_do_not_overflow_in_centroid():
    wells = [
        Well("A", np.int32(2_000_000_000), 0),
        Well("B", np.int32(2_000_000_002), 0),
    ]
    sol = optimize_layout(wells, n_manifolds=np.int32(1), max_iterations=np.int32(2))
    assert sol.total_length_km == 2
    assert sol.host == (2_000_000_001, 0)


_INVALID_SCALARS = (
    True,
    np.bool_(False),
    np.ma.masked,
    np.ma.array(1, mask=True),
    math.nan,
    math.inf,
    -math.inf,
    None,
    timedelta(days=1),
    np.timedelta64(1, "ns"),
    datetime(2020, 1, 1),
    date(2020, 1, 1),
    time(1),
    np.datetime64("2020-01-01"),
    1 + 0j,
    np.complex64(1),
    "",
    "  ",
)


@pytest.mark.parametrize("axis", [0, 1])
def test_reject_invalid_coordinates_even_with_a_whole_axis_missing(axis):
    for value in (*_INVALID_SCALARS, "bad", "1"):
        point = (value, 0) if axis == 0 else (0, value)
        with pytest.raises(ValueError, match="coordinate"):
            optimize_layout([Well("A", *point), Well("B", *point)])
        with pytest.raises(ValueError, match="host"):
            optimize_layout([], host=point)
        with pytest.raises(ValueError, match="coordinate"):
            _geometric_median([point])


@pytest.mark.parametrize("name", ["n_manifolds", "max_iterations"])
def test_reject_invalid_counts_before_empty_layout(name):
    for value in (*_INVALID_SCALARS, "bad", "1", 0, -1, 1.5, 1.0):
        with pytest.raises(ValueError, match=name):
            optimize_layout([], **{name: value})


def test_reject_malformed_layout_inputs():
    for value in (*_INVALID_SCALARS, (1,), (1, 2, 3)):
        with pytest.raises(ValueError, match="well"):
            optimize_layout([Well(value, 0, 0)])
        with pytest.raises(ValueError, match="well"):
            optimize_layout(value)
        with pytest.raises(ValueError, match="point"):
            _geometric_median([value])
        if value is not None:
            with pytest.raises(ValueError, match="host"):
                optimize_layout([], host=value)
    with pytest.raises(ValueError, match="point"):
        _geometric_median([])
