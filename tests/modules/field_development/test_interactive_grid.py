# ABOUTME: Tests for the precomputed recommendation grid (issue #644).
# ABOUTME: Determinism, coverage, validator bounds, exact-match == recommend().
"""Tests for ``worldenergydata.field_development.interactive_grid``."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from worldenergydata.field_development.enums import ConceptType, FluidType
from worldenergydata.field_development.interactive_grid import (
    DEFAULT_DEPTHS,
    DEFAULT_RESERVES,
    DEFAULT_TIEBACKS,
    DEFAULT_WELLS,
    build_recommendation_grid,
    export_grid_json,
    interpolate_nearest_recommendation,
)
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.recommendation import Thresholds, recommend

_BUILD = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "field_development"
    / "build_interactive_playbook.py"
)


def _load_build_module():
    spec = importlib.util.spec_from_file_location("build_playbook", _BUILD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------- #
# Determinism
# --------------------------------------------------------------------------- #
def test_grid_build_is_deterministic_bytes():
    a = export_grid_json(build_recommendation_grid(region="us", fluid=FluidType.OIL))
    b = export_grid_json(build_recommendation_grid(region="us", fluid=FluidType.OIL))
    assert a == b


def test_exported_json_parses_and_has_shape():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    doc = json.loads(export_grid_json(grid))
    assert set(doc) == {"region", "fluid", "axes", "cells", "index"}
    assert set(doc["axes"]) == {"depth", "reserves", "tieback", "wells"}
    # index is 4-D with the axis lengths.
    assert len(doc["index"]) == len(DEFAULT_DEPTHS)
    assert len(doc["index"][0]) == len(DEFAULT_RESERVES)
    assert len(doc["index"][0][0]) == len(DEFAULT_TIEBACKS)
    assert len(doc["index"][0][0][0]) == len(DEFAULT_WELLS)


def test_cells_are_deduplicated():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    n_points = (
        len(DEFAULT_DEPTHS)
        * len(DEFAULT_RESERVES)
        * len(DEFAULT_TIEBACKS)
        * len(DEFAULT_WELLS)
    )
    # Dedup must collapse the mesh well below the raw point count.
    assert len(grid.cells) < n_points
    # Every index entry references a real cell.
    for d_block in grid.index:
        for r_block in d_block:
            for t_block in r_block:
                for cid in t_block:
                    assert 0 <= cid < len(grid.cells)


# --------------------------------------------------------------------------- #
# Coverage — the grid's recommendations span the depth-banded archetypes
# --------------------------------------------------------------------------- #
def _recommended_concepts(grid) -> set[str]:
    return {cell["top"][0]["concept"] for cell in grid.cells if cell["top"]}


def test_shallow_recommends_fixed_jacket():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    # Shallow water, scale beyond NUI's niche -> fixed jacket.
    cell = interpolate_nearest_recommendation(
        grid, depth=80.0, reserves=150.0, tieback=0.0, wells=8
    )
    assert cell["top"][0]["concept"] == ConceptType.FIXED_JACKET.value


def test_ultradeep_floater_family_covered():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    recs = _recommended_concepts(grid)
    # A GoM grid must surface the moored-floater family across its depth range.
    assert ConceptType.SPAR.value in recs
    assert recs & {
        ConceptType.SEMISUB_FPS.value,
        ConceptType.SPAR.value,
        ConceptType.TLP.value,
    }


def test_grid_covers_multiple_distinct_concepts():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    assert len(_recommended_concepts(grid)) >= 3


# --------------------------------------------------------------------------- #
# Exact-match lookup == recommend()
# --------------------------------------------------------------------------- #
def test_exact_match_lookup_equals_recommend():
    region, fluid = "us", FluidType.OIL
    grid = build_recommendation_grid(region=region, fluid=fluid)
    depth, reserves, tieback, wells = 1300.0, 400.0, 60.0, 8
    cell = interpolate_nearest_recommendation(grid, depth, reserves, tieback, wells)
    direct = recommend(
        FieldConcept(
            name="x",
            region=region,
            fluid_type=fluid,
            water_depth_m=depth,
            recoverable_reserves_mmboe=reserves,
            distance_to_host_km=tieback,
            num_wells=wells,
        ),
        top_n=3,
    )
    assert cell["top"][0]["concept"] == direct[0].concept_type.value
    assert cell["top"][0]["score"] == direct[0].total_score
    assert [c["concept"] for c in cell["top"]] == [s.concept_type.value for s in direct]


def test_tieback_zero_excludes_subsea_tieback():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    # No reachable host -> subsea tieback is infeasible at that point.
    cell = interpolate_nearest_recommendation(
        grid, depth=1300.0, reserves=50.0, tieback=0.0, wells=4
    )
    concepts = {c["concept"] for c in cell["top"]}
    assert ConceptType.SUBSEA_TIEBACK.value not in concepts


# --------------------------------------------------------------------------- #
# Bounds respect the FieldConcept validators
# --------------------------------------------------------------------------- #
def test_default_axes_are_within_validator_bounds():
    # Building the default grid must never raise a FieldConcept ValidationError.
    grid = build_recommendation_grid(region="brazil", fluid=FluidType.GAS)
    assert grid.cells  # non-empty


def test_axes_are_non_negative():
    for axis in (DEFAULT_DEPTHS, DEFAULT_RESERVES, DEFAULT_TIEBACKS):
        assert all(v >= 0 for v in axis)
    assert all(w >= 1 for w in DEFAULT_WELLS)


# --------------------------------------------------------------------------- #
# Nearest-neighbour edge cases
# --------------------------------------------------------------------------- #
def test_lookup_beyond_last_tieback_checks_hard_limit():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    with pytest.raises(ValueError):
        interpolate_nearest_recommendation(grid, -500, -10, -10, 0)
    assert not interpolate_nearest_recommendation(grid, 99999, 99999, 99999, 99999)[
        "top"
    ]
    top = interpolate_nearest_recommendation(grid, 1300, 50, 201, 4)["top"]
    assert top and all(c["concept"] != ConceptType.SUBSEA_TIEBACK.value for c in top)


def test_k_greater_than_one_not_implemented():
    grid = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    with pytest.raises(NotImplementedError):
        interpolate_nearest_recommendation(grid, 1000, 100, 30, 8, k=2)


# --------------------------------------------------------------------------- #
# Integration — the playbook HTML builds and its embedded JSON is valid
# --------------------------------------------------------------------------- #
@pytest.mark.slow
def test_playbook_html_builds(tmp_path, monkeypatch):
    mod = _load_build_module()
    out = tmp_path / "playbook.html"
    monkeypatch.setattr(mod, "OUT", out)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    path = mod.main()
    assert path.exists()
    html = path.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert path.stat().st_size < 5 * 1024 * 1024  # under the 5 MB cap


@pytest.mark.nightly_only  # 9.5 s in the 4-worker run (c129); renders the whole page
def test_embedded_json_blocks_parse():
    mod = _load_build_module()
    html = mod.render_html()
    for block_id in ("grids", "svgs", "labels"):
        m = re.search(
            rf'<script type="application/json" id="{block_id}">(.*?)</script>',
            html,
            re.DOTALL,
        )
        assert m, f"missing embedded block {block_id}"
        # The embed escapes '<' as \\u003c; JSON.parse / json.loads handle it.
        doc = json.loads(m.group(1))
        assert doc
    # A real grid is reachable in the embedded structure.
    grids = json.loads(
        re.search(
            r'<script type="application/json" id="grids">(.*?)</script>',
            html,
            re.DOTALL,
        ).group(1)
    )
    for name, axis in grids["us"]["oil"]["axes"].items():
        assert f'id="{name}" min="0" max="{len(axis)-1}" step="1"' in html


@pytest.mark.slow
def test_html_is_deterministic_with_pinned_date(monkeypatch):
    mod = _load_build_module()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    assert mod.render_html() == mod.render_html()


def test_fluid_does_not_change_ranking():
    # Fluid only drives the processing overlay, never the concept ranking.
    oil = build_recommendation_grid(region="us", fluid=FluidType.OIL)
    gas = build_recommendation_grid(region="us", fluid=FluidType.GAS)
    oil_recs = [
        [c["concept"] for c in cell["top"]]
        for cell in (
            interpolate_nearest_recommendation(oil, d, 150, 60, 8)
            for d in DEFAULT_DEPTHS
        )
    ]
    gas_recs = [
        [c["concept"] for c in cell["top"]]
        for cell in (
            interpolate_nearest_recommendation(gas, d, 150, 60, 8)
            for d in DEFAULT_DEPTHS
        )
    ]
    assert oil_recs == gas_recs


def test_actual_depth_controls_feasibility():
    grid = build_recommendation_grid("us", FluidType.OIL, depths=(1500, 1800))
    top = interpolate_nearest_recommendation(grid, 1640, 150, 0, 8)["top"]
    assert top and all(c["concept"] != ConceptType.TLP.value for c in top)


def test_actual_offset_controls_warning_and_score():
    grid = build_recommendation_grid("us", FluidType.OIL, depths=(1300,))
    best = interpolate_nearest_recommendation(grid, 1300, 50, 85, 4)["top"][0]
    assert best["score"] == 0.8468
    assert any("long offset" in w for w in best["warnings"])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), False, True, None])
def test_invalid_grid_coordinate(bad):
    grid = build_recommendation_grid(
        depths=(0,), reserves=(150,), tiebacks=(0,), wells=(8,)
    )
    for i in range(4):
        query = [0, 150, 0, 8]
        query[i] = bad
        with pytest.raises(ValueError):
            interpolate_nearest_recommendation(grid, *query)


def test_off_grid_query_retains_custom_thresholds():
    grid = build_recommendation_grid(
        "us",
        FluidType.OIL,
        depths=(1300,),
        thresholds=Thresholds(tieback_hard_max_km=65),
    )
    top = interpolate_nearest_recommendation(grid, 1300, 50, 70, 4)["top"]
    assert top and all(c["concept"] != ConceptType.SUBSEA_TIEBACK.value for c in top)
