# ABOUTME: Tests for the parametric per-concept CAPEX/OPEX estimator (issue #643).
# ABOUTME: Verifies reuse of FDAS economics + recommendation priors, not new factors.
"""Tests for ``worldenergydata.field_development.cost_estimator``.

The estimator layers a *per-concept* adjustment on top of the field-level,
depth-driven FDAS CAPEX (``integrations.estimate_economics``) and scales OPEX by
the FDAS fixed-OPEX assumption. Tests assert the documented behaviours from the
issue acceptance criteria: tieback cheaper than FPSO, measurable depth-fit and
long-tieback penalties, reserves-scaled OPEX, bounded factors, graceful degrade,
and ordered portfolios with costs rounded to 0.1 MM.
"""

from __future__ import annotations

import pytest

from worldenergydata.field_development import (
    ConceptType,
    FieldConcept,
    PerConceptCostEstimate,
    capex_adjustment_for,
    cost_estimator,
    estimate_field_cost_portfolio,
    estimate_per_concept_costs,
    opex_factor_for,
    recommend,
)
from worldenergydata.field_development.enums import TreeType
from worldenergydata.field_development.integrations import Economics
from worldenergydata.field_development.recommendation import (
    ScoredConcept,
    Thresholds,
)


def _scored(concept_type: ConceptType, tree: TreeType = TreeType.WET) -> ScoredConcept:
    return ScoredConcept(concept_type=concept_type, tree_type=tree)


# --------------------------------------------------------------------------- #
# capex_adjustment_for — bounds and the documented penalties
# --------------------------------------------------------------------------- #
def test_capex_adjustment_in_band_range():
    # Across every concept at a perfect depth fit and no tieback, the multiplier
    # stays inside the documented ~[0.8, 1.5] envelope.
    for ct in ConceptType:
        adj = capex_adjustment_for(ct, depth_fit=1.0)
        assert 0.8 <= adj <= 1.5


def test_capex_adjustment_orders_by_concept_prior():
    # Non-tautological: exercises the concept CAPEX-prior mapping (not the clamp).
    # A cheaper concept (subsea tieback, high capex prior) must price below a
    # costlier one (FPSO) at the same perfect depth fit, and both land strictly
    # inside the clamp envelope so the ordering is the logic, not the boundary.
    tieback = capex_adjustment_for(ConceptType.SUBSEA_TIEBACK, depth_fit=1.0)
    fpso = capex_adjustment_for(ConceptType.FPSO, depth_fit=1.0)
    assert tieback < fpso
    assert 0.8 < tieback < fpso < 1.5  # neither pinned to the clamp


def test_capex_clamp_actually_engages():
    # Drive the raw multiplier past the ceiling (worst depth fit + a very long
    # tieback) and confirm the clamp pulls it exactly to the boundary — so the
    # clamp itself is exercised, not merely restated by the in-band assertions.
    extreme = capex_adjustment_for(
        ConceptType.SUBSEA_TO_SHORE, depth_fit=0.0, tieback_km=400.0
    )
    assert extreme == 1.5  # _CAPEX_ADJ_MAX


def test_depth_misfit_raises_capex_adjustment():
    # A poor depth fit must add a measurable CAPEX penalty.
    good = capex_adjustment_for(ConceptType.FPSO, depth_fit=1.0)
    bad = capex_adjustment_for(ConceptType.FPSO, depth_fit=0.0)
    assert bad > good


def test_tieback_beyond_threshold_is_penalised():
    warn = Thresholds().flow_assurance_warn_km
    near = capex_adjustment_for(ConceptType.SUBSEA_TIEBACK, tieback_km=warn)
    far = capex_adjustment_for(ConceptType.SUBSEA_TIEBACK, tieback_km=warn + 40)
    assert far > near


