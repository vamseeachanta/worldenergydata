"""Regression cases for well production reports and interactive selections."""

import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.export_manager import (
    ExportConfiguration,
    VerificationMetadata,
    WellDashboardExportManager,
)
from worldenergydata.well_production_dashboard.interactive_components import (
    DataFreshnessIndicator,
    DateRangeSelector,
    FilterChain,
    FilterConfig,
    InteractiveDashboardComponents,
    QualityFilter,
    WellChartLibrary,
)


@pytest.fixture
def manager():
    return WellDashboardExportManager()


def test_failed_json_overwrite_preserves_report(manager, tmp_path):
    path = tmp_path / "report.json"
    original = json.dumps({"report": "x" * 832}).encode()
    path.write_bytes(original)
    bad = {"economic_metrics": {pd.Timestamp("2025-01-01"): 1}}
    assert not manager.export_to_json(bad, path, ExportConfiguration()).success
    assert len(original) == 846
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("field", ["quality_score", "data_completeness"])
@pytest.mark.parametrize(
    "value", [True, np.bool_(True), None, np.nan, np.inf, -0.1, 1.2, "1"]
)
def test_invalid_verification_fraction(manager, field, value):
    metadata = VerificationMetadata(quality_score=0.9)
    setattr(metadata, field, value)
    with pytest.raises(ValueError):
        manager.get_quality_assessment(metadata)
    with pytest.raises(ValueError):
        manager.add_verification_report({}, metadata)
    with pytest.raises(ValueError):
        metadata.to_dict()


@pytest.mark.parametrize(
    "selection",
    [
        {"wells_filter": ["A"]},
        {"date_range": ("2024-01-01", "2024-01-31")},
        {"quality_threshold": 0.8},
    ],
)
def test_filtered_sections(manager, selection, tmp_path):
    frame = pd.DataFrame(
        {
            "well_name": ["A", "B"],
            "date": ["2024-01-31 12:00", "2024-02-01 12:00"],
            "oil_production": [100, 300],
            "quality_score": [0.95, 0.55],
        }
    )
    config = ExportConfiguration(formats=["json"], **selection)
    data = {"well_data": frame, "economic_metrics": {"total_revenue": 4000}}
    (result,) = manager.export_batch(data, str(tmp_path / "batch"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "batch.json").read_text())
    assert report["summary"]["total_wells"] == 1
    assert report["summary"]["total_production_oil"] == 100
    assert report["summary"]["average_quality_score"] == 0.95
    assert report["production_data"]["Well Name"] == ["A"]
    assert [row["well_name"] for row in report["raw_data"]] == ["A"]
    assert "economic_data" not in report
    path = tmp_path / "direct.json"
    assert manager.export_to_json(data, path, config).success
    direct = json.loads(path.read_text())
    assert [row["well_name"] for row in direct["well_data"]] == ["A"]
    assert "economic_metrics" not in direct
    excel = manager._prepare_excel_data(data, config)
    assert excel["Production Data"]["Well Name"].tolist() == ["A"]
    pdf = manager._prepare_pdf_data(data, config)
    assert pdf["sections"][0]["content"]["total_production_oil"] == 100
    assert len(frame) == 2


def test_missing_quantities_are_unknown(manager):
    frame = pd.DataFrame(
        {
            "revenue": [7000],
            "operating_cost": [1000],
            "net_income": [6000],
            "cumulative_oil": [1100],
        }
    )
    rows = manager.format_bsee_standard(frame)
    assert rows["Revenue ($)"] == [7000]
    assert rows["Operating Cost ($)"] == [1000]
    assert rows["Net Income ($)"] == [6000]
    assert rows["Cumulative Oil (BBL)"] == [1100]
    assert rows["Cumulative Gas (MCF)"] == [None]
    assert manager.format_bsee_standard(frame[["revenue"]])["Net Income ($)"] == [None]


def test_numeric_production_totals(manager):
    frame = pd.DataFrame(
        {"oil_production": ["100", "300"], "gas_production": ["50", "150"]}
    )
    summary = manager._create_summary({"well_data": frame})
    assert summary["total_production_oil"] == 400
    assert summary["total_production_gas"] == 200


@pytest.mark.parametrize("bad", [True, np.bool_(False), "bad", "", np.inf])
def test_invalid_production(manager, bad):
    frame = pd.DataFrame({"oil_production": [100, bad]})
    with pytest.raises(ValueError):
        manager.prepare_export_data({"well_data": frame}, ExportConfiguration())


