# ABOUTME: Regression for issue #2951: associated gas is gas for the hydrate screen.
# ABOUTME: Without water content or a hydrate curve, no gas-bearing case is LOW.
"""Hydrate and slugging screens must not pass oil that carries gas in solution.

Synthetic inputs only. The hydrate screen has no water-content input and no
hydrate curve (one configured formation temperature), and the slugging screen
has no bubble-point or arrival-pressure input. A gas-bearing case that raises
no driver is therefore NOT_EVALUATED, never LOW. Only an explicit dead oil
(``gor_scf_stb == 0``) has no hydrate former and no free gas, so it stays LOW.
"""

from __future__ import annotations

import pytest

from worldenergydata.field_development import FieldConcept, FluidType
from worldenergydata.field_development.flow_assurance import (
    FlowAssuranceThresholds,
    RiskSeverity,
    assess_flow_assurance,
    screen_hydrate_risk,
    screen_slugging_risk,
)

TH = FlowAssuranceThresholds()


def _oil(gor, depth, distance=None, **kwargs):
    return FieldConcept(
        name="Synthetic",
        fluid_type=FluidType.OIL,
        gor_scf_stb=gor,
        water_depth_m=depth,
        distance_to_host_km=distance,
        **kwargs,
    )


def test_issue_case_cold_oil_with_associated_gas_is_elevated():
    # Issue #2951: oil, GOR 900 scf/stb, 2100 m, 25 km returned LOW.
    risk = screen_hydrate_risk(_oil(900, 2100, 25), TH)
    # Seabed 4 C (floor): subcooling 21 - 4 = 17 C > 0 and >= 10 C -> 2 points.
    assert risk.metrics["seabed_temp_c"] == 4.0
    assert risk.metrics["subcooling_c"] == 17.0
    assert risk.severity == RiskSeverity.HIGH
    assert "not gas-bearing" not in (risk.note or "")


@pytest.mark.parametrize("gor", [1.0, 50.0, 900.0, 1999.0])
def test_any_gas_in_solution_counts_as_gas(gor):
    risk = screen_hydrate_risk(_oil(gor, 2100), TH)
    assert risk.severity != RiskSeverity.LOW
    assert risk.drivers


def test_dead_oil_stays_low():
    risk = screen_hydrate_risk(_oil(0, 2100), TH)
    assert risk.severity == RiskSeverity.LOW
    assert "gor_scf_stb = 0" in risk.note


@pytest.mark.parametrize("fluid", [FluidType.OIL, FluidType.GAS])
def test_warm_gas_bearing_case_is_not_evaluated_not_low(fluid):
    concept = FieldConcept(
        name="Synthetic",
        fluid_type=fluid,
        gor_scf_stb=900.0,
        water_depth_m=50.0,  # seabed above the configured hydrate temperature
    )
    risk = screen_hydrate_risk(concept, TH)
    assert risk.metrics["subcooling_c"] <= 0
    assert risk.severity == RiskSeverity.NOT_EVALUATED
    assert "water content" in risk.note and "hydrate curve" in risk.note
    assert not risk.drivers and not risk.mitigations


def test_slugging_oil_below_gor_cutoff_is_not_evaluated_not_low():
    concept = _oil(100, None, 2, plateau_rate_boed=60000.0)
    risk = screen_slugging_risk(concept, TH)
    assert risk.severity == RiskSeverity.NOT_EVALUATED
    assert "bubble point" in risk.note


def test_slugging_dead_oil_stays_low():
    concept = _oil(0, None, 2, plateau_rate_boed=60000.0)
    assert screen_slugging_risk(concept, TH).severity == RiskSeverity.LOW


def test_assessment_of_issue_case_is_not_low():
    result = assess_flow_assurance(_oil(900, 2100, 25))
    assert result.hydrate.severity == RiskSeverity.HIGH
    assert result.overall_severity != RiskSeverity.LOW