def test_tieback_within_threshold_no_penalty():
    warn = Thresholds().flow_assurance_warn_km
    base = capex_adjustment_for(ConceptType.SUBSEA_TIEBACK)
    within = capex_adjustment_for(ConceptType.SUBSEA_TIEBACK, tieback_km=warn - 5)
    assert within == base


# --------------------------------------------------------------------------- #
# opex_factor_for — reserves scaling and bounds
# --------------------------------------------------------------------------- #
def test_opex_factor_scales_with_reserves():
    small = opex_factor_for(ConceptType.FPSO, reserves_mmboe=25.0)
    large = opex_factor_for(ConceptType.FPSO, reserves_mmboe=400.0)
    assert large > small


def test_opex_factor_in_range():
    for ct in ConceptType:
        for res in (None, 10.0, 100.0, 1000.0):
            assert 0.5 <= opex_factor_for(ct, reserves_mmboe=res) <= 2.0


def test_opex_factor_orders_by_concept_prior():
    # Non-tautological: a concept with a stronger OPEX prior (fixed jacket, 0.80)
    # must carry a lower OPEX factor than a costlier one (FPSO, 0.55) at the same
    # reserves — exercises the concept mapping, not the clamp.
    jacket = opex_factor_for(ConceptType.FIXED_JACKET, reserves_mmboe=150.0)
    fpso = opex_factor_for(ConceptType.FPSO, reserves_mmboe=150.0)
    assert jacket < fpso
    assert 0.5 < jacket < fpso < 2.0  # neither pinned to the clamp


# --------------------------------------------------------------------------- #
# estimate_per_concept_costs — structure, relative CAPEX, rounding
# --------------------------------------------------------------------------- #
def test_per_concept_returns_populated_struct():
    c = FieldConcept(name="X", water_depth_m=1500.0, num_wells=6)
    est = estimate_per_concept_costs(c, _scored(ConceptType.FPSO))
    assert isinstance(est, PerConceptCostEstimate)
    assert est.concept_type == ConceptType.FPSO
    assert est.capex_mm is not None and est.capex_mm > 0
    assert est.annual_opex_mm is not None and est.annual_opex_mm > 0
    assert 0.8 <= est.capex_adjustment <= 1.5
    assert 0.5 <= est.opex_factor <= 2.0
    assert est.rationale


def test_subsea_tieback_cheaper_than_fpso_same_depth():
    # Same field/depth; the tieback's favourable CAPEX prior should make it
    # 5–15% cheaper than a dedicated FPSO host (issue acceptance).
    c = FieldConcept(
        name="X",
        water_depth_m=1500.0,
        num_wells=6,
        distance_to_host_km=15.0,
        host_spare_capacity=True,
    )
    tb = estimate_per_concept_costs(c, _scored(ConceptType.SUBSEA_TIEBACK))
    fpso = estimate_per_concept_costs(c, _scored(ConceptType.FPSO))
    assert tb.capex_mm < fpso.capex_mm
    ratio = tb.capex_mm / fpso.capex_mm
    assert 0.85 <= ratio <= 0.95


def test_opex_scales_with_reserves_in_estimate():
    base = dict(name="X", water_depth_m=1500.0, num_wells=6)
    small = estimate_per_concept_costs(
        FieldConcept(recoverable_reserves_mmboe=25.0, **base),
        _scored(ConceptType.FPSO),
    )
    large = estimate_per_concept_costs(
        FieldConcept(recoverable_reserves_mmboe=400.0, **base),
        _scored(ConceptType.FPSO),
    )
    assert large.annual_opex_mm > small.annual_opex_mm


def test_long_tieback_records_penalty():
    c = FieldConcept(
        name="X",
        water_depth_m=1500.0,
        num_wells=4,
        distance_to_host_km=80.0,
        host_spare_capacity=True,
    )
    est = estimate_per_concept_costs(c, _scored(ConceptType.SUBSEA_TIEBACK))
    assert est.tieback_penalty_pct > 0


