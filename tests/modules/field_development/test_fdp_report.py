# ABOUTME: Tests for the field-development-plan HTML report generator.
# ABOUTME: Issue #567 — verifies the FDP composes engine + renderers + actuals.
"""Tests for ``worldenergydata.field_development.fdp_report``."""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from worldenergydata.field_development import (
    ConceptType,
    FieldConcept,
    FluidType,
    build_fdp_html,
)


def _julia():
    return FieldConcept(
        name="Julia",
        operator="ExxonMobil",
        water_depth_m=2160.0,
        fluid_type=FluidType.OIL,
        num_wells=5,
        num_manifolds=2,
        concept_type=ConceptType.SUBSEA_TIEBACK,
        tieback_distance_km=30.0,
        distance_to_host_km=30.0,
        host_spare_capacity=True,
    )


def test_returns_standalone_html():
    html = build_fdp_html(_julia())
    assert html.startswith("<!doctype html>")
    assert "</html>" in html
    assert "Julia" in html


def test_contains_all_sections():
    html = build_fdp_html(_julia())
    for section in (
        "Field parameters",
        "Recommended concept shortlist",
        "Economics",
        "Architecture",
    ):
        assert section in html


def test_embeds_both_visualizations():
    html = build_fdp_html(_julia())
    # Two inline SVGs (block diagram + plan-view layout).
    assert html.count("<svg") >= 2
    roots = [ET.fromstring(svg) for svg in re.findall(r"<svg\b.*?</svg>", html, re.S)]
    titles = [root.find("{http://www.w3.org/2000/svg}title").text for root in roots]
    assert any(title.startswith("Subsea architecture") for title in titles)
    assert any(title.startswith("Field layout") for title in titles)
    assert all(len(list(root)) > 2 for root in roots)


def test_actuals_rendered_when_given():
    html = build_fdp_html(_julia(), actuals={"CAPEX (as built)": "$4,700 MM"})
    assert "As built" in html and "$4,700 MM" in html


def test_narrative_rendered_when_given():
    html = build_fdp_html(
        _julia(), narrative="A deepwater subsea tieback chosen for marginal reserves."
    )
    assert "Engineering rationale" in html
    assert "marginal reserves" in html


def test_no_narrative_section_when_omitted():
    assert "Engineering rationale" not in build_fdp_html(_julia())


def test_actual_concept_marked_in_shortlist():
    # The field's real concept should be flagged with a star in the table.
    html = build_fdp_html(_julia())
    assert "subsea_tieback ★" in html or "subsea_tieback ★".replace(" ", "") in html


def test_renders_without_concept_type_using_recommendation():
    # A concept with only inputs (no chosen concept) still renders an architecture.
    bare = FieldConcept(name="X", water_depth_m=2000.0, num_wells=3)
    html = build_fdp_html(bare)
    assert html.startswith("<!doctype html>")
    assert html.count("<svg") >= 2


def test_shore_terminal_uses_shore_distance_for_geometry_and_cost():
    from worldenergydata.field_development.layout import compute_positions

    field = FieldConcept(
        name="Test",
        concept_type=ConceptType.SUBSEA_TO_SHORE,
        water_depth_m=2500,
        num_wells=3,
        distance_to_host_km=10,
        distance_to_shore_km=90,
    )
    assert compute_positions(field)["host"].y_km == 90
    html = build_fdp_html(field)
    assert re.search(r"subsea_to_shore ★</td>(?:<td>[^<]*</td>){2}<td>1\.2375×", html)


def test_nearby_host_with_unknown_capacity():
    html = build_fdp_html(
        FieldConcept(
            name="Test", water_depth_m=2500, num_wells=3, distance_to_host_km=20
        )
    )
    assert "host within 60 km" in html
    assert "spare capacity unknown" in html
    assert "with spare capacity" not in html


def test_long_tieback_shows_all_warnings():
    html = build_fdp_html(
        FieldConcept(
            name="Test",
            water_depth_m=2500,
            num_wells=3,
            distance_to_host_km=90,
            host_spare_capacity=True,
        ),
        top_n=1,
    )
    assert "tieback not clearly attractive" in html
    assert "insulation/heating" in html
    assert "active heating / boosting" in html


def test_zero_wells_suppresses_both_drawings():
    html = build_fdp_html(_julia().model_copy(update={"num_wells": 0}))
    assert "<svg" not in html
    assert "zero wells" in html
    assert "4 wells drawn" not in html


def test_known_wet_trees_supply_missing_well_count():
    html = build_fdp_html(
        _julia().model_copy(update={"num_wells": None, "num_trees": 8})
    )
    drawings = re.findall(r"<svg\b.*?</svg>", html, re.S)
    assert [svg.count(">XT ") for svg in drawings] == [8, 8]
    assert "4 wells drawn" not in html
