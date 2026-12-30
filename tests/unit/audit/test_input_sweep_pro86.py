"""Input-sweep corrections (PRO-86, worldenergydata #2500).

Every call in ``BAD`` returned a finite number, a pass or a plausible record on
main for a missing (NaN) or non-physical negative input. Each must now raise
``ValueError`` naming the input. ``VALID`` pins results computed on main so the
checks do not move a valid answer.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.analysis.annual_duration_summary import (
    annual_duration_summary,
)
from worldenergydata.bsee.analysis.intervention import access_gap
from worldenergydata.bsee.analysis.intervention.intervention_economics import (
    intervention_cost,
)
from worldenergydata.bsee.analysis.intervention.planned_wells_overlay import (
    total_on_record_wells,
    wells_by_band,
    wells_by_year,
)
from worldenergydata.bsee.analysis.type_curves import blasingame, fetkovich
from worldenergydata.bsee.fieldreserves_fetch import retrieval_input
from worldenergydata.bsee.pipeline_screening import build_rows
from worldenergydata.bsee.reports.comprehensive.templates import (
    economic_calculations as econ,
)
from worldenergydata.bsee.reports.comprehensive.templates.compliance_calculations import (
    calculate_performance_percentile,
)
from worldenergydata.bsee.reports.comprehensive.templates.compliance_models import (
    EnvironmentalMetrics,
)
from worldenergydata.bsee.reports.comprehensive.templates.economic_goby import (
    calculate_goby_14_row_structure,
    integrate_goby_field_economics,
)
from worldenergydata.bsee.visualization.well_path_export import minimum_curvature
from worldenergydata.common import decline, finance
from worldenergydata.common.legacy import wellpath_trajectory as traj
from worldenergydata.common.legacy.data import getClosestIntegerInList
from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    CostObservation,
    FigureType,
    Provenance,
)
from worldenergydata.cost.timeseries.series import annual_means
from worldenergydata.economics import field_valuation as fv
from worldenergydata.eia_us.analysis.basin_decline import arps_hyperbolic
from worldenergydata.fdas.adapters.bsee_adapter import AdapterError, ProductionAdapter
from worldenergydata.fdas.core.config import classify_dev_system_by_depth
from worldenergydata.fdas.data.production import (
    ProductionProcessingError,
    ProductionProcessor,
)
from worldenergydata.field_development.flow_assurance import seabed_temperature_c
from worldenergydata.field_development.flow_assurance_types import (
    FlowAssuranceThresholds,
)
from worldenergydata.field_development.hpht_risk import classify_hpht
from worldenergydata.field_development.interactive_grid import (
    build_recommendation_grid,
)
from worldenergydata.field_development.landman import build_landman
from worldenergydata.field_development.layout_optimization import optimize_layout
from worldenergydata.hse.grounding_demand import rollup
from worldenergydata.metocean.calibration.bias_correction import fit
from worldenergydata.metocean.calibration.diagnostics import joint_diagnostics
from worldenergydata.metocean.ndbc_analysis import fit_weibull_hs
from worldenergydata.metocean.utils import coordinates
from worldenergydata.modules.state_regulators.fetch.policy import header_delay
from worldenergydata.offshore_value_chain.production import add_volumes
from worldenergydata.production.forecast.decline import ArpsDeclineCurve
from worldenergydata.safety_analysis.equipment.report_section import build_section
from worldenergydata.sodir.feature_service import processor_record
from worldenergydata.spain.production.cores_density import bbl_per_tonne_from_api
from worldenergydata.texas_rrc.godrive import parse_godrive_partial_directory_page
from worldenergydata.texas_rrc.infrastructure.spatial import field_geometry
from worldenergydata.ukcs.analysis import field_economics as ukcs
from worldenergydata.vessel_fleet.quality.completeness import completeness_score
from worldenergydata.vessel_fleet.quality.dimensions import repair_dimensions
from worldenergydata.west_africa.analysis import field_economics as nigeria
from worldenergydata.west_africa.eiti.payment_data import cross_validate_nuprc_eiti

NAN = math.nan
BANDS = {"low": 1.0, "central": 2.0, "high": 3.0}
DURATION = {"low": 10.0, "median": 20.0, "high": 30.0}
COSTS = {"operating_costs": 50.0, "royalties": 10.0}
REVENUE = {"total_revenue": 200.0, "oil_revenue": 150.0, "gas_revenue": 50.0}
PRODUCTION = {"oil_bbls": 100.0, "gas_mcf": 600.0}


def _register(wells, depth=6000.0):
    return {"on_record_projects": [{"wells": wells, "water_depth_ft": depth}]}


def _sodir(water):
    return {
        "prfInformationCarrier": "SYNTHETIC",
        "prfInformationCarrierKind": "FIELD",
        "prfMonth": 1,
        "prfYear": 2000,
        "prfPrdProducedWaterInFieldMillS": water,
    }


def _context(**sections):
    base = {
        "cost_analysis": dict(COSTS),
        "revenue_breakdown": dict(REVENUE),
        "production_metrics": dict(PRODUCTION),
    }
    for name, values in sections.items():
        base[name] = {**base[name], **values}
    return base


BAD = {
    # money
    "after_tax_cash_flow tax_rate": (
        lambda: fv.after_tax_cash_flow([10.0], [1.0], [0.0], [0.0], -0.3),
        "tax_rate",
    ),
    "after_tax_cash_flow missing revenue": (
        lambda: fv.after_tax_cash_flow([10.0, NAN], [1.0, 1.0], [0, 0], [0, 0], 0.3),
        r"revenue\[1\]",
    ),
    "annual_average_rates start": (
        lambda: fv.annual_average_rates(1000.0, 0.1, 0.5, -1.0, 3),
        "start",
    ),
    "single_well_response first_year_rate": (
        lambda: fv.single_well_response(-500.0, 0.1, 0.5, 3),
        "first_year_rate",
    ),
    "ramp_plateau_decline recoverable": (
        lambda: fv.ramp_plateau_decline(-1e6, 1000.0, 0.5, 0.6, 0.1, 20),
        "recoverable",
    ),
    "ramp_plateau_decline ramp_fraction": (
        lambda: fv.ramp_plateau_decline(1e6, 1000.0, 0.5, -0.6, 0.1, 20),
        "ramp_fraction",
    ),
    "programme_rate missing wells": (
        lambda: fv.programme_rate([1.0, NAN], [1.0, 0.5]),
        "wells_per_year",
    ),
    "decline_offset_programme missing existing": (
        lambda: fv.decline_offset_programme(
            [1.0, NAN, 1.0], 2.0, [1, 1, 1], [1, 0.5, 0.2]
        ),
        "existing",
    ),
    "discounted_cash_flows rate": (
        lambda: finance.discounted_cash_flows([-100.0, 110.0], -1.5),
        "discount_rate",
    ),
    "ukcs calculate_epl missing profit": (
        lambda: ukcs.calculate_epl(NAN, 1e6),
        "ring_fenced_profit",
    ),
    "ukcs calculate_rfct missing profit": (
        lambda: ukcs.calculate_rfct(NAN),
        "ring_fenced_profit",
    ),
    "ukcs calculate_supplementary_charge missing profit": (
        lambda: ukcs.calculate_supplementary_charge(NAN),
        "ring_fenced_profit",
    ),
    "ukcs calculate_investment_allowance negative capex": (
        lambda: ukcs.calculate_investment_allowance(-1e6),
        "qualifying_capex",
    ),
    "nigeria cost oil missing revenue": (
        lambda: nigeria.calculate_cost_oil_recovery(NAN, 1e8, 4e8),
        "gross_revenue",
    ),
    "nigeria royalty negative depth": (
        lambda: nigeria.calculate_royalty_deepwater(-100),
        "water_depth_m",
    ),
    "tornado missing npv": (
        lambda: econ.prepare_tornado_chart_data(
            [{"npv": 1.0}, {"npv": NAN}], [{"npv": 1.0}], [{"npv": 1.0}]
        ),
        "npv",
    ),
    "netback negative cost": (
        lambda: econ.calculate_enhanced_netback_analysis(
            _context(cost_analysis={"royalties": -10.0})
        ),
        "royalties",
    ),
    "cost structure missing revenue": (
        lambda: econ.calculate_cost_structure_analysis(
            _context(revenue_breakdown={"total_revenue": NAN})
        ),
        "total_revenue",
    ),
    "revenue optimisation negative oil": (
        lambda: econ.calculate_revenue_optimization_analysis(
            _context(production_metrics={"oil_bbls": -100.0})
        ),
        "oil_bbls",
    ),
    "economic kpis negative payback": (
        lambda: econ.get_economic_kpis(
            {"roi_metrics": {"payback_period_years": -2.0}},
            econ.calculate_enhanced_netback_analysis(_context()),
        ),
        "payback_period_years",
    ),
    "goby 14 rows missing water": (
        lambda: calculate_goby_14_row_structure(
            {"oil_bbls": 100.0, "water_bbls": NAN}, {"gross_revenue": 10.0}, {}
        ),
        "water_bbls",
    ),
    "goby field negative wells": (
        lambda: integrate_goby_field_economics({"total_wells": -3}),
        "total_wells",
    ),
    "intervention_cost negative dayrate": (
        lambda: intervention_cost(
            ["modu"],
            "heavy_dead_well",
            {
                "modu": {
                    "band_low_usd_per_day": -300000.0,
                    "median_usd_per_day": 400000.0,
                    "band_high_usd_per_day": 500000.0,
                }
            },
        ),
        "band_low_usd_per_day",
    ),
    "exposure_usd negative cost": (
        lambda: access_gap.exposure_usd(
            BANDS, {"low": -1.0, "median": 2.0, "high": 3.0}
        ),
        "cost_usd.low",
    ),
    "demand_rig_days negative wells": (
        lambda: access_gap.demand_rig_days(-10, BANDS, DURATION),
        "subsea_wells",
    ),
    "supply_rig_days negative utilisation": (
        lambda: access_gap.supply_rig_days(
            2, {"low": -0.5, "central": 0.6, "high": 0.7}
        ),
        "utilization.low",
    ),
    "gap_metrics negative supply": (
        lambda: access_gap.gap_metrics(
            BANDS, {"low": -1.0, "central": 2.0, "high": 3.0}
        ),
        "supply_rig.low",
    ),
    "eligible_gom_resident missing rating": (
        lambda: access_gap.eligible_gom_resident(
            [{"intervention_class": "heavy", "water_depth_rating_m": NAN}], 5000.0
        ),
        "water_depth_rating_m",
    ),
    # production
    "exponential_rate negative initial rate": (
        lambda: decline.exponential_rate(1.0, -1.0, 1.0),
        "initial_rate",
    ),
    "hyperbolic_rate negative decline": (
        lambda: decline.hyperbolic_rate(1.0, 100.0, -1.0, 0.5),
        "nominal_decline",
    ),
    "hyperbolic_rate negative time": (
        lambda: decline.hyperbolic_rate(-1.0, 100.0, 1.0, 0.5),
        "time",
    ),
    "harmonic_rate negative initial rate": (
        lambda: decline.harmonic_rate(1.0, -100.0, 1.0),
        "initial_rate",
    ),
    "arps_hyperbolic negative qi": (
        lambda: arps_hyperbolic(1.0, -1000.0, 0.1, 0.5),
        "qi",
    ),
    "fetkovich_boundary negative time": (
        lambda: fetkovich.fetkovich_boundary(np.array([-0.5, 1.0]), 0.5),
        "tDd",
    ),
    "fetkovich_typecurve missing reD": (
        lambda: fetkovich.fetkovich_typecurve(reD_values=[NAN], b_values=[]),
        "reD",
    ),
    "blasingame_typecurve missing reD": (
        lambda: blasingame.blasingame_typecurve(reD_values=[NAN]),
        "reD",
    ),
    "material_balance_time missing rate": (
        lambda: blasingame.material_balance_time(
            np.array([100.0, NAN]), np.array([10.0, 20.0])
        ),
        r"rate\[1\]",
    ),
    "normalized_rate negative drawdown": (
        lambda: blasingame.normalized_rate(np.array([100.0]), np.array([-50.0])),
        "pressure_drawdown",
    ),
    "rate_integral missing tc": (
        lambda: blasingame.rate_integral(np.array([1.0, 1.0]), np.array([1.0, NAN])),
        r"tc\[1\]",
    ),
    "rate_integral_derivative negative qDdi": (
        lambda: blasingame.rate_integral_derivative(
            np.array([1.0, -1.0, 1.0]), np.array([1.0, 2.0, 3.0])
        ),
        "qDdi",
    ),
    "add_volumes negative": (
        lambda: add_volumes([(1.0, "kbd"), (-3.0, "kbd")]),
        "Volume",
    ),
    "wells_by_band negative wells": (lambda: wells_by_band(_register(-4)), "wells"),
    "wells_by_year negative wells": (
        lambda: wells_by_year(
            {"on_record_projects": [{"wells": -4, "first_oil_year": 2027}]}
        ),
        "wells",
    ),
    "total_on_record_wells negative wells": (
        lambda: total_on_record_wells(_register(-4)),
        "wells",
    ),
    "cross_validate_nuprc_eiti negative total": (
        lambda: cross_validate_nuprc_eiti(-1500.0, 5e8, 2022),
        "nuprc_total_kbd",
    ),
    "sodir negative produced water": (
        lambda: processor_record("production", _sodir(-1.0)),
        "produced water",
    ),
    "bbl_per_tonne_from_api negative": (lambda: bbl_per_tonne_from_api(-30.0), "api"),
    # safety and screening
    "EnvironmentalMetrics missing spill volume": (
        lambda: EnvironmentalMetrics(total_spill_volume_bbls=NAN),
        "total_spill_volume_bbls",
    ),
    "EnvironmentalMetrics negative violations": (
        lambda: EnvironmentalMetrics(environmental_violations=-2),
        "environmental_violations",
    ),
    "calculate_performance_percentile missing score": (
        lambda: calculate_performance_percentile(NAN),
        "score",
    ),
    "grounding rollup negative incidents": (
        lambda: rollup([{"failure_mode": "x", "n_incidents": -1}]),
        "n_incidents",
    ),
    "build_section negative left_out": (
        lambda: build_section("mooring_line", [], [], [], left_out=-1),
        "left_out",
    ),
    "build_rows negative density": (
        lambda: build_rows(
            [],
            [],
            {"empty_density": {"value": -1.0}, "product_density": {"value": None}},
        ),
        "empty_density",
    ),
    "flow assurance thresholds missing value": (
        lambda: FlowAssuranceThresholds(hydrate_gor_scf_stb=NAN),
        "hydrate_gor_scf_stb",
    ),
    "flow assurance thresholds negative gradient": (
        lambda: FlowAssuranceThresholds(seabed_temp_gradient_c_per_m=-0.018),
        "seabed_temp_gradient_c_per_m",
    ),
    "seabed_temperature_c negative depth": (
        lambda: seabed_temperature_c(-100.0, FlowAssuranceThresholds()),
        "water_depth_m",
    ),
    "classify_hpht negative pressure": (
        lambda: classify_hpht({"pressure_psi": -20000.0, "equip_rating_psi": 15000.0}),
        "pressure_psi",
    ),
    "build_recommendation_grid missing depth": (
        lambda: build_recommendation_grid(
            depths=(NAN,), reserves=(50.0,), tiebacks=(0.0,), wells=(4,)
        ),
        "depths",
    ),
    "build_landman negative interest": (
        lambda: build_landman({"working_interest": [{"wi": -10.0}]}, [], [], {}, 1),
        "working interest",
    ),
    "optimize_layout missing manifolds": (
        lambda: optimize_layout([(0.0, 0.0)], n_manifolds=NAN),
        "n_manifolds",
    ),
    # trajectories and coordinates
    "calculate_dogleg missing azimuth": (
        lambda: traj.calculate_dogleg(10.0, NAN, 20.0, 45.0),
        "azi1",
    ),
    "calculate_dogleg negative inclination": (
        lambda: traj.calculate_dogleg(-10.0, 0.0, 20.0, 45.0),
        "inc1",
    ),
    "calculate_dogleg_severity negative length": (
        lambda: traj.calculate_dogleg_severity(5.0, -30.0),
        "course_length",
    ),
    "calculate_ratio_factor negative severity": (
        lambda: traj.calculate_ratio_factor(-3.0),
        "dogleg_severity",
    ),
    "calculate_minimum_curvature stations out of order": (
        lambda: traj.calculate_minimum_curvature(
            100.0, 10.0, 0.0, 99.0, 0.0, 0.0, 50.0, 12.0, 0.0
        ),
        "depth2",
    ),
    "interpolate_survey_point negative target": (
        lambda: traj.interpolate_survey_point(
            100.0, 10.0, 0.0, 99.0, 0.0, 0.0, 200.0, 12.0, 0.0, -150.0
        ),
        "target_depth",
    ),
    "minimum_curvature negative depth": (
        lambda: minimum_curvature([{"md": -100.0, "inc": 0.0, "az": 0.0}]),
        "md",
    ),
    "getClosestIntegerInList missing target": (
        lambda: getClosestIntegerInList([1, 2, 3], NAN),
        "finite",
    ),
    "destination_point negative distance": (
        lambda: coordinates.destination_point(28.0, -90.0, 45.0, -10.0),
        "distance_km",
    ),
    "bbox_expand negative margin": (
        lambda: coordinates.bbox_expand((-91.0, -89.0, 27.0, 29.0), -10.0),
        "margin_km",
    ),
    "create_grid_points missing resolution": (
        lambda: coordinates.create_grid_points((-91.0, -89.0, 27.0, 29.0), NAN),
        "resolution_km",
    ),
    "field_geometry missing latitude": (
        lambda: field_geometry([(31.0, -101.0), (NAN, -101.5)]),
        r"points\[1\]",
    ),
    # metocean
    "joint_diagnostics negative Hs": (
        lambda: joint_diagnostics(
            [-1.0, 2.0, 3.0], [5.0, 6.0, 7.0], [1.0, 2.0, 3.0], [5.0, 6.0, 7.0]
        ),
        "obs_hs",
    ),
    "fit conditional_qdm negative Hs": (
        lambda: fit(
            [1.0, 2.0, 3.0, 4.0],
            [1.1, 2.1, 3.1, 4.1],
            "conditional_qdm",
            model_hs=[-1.0, 2.0, 3.0, 4.0],
            obs_hs=[1.0, 2.0, 3.0, 4.0],
            bin_edges=[],
        ),
        "model_hs",
    ),
    "fit_weibull_hs negative Hs": (
        lambda: fit_weibull_hs([1.0, -2.0, 3.0, 2.5]),
        "hs_values",
    ),
    # records and parsers
    "parse_godrive_partial_directory_page negative offset": (
        lambda: parse_godrive_partial_directory_page("<partial-response/>", -1, 20, 0),
        "page_first",
    ),
    "header_delay missing window": (
        lambda: header_delay({}, 1.0, NAN),
        "window",
    ),
    "retrieval_input negative status": (
        lambda: retrieval_input(
            "https://example.invalid", b"", "2026-12-20T00:00:00Z", -200
        ),
        "http_status",
    ),
    "annual_duration_summary negative year floor": (
        lambda: annual_duration_summary([], min_cell_size=5, year_floor=-2000),
        "year_floor",
    ),
}


# Tables: one missing value in one row of a small frame.
_MONTHS = pd.date_range("2024-01-01", periods=4, freq="MS")


def _production(oil):
    return pd.DataFrame(
        {
            "DEV_NAME": ["A"] * 4,
            "PROD_DATE": _MONTHS,
            "OIL_VOLUME": oil,
            "WATER_VOLUME": [100.0] * 4,
        }
    )


def _adapter(oil):
    adapter = ProductionAdapter("unused.csv")
    adapter.production_data = _production(oil)
    return adapter


def _cost(value: float | None, year: int) -> CostObservation:
    # Use the schema defaults without rejecting a synthetic sourced row
    # with value=None before it reaches annual_means.
    return CostObservation.model_construct(
        component=CostComponent.OPEX_VARIABLE,
        value=value,
        unit="usd_per_bbl",
        provenance=Provenance.SOURCED,
        figure_type=FigureType.DISCLOSED_TOTAL,
        year=year,
    )


TABLES = {
    # On main the groupby sum read the NaN month as 0 bbl; in a six-month
    # probe at 10,000 bbl/month and 75 USD/bbl, NPV fell from 2.249 to 1.873
    # million USD without a warning.
    "fdas ProductionProcessor": (
        lambda: ProductionProcessor(_production([1e4, NAN, 1e4, 1e4])),
        ProductionProcessingError,
        "OIL_VOLUME is missing",
    ),
    "fdas ProductionAdapter.aggregate_monthly": (
        lambda: _adapter([1e4, NAN, 1e4, 1e4]).aggregate_monthly(),
        AdapterError,
        "OIL_VOLUME is missing",
    ),
    "production ArpsDeclineCurve.fit": (
        lambda: ArpsDeclineCurve().fit(
            pd.DataFrame(
                {"month": [1, 2, 3, 4, 5], "rate_bbl": [1e3, 950, NAN, 860, 820]}
            )
        ),
        ValueError,
        r"rate_bbl is missing for month\(s\) \[3.0\]",
    ),
    "cost annual_means": (
        lambda: annual_means(
            [_cost(10.0, 2020), _cost(NAN, 2021), _cost(30.0, 2022)],
            CostComponent.OPEX_VARIABLE,
            figure_types=None,
        ),
        ValueError,
        "not finite",
    ),
}


@pytest.mark.parametrize("case", sorted(TABLES))
def test_missing_table_value_is_refused(case):
    call, error, match = TABLES[case]
    with pytest.raises(error, match=match):
        call()


def test_complete_tables_are_unchanged():
    monthly = ProductionProcessor(_production([1e4] * 4)).aggregate_monthly(
        by="DEV_NAME"
    )
    assert monthly["MONTHLY_OIL_BBL"].tolist() == [1e4] * 4
    means = annual_means(
        [_cost(10.0, 2020), _cost(None, 2021), _cost(30.0, 2020)],
        CostComponent.OPEX_VARIABLE,
        figure_types=None,
    )
    assert means == {2020: 20.0}


@pytest.mark.parametrize("case", sorted(BAD))
def test_bad_input_is_refused(case):
    call, match = BAD[case]
    with pytest.raises(ValueError, match=match):
        call()


def test_negative_exponential_decline_stays_a_rising_trend():
    # The well dashboard fits an exponential trend that can rise.
    assert decline.exponential_rate(1.0, 100.0, -0.1) == pytest.approx(
        100.0 * math.exp(0.1)
    )


def test_missing_or_negative_depth_is_unknown_not_dry():
    assert classify_dev_system_by_depth(-400.0) == "unknown"
    assert classify_dev_system_by_depth(400.0) == "dry"


def test_missing_dimension_is_unknown():
    assert repair_dimensions(100.0, 20.0, NAN) == (100.0, 20.0, None)
    assert repair_dimensions(100.0, 20.0, -8.0) == (100.0, 20.0, None)


def test_missing_field_does_not_count_as_complete():
    assert completeness_score({"A": 1.0, "B": NAN}, ("A", "B")) == 0.5


def test_missing_depth_gives_no_seabed_temperature():
    assert seabed_temperature_c(NAN, FlowAssuranceThresholds()) is None


VALID = {
    "after_tax_cash_flow": (
        lambda: float(fv.after_tax_cash_flow([10.0], [1.0], [0.0], [0.0], 0.3).tax[0]),
        2.7,
    ),
    "ukcs calculate_epl": (
        lambda: ukcs.calculate_epl(1e7, 2e6),
        (1e7 - 0.29 * 2e6) * 0.35,
    ),
    "nigeria cost oil": (
        lambda: nigeria.calculate_cost_oil_recovery(1e9, 1e8, 4e8),
        5e8,
    ),
    "exposure_usd central": (
        lambda: access_gap.exposure_usd(
            BANDS, {"low": 1.0, "median": 2.0, "high": 3.0}
        )["central"],
        4,
    ),
    "add_volumes": (lambda: add_volumes([(1.0, "kbd"), (3.0, "kbd")])[0], 4.0),
    "fetkovich_boundary": (
        lambda: float(fetkovich.fetkovich_boundary(np.array([1.0]), 1.0)[0]),
        0.5,
    ),
    "material_balance_time shut-in": (
        lambda: blasingame.material_balance_time(
            np.array([0.0, 10.0]), np.array([5.0, 20.0])
        ).tolist(),
        [0.0, 2.0],
    ),
    "cross_validate_nuprc_eiti": (
        lambda: cross_validate_nuprc_eiti(1.0, 365000.0, 2022)["discrepancy_bbl"],
        0.0,
    ),
}


@pytest.mark.parametrize("case", sorted(VALID))
def test_valid_result_is_unchanged(case):
    call, expected = VALID[case]
    assert call() == pytest.approx(expected)


def test_signed_economic_results_pass_through():
    # Review of #2504: a loss case (revenue 100, operating cost 200) gives
    # negative royalty and full netbacks; they are results, not bad inputs.
    context = {
        "revenue_breakdown": {"total_revenue": 100.0, "oil_revenue": 100.0},
        "cost_analysis": {"operating_costs": 200.0, "variable_costs": 200.0},
        "production_metrics": {"oil_bbls": 10.0},
        "profitability_metrics": {"annual_net_income": -100.0, "net_income": -100.0},
        "roi_metrics": {"total_roi": -0.5, "annual_roi": -0.5},
    }
    netback = econ.calculate_enhanced_netback_analysis(context)
    kpis = econ.get_economic_kpis(context, netback)
    assert kpis["primary_kpis"]["net_income"] == -100.0
    assert kpis["primary_kpis"]["netback_per_boe"] < 0


def test_documented_undefined_metrics_pass_through():
    # NPVAnalysis.calculate_irr gives NaN without a unique IRR and
    # ROIMetrics.payback_period_years gives +inf without payback.
    context = {
        "npv_analysis": {"npv": -5.0, "irr": NAN},
        "roi_metrics": {"payback_period_years": math.inf},
    }
    netback = econ.calculate_enhanced_netback_analysis(_context())
    kpis = econ.get_economic_kpis(context, netback)
    assert math.isnan(kpis["secondary_kpis"]["irr"])
    assert kpis["financial_ratios"]["payback_period"] == math.inf
    with pytest.raises(ValueError, match="payback_period_years"):
        econ.get_economic_kpis({"roi_metrics": {"payback_period_years": NAN}}, netback)