def test_costs_rounded_to_point_one():
    c = FieldConcept(name="X", water_depth_m=1500.0, num_wells=7)
    est = estimate_per_concept_costs(c, _scored(ConceptType.FPSO))
    assert est.capex_mm == round(est.capex_mm, 1)
    assert est.annual_opex_mm == round(est.annual_opex_mm, 1)


# --------------------------------------------------------------------------- #
# Graceful degradation
# --------------------------------------------------------------------------- #
def test_graceful_degrade_unknown_depth():
    # No water depth → FDAS cannot classify a dev system → no CAPEX, but the
    # estimator must return a noted struct rather than raise.
    est = estimate_per_concept_costs(FieldConcept(name="X"), _scored(ConceptType.FPSO))
    assert est.capex_mm is None
    assert est.annual_opex_mm is None
    assert est.note


# --------------------------------------------------------------------------- #
# Portfolio
# --------------------------------------------------------------------------- #
def test_portfolio_keys_match_concepts_and_ordered():
    c = FieldConcept(
        name="X",
        water_depth_m=1500.0,
        num_wells=6,
        recoverable_reserves_mmboe=120.0,
        distance_to_host_km=20.0,
        host_spare_capacity=True,
    )
    ranked = recommend(c)
    portfolio = estimate_field_cost_portfolio(c, ranked)
    assert set(portfolio.keys()) == {sc.concept_type for sc in ranked}
    # Ordered by ascending lifecycle cost (CAPEX + OPEX×life; None last).
    life = c.field_life_years or 20.0

    def lifecycle(e):
        if e.capex_mm is None:
            return float("inf")
        return e.capex_mm + (e.annual_opex_mm or 0.0) * life

    costs = [lifecycle(e) for e in portfolio.values()]
    assert costs == sorted(costs)


# --------------------------------------------------------------------------- #
# Optional report wiring
# --------------------------------------------------------------------------- #
def test_fdp_report_includes_cost_comparison():
    from worldenergydata.field_development import build_fdp_html

    html = build_fdp_html(FieldConcept(name="X", water_depth_m=1500.0, num_wells=6))
    assert "Per-concept cost comparison" in html
    # Existing render is intact.
    assert "<!doctype html>" in html and "Architecture" in html


@pytest.mark.parametrize(
    "host,explicit,expected,penalty",
    [(None, 72, 1.092, 20), (10, 72, 1.092, 20), (72, 0, 0.91, 0)],
)
def test_explicit_tieback_length_takes_priority(host, explicit, expected, penalty):
    field = FieldConcept(
        name="X",
        water_depth_m=1000,
        distance_to_host_km=host,
        tieback_distance_km=explicit,
    )
    estimate = estimate_per_concept_costs(field, _scored(ConceptType.SUBSEA_TIEBACK))
    assert estimate.capex_adjustment == expected
    assert estimate.tieback_penalty_pct == penalty


def test_dedicated_host_has_no_offset_penalty():
    assert capex_adjustment_for(ConceptType.FPSO, 1, 82) == 1.02


def test_zero_reserves_use_minimum_scale():
    assert opex_factor_for(ConceptType.FPSO, None) == 0.98
    assert opex_factor_for(ConceptType.FPSO, 0) == 0.588


def test_zero_life_ranks_by_capex(monkeypatch):
    monkeypatch.setattr(
        cost_estimator, "estimate_economics", lambda c: Economics(capex_mm=1000)
    )
    monkeypatch.setattr(cost_estimator, "_base_annual_opex_mm", lambda c: 50)
    field = FieldConcept(
        name="X",
        water_depth_m=1000,
        distance_to_host_km=48,
        recoverable_reserves_mmboe=100,
        field_life_years=0,
    )
    choices = [_scored(ConceptType.TLP), _scored(ConceptType.SUBSEA_TIEBACK)]
    costs = estimate_field_cost_portfolio(field, choices)
    assert [est.capex_mm for est in costs.values()] == [982.8, 1010]
    field.field_life_years = None
    assert next(iter(estimate_field_cost_portfolio(field, choices))) == ConceptType.TLP


