# ABOUTME: Input-domain tests for the per-concept cost estimator (issue #1323).
# ABOUTME: Non-finite or non-numeric inputs must not price as a substituted value.
"""Sparse and malformed inputs to ``field_development.cost_estimator``.

Before this check, a NaN host distance priced like a 1000 km tieback (the
25% penalty cap), a NaN depth fit priced like a perfect fit, and NaN reserves
priced like a giant field (the 1.70 size-scale ceiling). Each now raises, and
``estimate_per_concept_costs`` reports the affected cost as not evaluated.

Hand values (subsea tieback, 1500 m, 40 km offset, 100 MMboe, FDAS subsea15):
CAPEX adjustment 0.91 x 1.04 = 0.9464 (prior 1 + 0.20 x (0.5 - 0.95) = 0.91;
tieback (40 - 32) km x 0.5 %/km = 4 %); base CAPEX 332.0 $MM x 0.9464 = 314.2.
OPEX factor 1 + 0.40 x (0.5 - 0.70) = 0.92 at the 100 MMboe reference scale;
base OPEX 25.0 $MM/yr x 0.92 = 23.0.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import numpy as np
import pytest

from worldenergydata.field_development import (
    ConceptType,
    FieldConcept,
    capex_adjustment_for,
    estimate_field_cost_portfolio,
    estimate_per_concept_costs,
    opex_factor_for,
)
from worldenergydata.field_development.enums import TreeType
from worldenergydata.field_development.recommendation import ScoredConcept

TIEBACK = ConceptType.SUBSEA_TIEBACK
NAN = float("nan")
INF = float("inf")

NOT_NUMBERS = [
    True,
    np.bool_(True),
    "40",
    "",
    1 + 0j,
    Decimal("40"),
    dt.timedelta(days=1),
    dt.datetime(2026, 1, 1),
    np.datetime64("2026-01-01"),
    np.ma.masked,
    [40.0],
]


def _field(**overrides) -> FieldConcept:
    values = dict(
        name="Synthetic tieback",
        water_depth_m=1500.0,
        distance_to_host_km=40.0,
        recoverable_reserves_mmboe=100.0,
        num_wells=4,
        field_life_years=20.0,
    )
    values.update(overrides)
    return FieldConcept(**values)


def _scored(concept_type: ConceptType) -> ScoredConcept:
    return ScoredConcept(concept_type=concept_type, tree_type=TreeType.WET)


@pytest.mark.parametrize("value", [NAN, INF, -INF])
def test_non_finite_tieback_is_refused(value):
    with pytest.raises(ValueError, match="tieback_km"):
        capex_adjustment_for(TIEBACK, 1.0, value)


@pytest.mark.parametrize("value", [NAN, INF, -0.5, 1.5])
def test_depth_fit_outside_unit_interval_is_refused(value):
    with pytest.raises(ValueError, match="depth_fit"):
        capex_adjustment_for(TIEBACK, value)


@pytest.mark.parametrize("value", [NAN, INF])
def test_non_finite_reserves_are_refused(value):
    with pytest.raises(ValueError, match="reserves_mmboe"):
        opex_factor_for(TIEBACK, value)


def test_negative_magnitudes_are_refused_and_none_means_not_supplied():
    assert capex_adjustment_for(TIEBACK, 1.0, None) == 0.91
    assert opex_factor_for(TIEBACK, None) == 0.92
    with pytest.raises(ValueError, match="tieback_km"):
        capex_adjustment_for(TIEBACK, 1.0, -1.0)
    with pytest.raises(ValueError, match="reserves_mmboe"):
        opex_factor_for(TIEBACK, -1.0)


@pytest.mark.parametrize("value", NOT_NUMBERS, ids=repr)
def test_non_numbers_are_refused_for_every_numeric_input(value):
    with pytest.raises(TypeError, match="depth_fit"):
        capex_adjustment_for(TIEBACK, value)
    with pytest.raises(TypeError, match="tieback_km"):
        capex_adjustment_for(TIEBACK, 1.0, value)
    with pytest.raises(TypeError, match="reserves_mmboe"):
        opex_factor_for(TIEBACK, value)


@pytest.mark.parametrize("value", ["subsea_tieback", None, True, 1])
def test_concept_must_be_a_concept_type(value):
    with pytest.raises(TypeError, match="concept"):
        capex_adjustment_for(value)
    with pytest.raises(TypeError, match="concept"):
        opex_factor_for(value)


@pytest.mark.parametrize(
    "tieback, depth_fit, reserves",
    [
        (np.int32(40), np.int32(1), np.int32(100)),
        (np.int64(40), np.float64(1.0), np.float64(100.0)),
        (np.float32(40.0), np.float32(1.0), np.float32(100.0)),
    ],
    ids=["int32", "int64/float64", "float32"],
)
def test_numpy_numbers_price_like_python_numbers_but_numpy_bool_is_refused(
    tieback, depth_fit, reserves
):
    assert capex_adjustment_for(TIEBACK, depth_fit, tieback) == 0.9464
    assert opex_factor_for(TIEBACK, reserves) == 0.92
    with pytest.raises(TypeError, match="tieback_km"):
        capex_adjustment_for(TIEBACK, depth_fit, np.bool_(tieback))


@pytest.mark.parametrize("value", [NAN, INF])
def test_non_finite_host_distance_leaves_tieback_capex_unevaluated(value):
    complete = estimate_per_concept_costs(_field(), _scored(TIEBACK))
    assert (complete.capex_mm, complete.annual_opex_mm, complete.note) == (
        314.2,
        23.0,
        "",
    )
    fpso = estimate_per_concept_costs(
        _field(distance_to_host_km=value), _scored(ConceptType.FPSO)
    )
    assert (fpso.capex_mm, fpso.annual_opex_mm, fpso.note) == (338.6, 24.5, "")
    est = estimate_per_concept_costs(
        _field(distance_to_host_km=value), _scored(TIEBACK)
    )
    assert est.capex_mm is None
    assert "CAPEX not evaluated" in est.note
    assert "distance_to_host_km" in est.note
    assert est.annual_opex_mm == 23.0  # OPEX does not use the distance


@pytest.mark.parametrize("value", [NAN, INF])
def test_non_finite_reserves_leave_opex_unevaluated(value):
    est = estimate_per_concept_costs(
        _field(recoverable_reserves_mmboe=value), _scored(TIEBACK)
    )
    assert est.annual_opex_mm is None
    assert "annual OPEX not evaluated" in est.note
    assert "recoverable_reserves_mmboe" in est.note
    assert est.capex_mm == 314.2  # CAPEX does not use the reserves


def test_unevaluated_tieback_sorts_after_priced_concepts():
    portfolio = estimate_field_cost_portfolio(
        _field(distance_to_host_km=NAN),
        [_scored(TIEBACK), _scored(ConceptType.FPSO)],
    )
    assert list(portfolio) == [ConceptType.FPSO, TIEBACK]
    assert portfolio[TIEBACK].capex_mm is None
