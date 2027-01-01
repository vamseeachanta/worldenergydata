# ABOUTME: Precomputed recommendation grid for the interactive HTML playbook.
# ABOUTME: Issue #644 (epic #567) — mesh recommend() offline; sliders select mesh points.
"""
worldenergydata.field_development.interactive_grid
==================================================

The interactive playbook (issue #644) is a single static HTML file with **no
server and no CDN**: the recommendation engine cannot run in the browser, so it
is run *offline* over a parameter mesh and the results are embedded as JSON. The
browser offers only mesh coordinates. Python callers can also supply off-grid
values, which require the engine to check the exact depth and warning thresholds.

A :class:`Grid` covers one ``(region, fluid)`` combination over four numeric
axes — ``water_depth_m``, ``recoverable_reserves_mmboe``, ``distance_to_host_km``
(tieback), and ``num_wells``. Region and fluid are dropdowns in the UI; the build
script builds one grid per combination.

Outcome cells are **deduplicated**: many mesh points share the same ranked
shortlist (rationale/warnings only change at threshold crossings), so the grid
stores a small table of unique cells plus an integer index — keeping the embedded
JSON small enough for a self-contained file.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from numbers import Real
from typing import Optional

from worldenergydata.field_development.enums import FluidType
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.recommendation import (
    CriteriaWeights,
    ScoredConcept,
    Thresholds,
    recommend,
)

# Default mesh axes. Chosen to bracket each concept's sweet-spot depth band and
# the engine's decision thresholds (tieback marginal = 50 MMboe, tieback pivot =
# 60 km, NUI max wells = 6) so the grid resolves the key transitions.
DEFAULT_DEPTHS: tuple[float, ...] = (
    0.0,
    100.0,
    300.0,
    600.0,
    900.0,
    1300.0,
    1500.0,
    1800.0,
    2200.0,
    2600.0,
    3000.0,
)
DEFAULT_RESERVES: tuple[float, ...] = (10.0, 50.0, 150.0, 400.0, 800.0)
DEFAULT_TIEBACKS: tuple[float, ...] = (0.0, 20.0, 60.0, 120.0, 200.0)
DEFAULT_WELLS: tuple[int, ...] = (1, 4, 8, 16, 30)

# How many ranked concepts to keep per cell (recommended + shortlist).
TOP_N = 3


@dataclass(frozen=True)
class Grid:
    """A precomputed recommendation mesh for one ``(region, fluid)`` pair.

    ``index`` is a 4-D nested list ``[depth][reserves][tieback][wells]`` of
    integer ids into ``cells`` (the deduplicated outcome table). Each cell is a
    dict ``{"top": [<scored concept dict>, ...]}`` with the top-``TOP_N`` ranked
    concepts (the first is the recommendation).
    """

    region: Optional[str]
    fluid: Optional[str]
    depths: tuple[float, ...]
    reserves: tuple[float, ...]
    tiebacks: tuple[float, ...]
    wells: tuple[int, ...]
    cells: list[dict] = field(default_factory=list)
    index: list = field(default_factory=list)
    weights: Optional[CriteriaWeights] = None
    thresholds: Optional[Thresholds] = None


def _make_concept(
    region: Optional[str],
    fluid: Optional[FluidType],
    depth: float,
    reserves: float,
    tieback: float,
    wells: int,
) -> FieldConcept:
    """Build the :class:`FieldConcept` for one mesh point.

    A ``tieback`` of 0 means *no reachable host* (standalone field), so
    ``distance_to_host_km`` is left ``None`` — which makes the subsea-tieback
    concept infeasible, exactly as the engine intends. A positive tieback sets
    the distance and leaves host spare capacity unknown (treated as possible).
    """
    return FieldConcept(
        name="grid-point",
        region=region or None,
        fluid_type=fluid,
        water_depth_m=depth,
        recoverable_reserves_mmboe=reserves,
        distance_to_host_km=(tieback if tieback > 0 else None),
        num_wells=wells,
    )


def _scored_to_dict(s: ScoredConcept) -> dict:
    """Serialize one ranked concept to a compact, JSON-safe dict."""
    return {
        "concept": s.concept_type.value,
        "score": s.total_score,
        "tree": s.tree_type.value,
        "topology": s.topology.value if s.topology is not None else None,
        "processing": list(s.processing),
        "rationale": list(s.rationale),
        "warnings": list(s.warnings),
    }


def _cell_for(
    region: Optional[str],
    fluid: Optional[FluidType],
    depth: float,
    reserves: float,
    tieback: float,
    wells: int,
    weights: Optional[CriteriaWeights],
    thresholds: Optional[Thresholds],
) -> dict:
    """Run :func:`recommend` for one mesh point and build its outcome cell."""
    concept = _make_concept(region, fluid, depth, reserves, tieback, wells)
    scored = recommend(concept, weights=weights, thresholds=thresholds, top_n=TOP_N)
    return {"top": [_scored_to_dict(s) for s in scored]}


def build_recommendation_grid(
    region: Optional[str] = None,
    fluid: Optional[FluidType] = None,
    depths: tuple[float, ...] = DEFAULT_DEPTHS,
    reserves: tuple[float, ...] = DEFAULT_RESERVES,
    tiebacks: tuple[float, ...] = DEFAULT_TIEBACKS,
    wells: tuple[int, ...] = DEFAULT_WELLS,
    weights: Optional[CriteriaWeights] = None,
    thresholds: Optional[Thresholds] = None,
) -> Grid:
    """Precompute the recommendation mesh for one ``(region, fluid)`` pair.

    Runs :func:`recommend` over the cartesian product of the four numeric axes,
    deduplicating identical outcome cells. The result is fully deterministic:
    the same arguments always yield byte-identical :func:`export_grid_json`.

    Args:
        region: Region/country string fed to the basin prior (``None`` = unknown).
        fluid: Reservoir fluid (affects the processing overlay, not the ranking).
        depths, reserves, tiebacks, wells: Sorted-ascending mesh axes.
        weights, thresholds: Engine overrides (defaults match :func:`recommend`).

    Returns:
        A :class:`Grid` with a deduplicated ``cells`` table and a 4-D ``index``.

    Raises:
        ValueError: If an axis value is missing or negative, or an axis is not
            ascending.
    """
    for name, axis in (
        ("depths", depths),
        ("reserves", reserves),
        ("tiebacks", tiebacks),
        ("wells", wells),
    ):
        for i, value in enumerate(axis):
            if isinstance(value, bool) or not (math.isfinite(value) and value >= 0):
                raise ValueError(
                    f"{name}[{i}] must be finite and nonnegative, got {value}"
                )
        if any(b < a for a, b in zip(axis, axis[1:])):
            raise ValueError(f"{name} must be sorted ascending")
    cells: list[dict] = []
    cell_ids: dict[str, int] = {}
    index: list = []

    for d in depths:
        d_block = []
        for r in reserves:
            r_block = []
            for t in tiebacks:
                t_block = []
                for w in wells:
                    cell = _cell_for(region, fluid, d, r, t, w, weights, thresholds)
                    key = json.dumps(cell, sort_keys=True, separators=(",", ":"))
                    cid = cell_ids.get(key)
                    if cid is None:
                        cid = len(cells)
                        cell_ids[key] = cid
                        cells.append(cell)
                    t_block.append(cid)
                r_block.append(t_block)
            d_block.append(r_block)
        index.append(d_block)

    return Grid(
        region=region or None,
        fluid=fluid.value if isinstance(fluid, FluidType) else fluid,
        depths=tuple(depths),
        reserves=tuple(reserves),
        tiebacks=tuple(tiebacks),
        wells=tuple(wells),
        cells=cells,
        index=index,
        weights=weights,
        thresholds=thresholds,
    )


def interpolate_nearest_recommendation(
    grid: Grid,
    depth: float,
    reserves: float,
    tieback: float,
    wells: float,
    k: int = 1,
) -> dict:
    """Return the cached cell for exact hits and score off-grid queries directly.

    Only k=1 is supported. A nearby cell may cross a feasibility or warning
    threshold, even when it is the closest point on every axis.
    """
    if k != 1:
        raise NotImplementedError("only k=1 (nearest-point) lookup is supported")
    for value in (depth, reserves, tieback, wells):
        if (
            not isinstance(value, Real)
            or isinstance(value, bool)
            or not math.isfinite(value)
        ):
            raise ValueError("query coordinates must be finite numbers")
    try:
        di = grid.depths.index(depth)
        ri = grid.reserves.index(reserves)
        ti = grid.tiebacks.index(tieback)
        wi = grid.wells.index(wells)
    except ValueError:
        return _cell_for(
            grid.region,
            FluidType(grid.fluid) if grid.fluid else None,
            depth,
            reserves,
            tieback,
            wells,
            grid.weights,
            grid.thresholds,
        )
    return grid.cells[grid.index[di][ri][ti][wi]]


def grid_to_dict(grid: Grid) -> dict:
    """Plain-dict view of a grid (axes + deduped cells + integer index)."""
    return {
        "region": grid.region,
        "fluid": grid.fluid,
        "axes": {
            "depth": list(grid.depths),
            "reserves": list(grid.reserves),
            "tieback": list(grid.tiebacks),
            "wells": list(grid.wells),
        },
        "cells": grid.cells,
        "index": grid.index,
    }


def export_grid_json(grid: Grid) -> str:
    """Serialize a grid to compact, deterministic JSON (stable byte output)."""
    return json.dumps(grid_to_dict(grid), sort_keys=True, separators=(",", ":"))
