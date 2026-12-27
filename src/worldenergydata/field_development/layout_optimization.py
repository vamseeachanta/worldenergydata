# ABOUTME: Optimize manifold/host placement to minimize flowline length.
# ABOUTME: Issue #579 (epic #567) — deterministic k-medians clustering, zero deps.
"""
worldenergydata.field_development.layout_optimization
=====================================================

Computes an *optimized* subsea field layout: given real well coordinates, where
should the manifold(s) and host sit so total **flowline + jumper length** is
minimized? This is the inverse of the plan-view renderer (#573), which *draws*
given coordinates — here we *compute* them.

Approach (after "A framework for early-stage automated layout design of subsea
production systems", Ocean Engineering 2024): cluster wells into drill
centers / manifolds, then alternate geometric median updates of the manifolds
and free host. This is a local search for multiple manifolds. The
objective is the sum of tree→manifold jumpers plus manifold→host flowlines —
length is a direct CAPEX driver (flowline steel scales with metres laid).

**Deterministic**: the clustering uses farthest-point seeding (ties broken by
well id) and median updates — the same wells always yield the same layout, so
it is reproducible and testable, and feeds the renderer without randomness.

Keep this out of v1 of the visual pipeline (the deterministic renderer must be
trusted first); it is an optional Phase-2 module. Constraints like a per-manifold
well cap are noted but not enforced in this first cut.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Well:
    """A well with a real seabed coordinate (km, any consistent planar frame)."""

    id: str
    x: float
    y: float


@dataclass
class LayoutSolution:
    """An optimized layout: manifold positions, assignments, host, total length."""

    manifolds: dict[str, tuple[float, float]] = field(default_factory=dict)
    assignment: dict[str, str] = field(default_factory=dict)  # well id -> manifold id
    host: tuple[float, float] = (0.0, 0.0)
    total_length_km: float = 0.0
    n_manifolds: int = 0


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _centroid(points: list[tuple[float, float]]) -> tuple[float, float]:
    n = len(points)
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n)


def _geometric_median(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Minimize summed distances by modified Weiszfeld iteration."""
    x, y = _centroid(points)
    if len(points) <= 2:
        return x, y
    for _ in range(256):
        dx = dy = weight = 0.0
        coincident = 0
        for px, py in points:
            distance = math.hypot(px - x, py - y)
            if distance == 0:
                coincident += 1
                continue
            dx += (px - x) / distance
            dy += (py - y) / distance
            weight += 1 / distance
        # At a sample point each coincident observation can cancel one
        # unit of the remaining gradient. Only move by the excess.
        norm = math.hypot(dx, dy)
        if norm <= coincident:
            break
        step = (1 - coincident / norm) / weight
        x += step * dx
        y += step * dy
        if step * norm < 1e-10:
            break
    return x, y


def _seed_centroids(wells: list[Well], k: int) -> list[tuple[float, float]]:
    """Deterministic farthest-point seeding (k-means++ without randomness)."""
    pts = {w.id: (w.x, w.y) for w in wells}
    all_pts = [(w.x, w.y) for w in wells]
    # First seed: the well nearest the global centroid (ties → lowest id).
    g = _centroid(all_pts)
    first = min(wells, key=lambda w: (_dist((w.x, w.y), g), w.id))
    seeds = [(first.x, first.y)]
    while len(seeds) < k:
        # Add the well farthest from its nearest existing seed (ties → lowest id).
        nxt = max(
            wells,
            key=lambda w: (min(_dist(pts[w.id], s) for s in seeds), w.id),
        )
        seeds.append((nxt.x, nxt.y))
    return seeds


def optimize_layout(
    wells: list[Well],
    n_manifolds: int = 1,
    host: tuple[float, float] | None = None,
    max_iterations: int = 50,
) -> LayoutSolution:
    """Place ``n_manifolds`` manifolds (+ host) to minimize total flowline length.

    Args:
        wells: Wells with seabed coordinates.
        n_manifolds: Number of manifolds / drill centers to place.
        host: Fixed host position (e.g. an existing tieback host). If None, a
            standalone host is placed at the manifolds' geometric median.
        max_iterations: Assignment and placement iteration cap.

    Returns:
        A :class:`LayoutSolution`.
    """
    # A NaN or negative count was clamped to one manifold or no iterations.
    for name, value in (
        ("n_manifolds", n_manifolds),
        ("max_iterations", max_iterations),
    ):
        if not (value == value and value >= 1):
            raise ValueError(f"{name} must be at least 1, got {value}")
    if not wells:
        return LayoutSolution(host=host or (0.0, 0.0), n_manifolds=0)
    if len({w.id for w in wells}) != len(wells):
        raise ValueError("duplicate well id")
    k = max(1, min(n_manifolds, len(wells)))
    mids = [f"mf-{i + 1}" for i in range(k)]
    centers = _seed_centroids(wells, k)
    host_pos = host
    assignment: dict[str, int] = {}
    for _ in range(max_iterations):
        new_assign = {
            w.id: min(range(k), key=lambda c: _dist((w.x, w.y), centers[c]))
            for w in wells
        }
        previous = centers.copy()
        for c in range(k):
            members = [(w.x, w.y) for w in wells if new_assign[w.id] == c]
            if not members:
                continue
            # With one free manifold the host can coincide at no cost.
            # For one well, the well itself minimizes well-to-host length.
            if (
                host_pos is not None
                and (host is not None or k > 1)
                and len(members) > 1
            ):
                members.append(host_pos)
            centers[c] = _geometric_median(members)
        if host is None:
            host_pos = _geometric_median(centers)
        if new_assign == assignment and all(
            _dist(a, b) < 1e-9 for a, b in zip(previous, centers)
        ):
            break
        assignment = new_assign

    manifolds = dict(zip(mids, centers))
    jumpers = sum(_dist((w.x, w.y), manifolds[mids[assignment[w.id]]]) for w in wells)
    flowlines = sum(_dist(pos, host_pos) for pos in manifolds.values())
    return LayoutSolution(
        manifolds=manifolds,
        assignment={w.id: mids[assignment[w.id]] for w in wells},
        host=host_pos,
        total_length_km=round(jumpers + flowlines, 6),
        n_manifolds=k,
    )


def naive_layout(
    wells: list[Well], host: tuple[float, float] | None = None
) -> LayoutSolution:
    """Baseline: a single optimized manifold (no clustering)."""
    return optimize_layout(wells, n_manifolds=1, host=host)


def improvement_vs_naive(
    wells: list[Well], n_manifolds: int, host: tuple[float, float] | None = None
) -> float:
    """Fractional reduction in total length vs the single-manifold baseline."""
    base = naive_layout(wells, host=host).total_length_km
    opt = optimize_layout(wells, n_manifolds=n_manifolds, host=host).total_length_km
    if base == 0:
        return 0.0
    return round((base - opt) / base, 6)
