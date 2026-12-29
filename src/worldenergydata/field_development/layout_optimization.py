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
from collections import Counter
from dataclasses import dataclass, field
from numbers import Integral, Real

from worldenergydata.field_development.site_environment import _finite_number, _has_text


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
    """Minimize total distance for a nonempty list of (x, y) tuples in km.

    Accept finite Python or NumPy integer and floating scalars. Reject booleans,
    masked entries, dates, durations, complex values, missing values and text.
    Each repeated point represents a separate connection.
    """
    if not isinstance(points, list) or not points:
        raise ValueError("expected a nonempty list of points")
    for point in points:
        if not isinstance(point, tuple) or len(point) != 2:
            raise ValueError("each point must have two finite coordinates")
        for v in point:
            if isinstance(v, Real) and hasattr(v, "dtype") and v.dtype.kind in "iuf":
                v = float(v)
            if not _finite_number(v):
                raise ValueError("each point must have two finite coordinates")
    points = [(float(x), float(y)) for x, y in points]
    if len(points) <= 2:
        return _centroid(points)

    xs, ys = zip(*points)
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    swap = top - bottom > right - left
    if swap:
        points = [(y, x) for x, y in points]
        left, right, bottom, top = bottom, top, left, right

    # At a connection each coincident point can cancel one unit of the
    # remaining gradient. Check this directly, even far from the centroid.
    counts = Counter(points)
    for (x, y), count in counts.items():
        directions = []
        for px, py in points:
            dx, dy = px - x, py - y
            distance = math.hypot(dx, dy)
            if distance:
                directions.append((dx / distance, dy / distance))
        gx = math.fsum(u for u, _ in directions)
        gy = math.fsum(v for _, v in directions)
        # Allow one rounding step at equality for opposing unit vectors.
        if math.hypot(gx, gy) <= math.nextafter(count, math.inf):
            return (y, x) if swap else (x, y)

    # Minimize along each vertical line. The resulting minimum is convex
    # in x, with slope given by the horizontal component of the gradient.
    # Both brackets shrink until the slope vanishes or no float lies between.
    while True:
        x = left / 2 + right / 2
        low, high = bottom, top
        while True:
            y = low / 2 + high / 2
            slope = math.fsum(
                (y - py) / math.hypot(x - px, y - py) for px, py in points if py != y
            )
            if y in (low, high) or abs(slope) <= counts[x, y]:
                break
            if slope < 0:
                low = y
            else:
                high = y

        # Along the longer axis, opposite directions can round to +/-1.
        # Sum their small corrections separately using 1-|u| = v²/(1+|u|).
        terms = []
        for px, py in points:
            if px == x:
                continue
            distance = math.hypot(x - px, y - py)
            u, v = (x - px) / distance, (y - py) / distance
            if abs(u) > abs(v):
                sign = math.copysign(1.0, u)
                terms.extend((sign, -sign * v * v / (1 + abs(u))))
            else:
                terms.append(u)
        slope = math.fsum(terms)
        if x in (left, right) or slope == 0:
            return (y, x) if swap else (x, y)
        if slope < 0:
            left = x
        else:
            right = x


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
        wells: List or tuple of wells with unique nonblank string IDs. Well
            and host coordinates are finite Python or NumPy integer or floating
            scalars in km. Booleans, masked values, times and text are invalid.
        n_manifolds: Positive Python or NumPy integer, capped at the well count.
        host: Fixed (x, y) pair or None for a free host at the manifolds' median.
        max_iterations: Positive Python or NumPy integer assignment iteration cap.

    Returns:
        A :class:`LayoutSolution`.
    """
    for name, value in (
        ("n_manifolds", n_manifolds),
        ("max_iterations", max_iterations),
    ):
        # NumPy timedelta64 is Integral but has dtype kind 'm'.
        if (
            isinstance(value, Integral)
            and hasattr(value, "dtype")
            and value.dtype.kind in "iu"
        ):
            value = int(value)
        if not isinstance(value, int) or not _finite_number(value) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(wells, (list, tuple)) or not all(
        isinstance(w, Well) and _has_text(w.id) for w in wells
    ):
        raise ValueError("expected wells with nonblank string IDs")
    if host is not None and (not isinstance(host, (tuple, list)) or len(host) != 2):
        raise ValueError("host must have two coordinates")

    # Convert before summing or subtracting to avoid fixed-width integer overflow.
    positions = [("well", (w.x, w.y)) for w in wells]
    if host is not None:
        positions.append(("host", host))
    for label, point in positions:
        for v in point:
            if isinstance(v, Real) and hasattr(v, "dtype") and v.dtype.kind in "iuf":
                v = float(v)
            if not _finite_number(v):
                raise ValueError(f"{label} coordinates must be finite numbers")
    wells = [Well(w.id, float(w.x), float(w.y)) for w in wells]
    if host is not None:
        host = (float(host[0]), float(host[1]))
    if not wells:
        return LayoutSolution(host=host or (0.0, 0.0), n_manifolds=0)
    if len({w.id for w in wells}) != len(wells):
        raise ValueError("duplicate well id")
    k = min(int(n_manifolds), len(wells))
    mids = [f"mf-{i + 1}" for i in range(k)]
    centers = _seed_centroids(wells, k)
    host_pos = host
    assignment: dict[str, int] = {}
    for _ in range(int(max_iterations)):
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