@pytest.mark.parametrize("life", [float("nan"), float("inf")])
def test_portfolio_refuses_nonfinite_life(life):
    field = FieldConcept(name="X", water_depth_m=1000).model_copy(
        update={"field_life_years": life}
    )
    with pytest.raises(ValueError, match="field_life_years"):
        estimate_field_cost_portfolio(field, [_scored(ConceptType.FPSO)])


@pytest.mark.parametrize(
    "shore,explicit,host,offset,expected,penalty",
    [
        # Review round 2, point 1: explicit tieback is the only shore offset.
        # 0.99 x (1 + min(0.25, (90 - 32) x 0.005)) = 0.99 x 1.25 = 1.2375.
        (None, 90, 90, 90, 1.2375, 25),
        (None, 90, 10, 90, 1.2375, 25),
        # Supplied shore distance wins over the explicit tieback.
        (90, 10, 10, 90, 1.2375, 25),
        # No shore offset: labelled schematic, no penalty.
        (None, None, 90, 1.5, 0.99, 0),
    ],
)
def test_shore_pricing_uses_the_drawn_offset(
    shore, explicit, host, offset, expected, penalty
):
    from worldenergydata.field_development.layout import compute_positions

    field = FieldConcept(
        name="X",
        concept_type=ConceptType.SUBSEA_TO_SHORE,
        water_depth_m=2500,
        num_wells=3,
        distance_to_host_km=host,
        distance_to_shore_km=shore,
        tieback_distance_km=explicit,
    )
    estimate = estimate_per_concept_costs(field, _scored(ConceptType.SUBSEA_TO_SHORE))
    assert compute_positions(field)["host"].y_km == offset
    assert estimate.capex_adjustment == expected
    assert estimate.tieback_penalty_pct == penalty


@pytest.mark.parametrize(
    "field_name",
    [
        "distance_to_shore_km",
        "tieback_distance_km",
        "distance_to_host_km",
    ],
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), "nan", "-inf"])
def test_nonfinite_offsets_are_refused(field_name, value):
    # Review round 2, point 2: NaN gave a fictitious 25% penalty and y2="nan".
    with pytest.raises(ValueError, match=field_name):
        FieldConcept(
            name="X",
            concept_type=ConceptType.SUBSEA_TO_SHORE,
            water_depth_m=2500,
            num_wells=3,
            **{field_name: value},
        )


@pytest.mark.parametrize(
    "field_name",
    [
        "distance_to_shore_km",
        "tieback_distance_km",
        "distance_to_host_km",
    ],
)
def test_offset_domain(field_name):
    import datetime as dt

    import numpy as np

    for bad in [
        True,
        np.bool_(False),
        np.timedelta64(5),
        dt.timedelta(1),
        dt.datetime(2026, 1, 1),
        1 + 2j,
        "abc",
        " ",
        np.ma.masked,
        -1.0,
    ]:
        with pytest.raises(ValueError, match=field_name):
            FieldConcept(name="X", **{field_name: bad})
    for good, expected in [(np.int32(90), 90.0), (np.float32(90), 90.0), (0, 0.0)]:
        assert (
            getattr(FieldConcept(name="X", **{field_name: good}), field_name)
            == expected
        )


def test_applicable_offset_refuses_nonfinite_built_without_validation():
    from worldenergydata.field_development.models import applicable_offset_km

    field = FieldConcept.model_construct(
        name="X",
        concept_type=ConceptType.SUBSEA_TO_SHORE,
        distance_to_shore_km=float("nan"),
        tieback_distance_km=90.0,
        distance_to_host_km=None,
    )
    with pytest.raises(ValueError, match="distance_to_shore_km"):
        applicable_offset_km(field)
