"""PRO-123: SODIR summaries and charts show missing results as such."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from worldenergydata.sodir.analysis import (  # noqa: E402
    AnalysisConfig,
    FieldAnalysisResult,
    SodirAnalysis,
)
from worldenergydata.sodir.npv_norway import CashFlowResult  # noqa: E402
from worldenergydata.sodir.visualization import SodirVisualizer  # noqa: E402


def test_portfolio_reports_how_many_fields_each_total_covers(tmp_path):
    analysis = SodirAnalysis(
        AnalysisConfig(input_path=str(tmp_path), output_path=str(tmp_path))
    )
    analysis.data = {
        "fields": pd.DataFrame(
            {
                "field_name": ["A", "B", "C"],
                "recoverable_oil_mmbbl": [10.0, np.nan, 5.0],
                "recoverable_gas_bcf": [np.nan, np.nan, np.nan],
                "water_depth_m": [100.0, 200.0, 300.0],
                "recovery_factor": [0.4, 0.5, np.nan],
                "status": ["PRODUCING"] * 3,
            }
        )
    }
    result = analysis.analyze_portfolio()
    # Main: total_recoverable_gas 0.0 over 3 fields with no count of fields.
    assert result["total_fields"] == 3
    assert result["recoverable_oil_field_count"] == 2
    assert result["recoverable_gas_field_count"] == 0
    assert result["recovery_factor_field_count"] == 2


def test_field_summary_missing_metrics_are_none_not_zero():
    summary = FieldAnalysisResult(field_name="Empty", metrics={}).summary()
    # Main reported economic_viability 0 for a metric never evaluated.
    assert summary["key_metrics"]["economic_viability"] is None


def _cashflow_result(irr, metrics):
    frame = pd.DataFrame({"revenue": [1.0], "opex": [0.0], "capex": [0.0]})
    return CashFlowResult(
        npv=-5e6,
        irr=irr,
        payback_period=None,
        cash_flows=frame,
        tax_payments=pd.DataFrame({"total_tax": [0.0]}),
        metrics=metrics,
    )


def test_cashflow_summary_zero_irr_exists_and_missing_pi_is_none():
    summary = _cashflow_result(0.0, {}).summary()
    # Main: an IRR of exactly 0 % was reported as None, a missing PI as 0.
    assert summary["irr_pct"] == 0.0
    assert summary["profit_to_investment_ratio"] is None
    assert summary["npv_mmusd"] == -5.0
    assert _cashflow_result(None, {}).summary()["irr_pct"] is None


def test_production_rate_comparison_does_not_plot_placeholder_values():
    chart = SodirVisualizer()._create_comparison_chart({}, {}, "production_rate")
    try:
        ax = chart["figure"].axes[0]
        # Main drew bars of Norway 100/500 and US Gulf 80/300 labelled as data.
        assert len(ax.patches) == 0
        assert chart["status"] == "not_established"
        assert "not established" in ax.texts[0].get_text()
    finally:
        plt.close("all")


def test_ranking_title_counts_fields_without_data():
    df = pd.DataFrame(
        {"field_name": ["A", "B", "C"], "recoverable_oil_mmbbl": [3.0, np.nan, 1.0]}
    )
    chart = SodirVisualizer().create_field_ranking_chart(df, top_n=20)
    try:
        title = chart["figure"].axes[0].get_title()
        # Main titled the chart "Top 3 Fields" and labelled the missing bar " nan".
        assert title.startswith("Top 2 Fields")
        labels = [t.get_text() for t in chart["figure"].axes[0].texts]
        assert all("nan" not in label for label in labels)
        assert "1 of 3 fields without data" in title
    finally:
        plt.close("all")
