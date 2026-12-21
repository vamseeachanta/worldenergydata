"""Independent checks on well and field totals, rankings and monthly NPV."""

import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.field_aggregation import (
    FieldAggregationConfig,
    FieldAggregationDashboard,
    FieldComparator,
    FieldEconomicSummary,
)
from worldenergydata.well_production_dashboard.well_production import (
    WellProductionDashboard,
)


@pytest.fixture
def dashboard():
    return FieldAggregationDashboard(
        FieldAggregationConfig("F", include_verification=False)
    )


def test_monthly_field_rollup_and_headline_agree(dashboard):
    # Joint monthly operating flow 7 + 3 for one year. The first is at t=0,
    # as is the initial outlay. Each term is discounted in fractions of a year.
    wells = [
        {"economic_data": {"revenue": 9, "opex": 2, "capex": 60}},
        {"economic_data": {"revenue": 3, "opex": 0, "capex": 40}},
    ]
    expected = sum(10 / 1.10 ** (month / 12) for month in range(12)) - 100
    result = dashboard.create_field_dashboard(wells)
    rollup = result["field_rollup"]["economic_summary"]
    assert rollup["field_npv"] == pytest.approx(expected)
    assert "10.0 % a year" in rollup["npv_basis"]
    assert "0.797 % a month" in rollup["npv_basis"]
    assert result["economic_summary"]["npv"] == pytest.approx(expected)
    assert dashboard.create_field_dashboard(wells[::-1])["economic_summary"][
        "npv"
    ] == pytest.approx(expected)


@pytest.mark.parametrize("missing", ["revenue", "opex", "capex"])
def test_incomplete_costs_or_revenue_cannot_establish_field_npv(dashboard, missing):
    econ = {"revenue": 10, "opex": 0, "capex": 0}
    incomplete = econ.copy()
    del incomplete[missing]
    wells = [{"economic_data": econ}, {"api_number": "W2", "economic_data": incomplete}]
    summary = dashboard.create_field_rollup(wells)["economic_summary"]
    assert summary["field_npv"] is None
    assert "W2" in summary["not_evaluated"][missing]
    if missing != "capex":
        assert summary["profit_margin"] is None


def test_missing_month_contaminates_only_dependent_totals(dashboard):
    frame = pd.DataFrame(
        {"oil_bbls": [10, None], "gas_mcf": [0, 0], "water_bbls": [5, 5]}
    )
    wells = [{"api_number": "W", "production_data": frame}]
    totals = dashboard.create_field_rollup(wells)["production_summary"]
    assert totals["total_oil_bbls"] is None and totals["oil_per_well"] is None
    assert totals["total_gas_mcf"] == 0 and totals["total_water_bbls"] == 10
    assert "W" in str(totals["not_evaluated"]["oil_bbls"])
    assert "1" in str(totals["not_evaluated"]["oil_bbls"])
    metrics = dashboard.calculate_field_metrics(wells)
    assert metrics["average_production_per_well"] is None
    assert metrics["water_cut"] is None and metrics["gas_oil_ratio"] is None
    assert pd.isna(dashboard.aggregate_field_data(wells)["total_oil"])


def test_no_rows_are_not_a_reporting_well(dashboard):
    wells = [{"production_data": pd.DataFrame()}]
    totals = dashboard.create_field_rollup(wells)["production_summary"]
    assert totals["wells_with_data"] == 0
    assert totals["total_oil_bbls"] is None


@pytest.mark.parametrize("opex", [None, [1, None]])
def test_well_metrics_do_not_impute_missing_expenses(opex):
    dashboard = WellProductionDashboard()
    data = pd.DataFrame({"well_id": ["W", "W"], "revenue": [10, 10]})
    if opex is not None:
        data["opex"] = opex
    dashboard.well_data = data
    metrics = dashboard.create_economic_metrics("W")
    assert metrics["total_revenue"] == 20
    for key in ("npv", "total_opex", "profit", "profit_margin"):
        assert metrics[key] is None
        assert "opex" in metrics["not_evaluated"][key]


def test_incomplete_monthly_inputs_are_not_break_even():
    summary = FieldEconomicSummary().generate_summary(
        {"revenue": pd.Series([10, 10]), "opex": pd.Series([1, None]), "capex": 0}
    )
    assert summary["profit_margin"] is None
    assert summary["npv"] is None
    assert "1" in str(summary["not_evaluated"]["opex"])


def test_missing_field_is_not_a_winner_or_a_zero_in_statistics():
    fields = {"unknown": {}, "reported": {"production": {"oil_total": 0}}}
    result = FieldComparator().compare_production(fields)
    assert result["best_performer"] == "reported"
    assert result["rankings"] == {"reported": 1}
    assert result["not_evaluated"] == ["unknown"]
    assert (
        FieldComparator().compare_production({"unknown": {}})["best_performer"] is None
    )
    matrix = FieldComparator().generate_comparison_matrix(fields).set_index("field")
    assert pd.isna(matrix.loc["unknown", "production_rank"])
    assert pd.isna(matrix.loc["unknown", "economic_rank"])


def test_missing_costs_and_uptime_do_not_create_verdicts():
    fields = {"A": {"economics": {"revenue": 10}}}
    comp = FieldComparator()
    assert comp.compare_economics(fields)["profit_margins"]["A"] is None
    assert comp.compare_economics(fields)["roi_comparison"]["A"] is None
    assert comp.compare_efficiency(fields)["efficiency_scores"]["A"] is None


def test_report_header_uses_same_measured_oil_as_rollup(dashboard):
    wells = [{"production_data": pd.DataFrame({"oil_bbls": [10, 0]})}]
    data = dashboard.aggregate_field_data(wells)
    assert data["total_oil"] == 10
    assert pd.isna(data["total_gas"])


def test_unreported_production_is_not_a_unit_of_output():
    summary = FieldEconomicSummary().generate_summary(
        {"revenue": pd.Series([10]), "opex": pd.Series([1]), "capex": 0}
    )
    assert summary["break_even_price"] is None
    assert "production" in summary["not_evaluated"]