@pytest.mark.parametrize("key", ["well_id", "well_name"])
def test_distinct_wells(manager, key):
    frame = pd.DataFrame(
        {key: ["A", "A"], "date": ["2024-01", "2024-02"], "oil_production": [100, 300]}
    )
    summary = manager._create_summary({"well_data": frame})
    assert summary["total_wells"] == 1
    assert summary["total_production_oil"] == 400


def test_json_missing_observations(manager, tmp_path):
    frame = pd.DataFrame({"oil_production": [np.nan, 0.0]})
    (result,) = manager.export_batch(
        {"well_data": frame},
        str(tmp_path / "report"),
        ExportConfiguration(formats=["json"]),
    )
    assert result.success, result.error_message
    report = json.loads(
        (tmp_path / "report.json").read_text(), parse_constant=pytest.fail
    )
    assert report["raw_data"][0]["oil_production"] is None
    assert report["production_data"]["Oil Production (BBL)"] == [None, 0.0]


def test_unsigned_waterfall():
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=2),
            "oil": np.array([1000, 900], dtype="uint16"),
        }
    )
    figure = WellChartLibrary().create_waterfall_chart(frame)
    assert list(figure.data[0].y) == [1000, -100]


def test_mixed_scores():
    frame = pd.DataFrame({"quality_score": [95, 30, "N/A"]})
    selected = InteractiveDashboardComponents().apply_all_filters(
        frame, {"quality_min": 70}
    )
    assert selected["quality_score"].tolist() == [95]


def test_failed_filter_propagates():
    chain = FilterChain()
    chain.add_filter("bad", lambda frame: frame["missing"])
    with pytest.raises(KeyError):
        chain.apply(pd.DataFrame({"quality_score": [30]}))


def test_missing_evidence():
    frame = pd.DataFrame({"well_name": ["W1"], "quality_score": [30]})
    assert QualityFilter().filter_by_status(frame, ["verified"]).empty
    assert QualityFilter().filter_by_quality(frame[["well_name"]]).empty


def test_configured_threshold():
    components = InteractiveDashboardComponents(
        FilterConfig(anomaly_threshold=1.5)
    ).initialize_components()
    flags = components["anomaly_highlighter"].detect_anomalies(
        pd.Series([100, 100, 100, 100, 200])
    )
    assert flags == [False, False, False, False, True]


@pytest.mark.parametrize("days", [7, 30, 90])
def test_calendar_presets(days):
    selector = DateRangeSelector()
    bounds = selector.get_preset_ranges()[f"Last {days} Days"]
    frame = pd.DataFrame({"date": pd.date_range(end=bounds[1], periods=91), "oil": 100})
    assert selector.filter_by_date_range(frame, *bounds)["oil"].sum() == days * 100


def test_inclusive_end_date():
    frame = pd.DataFrame(
        {"date": pd.date_range("2024-01-01 12:00", periods=3), "oil": [100, 110, 200]}
    )
    dashboard = InteractiveDashboardComponents()
    filters = {"date_start": "2024-01-01", "date_end": "2024-01-02"}
    assert dashboard.apply_all_filters(frame, filters)["oil"].sum() == 210
    filters["date_end"] = "2024-01-02 00:00"
    assert dashboard.apply_all_filters(frame, filters)["oil"].sum() == 100
    filters["date_end"] = "2024-01-02 11:59"
    assert dashboard.apply_all_filters(frame, filters)["oil"].sum() == 100


def test_all_time():
    selector = DateRangeSelector()
    frame = pd.DataFrame({"date": ["1999-01-01", "2001-01-01"], "oil": [150, 100]})
    bounds = selector.get_preset_ranges()["All Time"]
    assert selector.filter_by_date_range(frame, *bounds)["oil"].sum() == 250


def test_future_updates():
    now = datetime.now()
    future = now + timedelta(days=7, hours=1)
    frame = pd.DataFrame({"last_updated": [now - timedelta(days=45), future]})
    info = DateRangeSelector().calculate_freshness(frame)
    assert (info["days_old"], info["freshness_score"], info["status"]) == (
        45,
        0,
        "outdated",
    )
    assert DateRangeSelector().calculate_freshness(frame.tail(1))["status"] == "unknown"
    badge = DataFreshnessIndicator().create_freshness_badge(future)
    assert badge["status"] == "unknown"
    assert badge["color"] != "success"
