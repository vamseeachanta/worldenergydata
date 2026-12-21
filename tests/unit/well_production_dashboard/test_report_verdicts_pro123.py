"""PRO-123: the well and field dashboards show missing and failed results as such."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.field_aggregation import (
    FieldAggregationConfig,
    FieldAggregationDashboard,
    FieldComparator,
    FieldEconomicSummary,
)
from worldenergydata.well_production_dashboard.views_financial import (
    EconomicMetricsCalculator,
)
from worldenergydata.well_production_dashboard.views_main import WellDetailView
from worldenergydata.well_production_dashboard.views_utils import WellDetailConfig


def _view():
    return WellDetailView(WellDetailConfig(chart_types=[]))


def test_economic_section_irr_that_does_not_exist_is_not_zero_percent():
    """Main showed IRR '0.0%' for cash flows that never change sign."""
    econ = pd.DataFrame({"revenue": [1.0, 1.0, 1.0], "opex": [5.0, 5.0, 5.0]})
    section = _view().create_economic_section(econ, None)
    assert section["irr"]["formatted"] != "0.0%"
    assert "does not exist" in section["irr"]["formatted"]
    assert math.isnan(section["irr"]["value"])


def test_economic_section_payback_never_reached():
    """Main showed '3.0 months' (the series length) for a payback never reached."""
    econ = pd.DataFrame({"revenue": [1.0, 1.0, 1.0], "opex": [5.0, 5.0, 5.0]})
    section = _view().create_economic_section(econ, None)
    assert section["payback_period"]["formatted"].startswith("not reached")
    assert section["payback_period"]["value"] == math.inf


def test_economic_section_negative_npv_keeps_sign_and_missing_month_is_named():
    """Main printed '$nan' when one month had no revenue figure."""
    econ = pd.DataFrame({"revenue": [1.0, np.nan, 1.0], "opex": [5.0, 5.0, 5.0]})
    section = _view().create_economic_section(econ, None)
    assert "nan" not in section["npv"]["formatted"].lower()
    assert "not evaluated" in section["npv"]["formatted"]
    assert "nan" not in section["payback_period"]["formatted"].lower()
    full = pd.DataFrame({"revenue": [1.0, 1.0], "opex": [5.0, 5.0]})
    npv = _view().create_economic_section(full, None)["npv"]["formatted"]
    assert npv.startswith("-$")


def test_calculator_irr_without_sign_change_is_nan_not_zero():
    """Main returned 0.0 (a 0 % IRR) when no rate exists."""
    assert math.isnan(EconomicMetricsCalculator().calculate_irr(np.array([-1.0, -1.0])))


def test_field_summary_irr_without_sign_change_is_nan_not_zero():
    """Main returned 0.0 from FieldEconomicSummary.calculate_irr."""
    summary = FieldEconomicSummary().generate_summary(
        {"revenue": pd.Series([1.0, 1.0]), "opex": pd.Series([2.0, 2.0]), "capex": 5}
    )
    assert math.isnan(summary["irr"])
    assert summary["payback_period"] == math.inf


@pytest.fixture
def dashboard():
    return FieldAggregationDashboard(
        FieldAggregationConfig(field_name="F", include_verification=False)
    )


def test_economic_rollup_without_revenue_has_no_zero_npv(dashboard):
    """Main reported field_npv 0 when no well had revenue (not evaluated)."""
    wells = [{"economic_data": {"opex": 10.0}}, {"economic_data": {}}]
    rollup = dashboard._calculate_economic_rollup(wells)
    assert rollup["field_npv"] is None
    assert rollup["profit_margin"] is None


def test_economic_rollup_says_how_many_wells_it_covers(dashboard):
    """Main summed revenue over the wells that had it and said nothing."""
    wells = [
        {"economic_data": {"revenue": 100.0, "opex": 10.0}},
        {"economic_data": {"revenue": 50.0, "opex": 5.0}},
        {"api_number": "x"},
    ]
    rollup = dashboard._calculate_economic_rollup(wells)
    assert rollup["total_revenue"] == 150.0
    assert rollup["coverage"] == "total over 2 of 3 wells; 1 without data"


def test_production_rollup_says_how_many_wells_it_covers(dashboard):
    """Main divided the total by every well, including wells with no data."""
    prod = pd.DataFrame({"oil_bbls": [10.0, 20.0]})
    wells = [{"production_data": prod}, {"production_data": prod}, {"api": "x"}]
    summary = dashboard.create_field_rollup(wells)["production_summary"]
    assert summary["total_oil_bbls"] == 60.0
    assert summary["coverage"] == "total over 2 of 3 wells; 1 without data"
    assert summary["oil_per_well"] == 30.0


def test_compare_economics_missing_npv_is_not_ranked_as_zero():
    """Main ranked a field with no NPV (read as 0) above a field with NPV -5."""
    result = FieldComparator().compare_economics(
        {"A": {"economics": {"npv": -5.0}}, "B": {"economics": {}}}
    )
    assert result["npv_ranking"] == {"A": 1}
    assert result["npv_not_evaluated"] == ["B"]


def test_comparison_matrix_missing_npv_is_nan_not_zero():
    """Main wrote npv 0 for a field without economics, ranked above a loss."""
    matrix = (
        FieldComparator()
        .generate_comparison_matrix(
            {
                "A": {"production": {"oil_total": 1}, "economics": {"npv": -5.0}},
                "B": {"production": {"oil_total": 2}},
            }
        )
        .set_index("field")
    )
    assert math.isnan(matrix.loc["B", "npv"])
    assert matrix.loc["A", "npv_rank"] == 1


def test_economic_metrics_payback_without_capex_is_not_zero():
    """Main reported payback 0.0 and ROI 0 from an assumed zero CAPEX."""
    from worldenergydata.well_production_dashboard.well_production import (
        WellProductionDashboard,
    )

    dash = WellProductionDashboard()
    dash.well_data = pd.DataFrame(
        {"well_id": ["w", "w"], "revenue": [10.0, 10.0], "opex": [1.0, 1.0]}
    )
    metrics = dash.create_economic_metrics("w")
    assert metrics["payback_period"] is None
    assert metrics["roi"] is None
    assert "capex" in metrics["not_evaluated"]["payback_period"]


def test_cli_analyze_unknown_well_does_not_print_zero_npv():
    """Main printed 'NPV: $0.00' and 'Decline Rate: 0.00%' for a well with no data."""
    from click.testing import CliRunner

    from worldenergydata.well_production_dashboard.cli import cli

    result = CliRunner().invoke(cli, ["analyze", "NO_SUCH_WELL"])
    assert result.exit_code == 0, result.output
    assert "$0.00" not in result.output
    assert "0.00%" not in result.output
    assert "NPV: not evaluated" in result.output


def _api(frame):
    from unittest.mock import Mock

    from worldenergydata.well_production_dashboard.api_enhanced import (
        EnhancedDashboardAPI,
    )

    dashboard = Mock()
    dashboard.well_data = frame
    dashboard.verification_results = {}
    return EnhancedDashboardAPI(dashboard=dashboard)


def test_real_time_metrics_has_no_hard_coded_normal_badge():
    """Main always returned anomaly status 'normal' with confidence 0.95."""
    frame = pd.DataFrame(
        {"well_id": ["W", "W"], "oil_rate": [10.0, 9.0], "gas_rate": [1.0, 1.0]}
    )
    response = _api(frame).get_real_time_metrics("W")
    assert response["anomaly_detection"]["status"] == "not evaluated"
    assert response["anomaly_detection"]["confidence"] is None


def test_real_time_metrics_missing_rate_is_not_zero_or_a_trend():
    """Main reported water 0 for an absent column and 'down' for a NaN rate."""
    frame = pd.DataFrame(
        {"well_id": ["W", "W"], "oil_rate": [10.0, np.nan], "gas_rate": [1.0, 2.0]}
    )
    response = _api(frame).get_real_time_metrics("W")
    assert response["current_rates"]["water"] is None
    assert response["current_rates"]["oil"] is None
    assert response["trend"]["oil"] == "not evaluated"
    assert response["trend"]["gas"] == "up"


def test_export_summary_without_data_is_not_zero():
    """Main reported total oil 0 and average quality 0 when no data was given."""
    from worldenergydata.well_production_dashboard.export_manager import (
        WellDashboardExportManager as ExportManager,
    )

    summary = ExportManager()._create_summary({})
    assert summary["total_production_oil"] is None
    assert summary["average_quality_score"] is None


def test_export_summary_total_states_rows_without_data():
    """Main summed oil over the rows that had it and said nothing of the rest."""
    from worldenergydata.well_production_dashboard.export_manager import (
        WellDashboardExportManager as ExportManager,
    )

    frame = pd.DataFrame({"oil_production": [10.0, np.nan, 5.0]})
    summary = ExportManager()._create_summary({"well_data": frame})
    assert summary["total_production_oil"] == 15.0
    assert summary["coverage"]["oil_production"] == (
        "total over 2 of 3 rows; 1 without data"
    )


def test_verification_badge_without_score_is_not_zero_percent():
    """Main's tooltip read 'Pending - Quality: 0.00%' when no score was recorded."""
    section = _view().create_verification_section(
        pd.DataFrame({"status": ["pending"], "date": ["2024-01-01"]})
    )
    badge = section["current_status"]
    assert badge["quality_score"] is None
    assert "0.00%" not in badge["tooltip"]
    assert "Quality: not evaluated" in badge["tooltip"]


def test_verification_badge_nan_score_is_not_nan_text():
    """Main's tooltip read 'Quality: nan%' for a NaN score."""
    from worldenergydata.well_production_dashboard.views_verification import (
        VerificationStatusBadge,
    )

    badge = VerificationStatusBadge().create("verified", float("nan"), "2024-01-01")
    assert "nan" not in badge["tooltip"].lower()
