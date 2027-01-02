"""Regression cases for well production reports and interactive selections."""

import json
import os
import stat
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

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


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
def test_json_report_permissions(manager, tmp_path):
    path = tmp_path / "report.json"
    reference = tmp_path / "normal.json"
    reference.write_text("{}")
    assert manager.export_to_json({}, path, ExportConfiguration()).success
    assert stat.S_IMODE(path.stat().st_mode) == stat.S_IMODE(reference.stat().st_mode)

    path.chmod(0o640)
    assert manager.export_to_json({}, path, ExportConfiguration()).success
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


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
    "value",
    [
        True,
        np.bool_(True),
        None,
        np.nan,
        np.inf,
        -0.1,
        1.2,
        "1",
        np.timedelta64(1, "ns"),
        np.ma.masked,
        1 + 0j,
    ],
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
            "well_id": ["W1", "W2"],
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


@pytest.mark.parametrize("wells", [["missing"], ["W1", "missing"]])
def test_unmatched_well_fails_export(manager, tmp_path, wells):
    frame = pd.DataFrame({"well_id": ["W1", "W2"], "well_name": ["A", "B"]})
    data = {"well_data": frame}
    config = ExportConfiguration(wells_filter=wells, formats=["json", "excel", "pdf"])
    for fmt in config.formats:
        export = getattr(manager, f"export_to_{fmt}")
        result = export(data, tmp_path / f"report.{fmt}", config)
        assert not result.success
        assert "missing" in result.error_message
    with pytest.raises(ValueError, match="missing"):
        manager.export_batch(data, str(tmp_path / "batch"), config)
    assert not list(tmp_path.iterdir())


def test_mixed_well_ids_and_names(manager):
    frame = pd.DataFrame({"well_id": [1, 2, 3], "well_name": ["A", "B", "C"]})
    config = ExportConfiguration(wells_filter=[1, "B"])
    report = manager.prepare_export_data({"well_data": frame}, config)
    assert report["production_data"]["Well Name"] == ["A", "B"]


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


def test_default_quality_filter():
    frame = pd.DataFrame({"quality_score": [95, None, 30]})
    selected = InteractiveDashboardComponents().apply_all_filters(
        frame, {"quality_min": "all"}
    )
    pd.testing.assert_frame_equal(selected, frame)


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


# Round 2 review points.
def _noon_frame():
    return pd.DataFrame(
        {"date": pd.date_range("2024-01-01 12:00", periods=2), "oil": [100, 110]}
    )


@pytest.mark.parametrize(
    "end, expected",
    [
        (datetime(2024, 1, 2, 0, 0), 100),
        (pd.Timestamp("2024-01-02"), 100),
        ("2024-01-02T00:00", 100),
        ("2024-01-02", 210),
        (datetime(2024, 1, 2).date(), 210),
        (datetime(2024, 1, 2, 12, 0), 210),
    ],
)
def test_explicit_midnight_cutoff(end, expected):
    selector = DateRangeSelector()
    selected = selector.filter_by_date_range(_noon_frame(), "2024-01-01", end)
    assert selected["oil"].sum() == expected


@pytest.mark.parametrize("start, expected", [(None, 210), ("2024-01-02", 110)])
def test_cleared_end_date(start, expected):
    selected = DateRangeSelector().filter_by_date_range(_noon_frame(), start, None)
    assert selected["oil"].sum() == expected


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.nan,
        pd.NaT,
        20240102,
        np.int32(20240102),
        np.timedelta64(1, "D"),
        timedelta(days=1),
        1 + 2j,
        "not a date",
        "",
        np.ma.masked,
    ],
)
def test_invalid_date_bounds(bad):
    selector = DateRangeSelector()
    with pytest.raises(ValueError):
        selector.filter_by_date_range(_noon_frame(), "2024-01-01", bad)
    with pytest.raises(ValueError):
        selector.filter_by_date_range(_noon_frame(), bad, "2024-01-02")


@pytest.mark.parametrize(
    "bad", [True, 20240101, np.int32(1), np.timedelta64(1, "D"), 1 + 2j, "nope"]
)
def test_invalid_date_values(bad):
    frame = pd.DataFrame({"date": ["2024-01-01", bad], "oil": [100, 110]})
    with pytest.raises((ValueError, TypeError)):
        DateRangeSelector().filter_by_date_range(frame, None, "2024-01-02")


def test_missing_dates_are_not_selected():
    frame = pd.DataFrame({"date": ["2024-01-01", None, np.nan], "oil": [100, 1, 2]})
    selected = DateRangeSelector().filter_by_date_range(frame, None, "2024-01-02")
    assert selected["oil"].sum() == 100


def test_mixed_date_text(manager, tmp_path):
    frame = pd.DataFrame(
        {
            "well_id": ["W1", "W1"],
            "date": ["2024-01-01", "2024-01-02 12:00"],
            "oil_production": [100, 110],
            "quality_score": [0.9, 0.9],
        }
    )
    selected = DateRangeSelector().filter_by_date_range(
        frame, "2024-01-01", "2024-01-02"
    )
    assert selected["oil_production"].sum() == 210
    config = ExportConfiguration(
        formats=["json"], date_range=("2024-01-01", "2024-01-02")
    )
    (result,) = manager.export_batch(
        {"well_data": frame}, str(tmp_path / "mixed"), config
    )
    assert result.success, result.error_message
    report = json.loads((tmp_path / "mixed.json").read_text())
    assert report["summary"]["total_production_oil"] == 210


def test_absent_quality_column(manager, tmp_path):
    frame = pd.DataFrame(
        {
            "well_id": ["A", "B"],
            "date": ["2024-01-01", "2024-01-02"],
            "oil_production": [100, 110],
        }
    )
    config = ExportConfiguration(
        formats=["json"], quality_threshold=0.8, include_verification=False
    )
    (result,) = manager.export_batch({"well_data": frame}, str(tmp_path / "q"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "q.json").read_text())
    assert report["raw_data"] == []
    assert report["summary"]["total_wells"] == 0


@pytest.mark.parametrize("missing", [None, np.nan, "", "  "])
def test_well_name_fallback(manager, tmp_path, missing):
    frame = pd.DataFrame(
        {
            "well_id": [missing, missing],
            "well_name": ["A", "B"],
            "oil_production": [100, 110],
        }
    )
    assert manager._create_summary({"well_data": frame})["total_wells"] == 2
    config = ExportConfiguration(formats=["json"], wells_filter=["A"])
    (result,) = manager.export_batch({"well_data": frame}, str(tmp_path / "w"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "w.json").read_text())
    assert report["summary"]["total_wells"] == 1
    assert report["summary"]["total_production_oil"] == 100


def test_blank_ids_without_names(manager):
    frame = pd.DataFrame({"well_id": ["", ""], "oil_production": [100, 110]})
    assert manager._create_summary({"well_data": frame})["total_wells"] is None
    with pytest.raises(ValueError):
        manager.prepare_export_data(
            {"well_data": frame}, ExportConfiguration(wells_filter=["A"])
        )


def test_integer_ids(manager):
    frame = pd.DataFrame(
        {"well_id": np.array([7, 7, 8], dtype="int32"), "oil_production": [1, 2, 3]}
    )
    assert manager._create_summary({"well_data": frame})["total_wells"] == 2


@pytest.mark.parametrize(
    "wells", ["A", [None], [np.nan], [""], [True], [np.timedelta64(1, "D")]]
)
def test_invalid_wells_filter(manager, wells):
    frame = pd.DataFrame({"well_id": ["A"], "oil_production": [100]})
    with pytest.raises(ValueError):
        manager.prepare_export_data(
            {"well_data": frame}, ExportConfiguration(wells_filter=wells)
        )


@pytest.mark.parametrize(
    "threshold", [np.timedelta64(0, "ns"), True, np.nan, None, 1.5, "0.8"]
)
def test_invalid_export_threshold(manager, threshold):
    frame = pd.DataFrame({"well_id": ["A"], "quality_score": [0.9]})
    config = ExportConfiguration(wells_filter=["A"])
    config.quality_threshold = threshold
    if threshold is None:
        manager.prepare_export_data({"well_data": frame}, config)
        return
    with pytest.raises(ValueError):
        manager.prepare_export_data({"well_data": frame}, config)


def test_int32_export_threshold(manager):
    frame = pd.DataFrame({"well_id": ["A", "B"], "quality_score": [1.0, 0.5]})
    config = ExportConfiguration(quality_threshold=np.int32(1))
    data = manager.prepare_export_data({"well_data": frame}, config)
    assert data["summary"]["total_wells"] == 1


@pytest.mark.parametrize(
    "dates",
    [
        ["2024-01-02T08:00:00-06:00", "2024-07-02T08:00:00-05:00"],
        ["2024-01-02", "2024-07-02T08:00:00Z"],
    ],
)
def test_mixed_utc_offsets_export(manager, tmp_path, dates):
    frame = pd.DataFrame(
        {"well_id": ["A", "B"], "date": dates, "oil_production": [100, 110]}
    )
    config = ExportConfiguration(
        formats=["json"],
        date_range=("2024-01-01", "2024-12-31"),
        include_verification=False,
    )
    (result,) = manager.export_batch(
        {"well_data": frame}, str(tmp_path / "offsets"), config
    )
    assert result.success, result.error_message
    report = json.loads((tmp_path / "offsets.json").read_text())
    assert report["summary"]["total_production_oil"] == 210


def test_offsets_keep_local_calendar_day():
    # 20:00 at -06:00 on 31 Dec is 02:00 UTC on 1 Jan; the observation's day is 31 Dec.
    frame = pd.DataFrame(
        {
            "date": ["2024-12-31T20:00:00-06:00", "2024-06-30T23:30:00+05:00"],
            "oil": [100, 110],
        }
    )
    selector = DateRangeSelector()
    assert selector.filter_by_date_range(frame, None, "2024-12-31")["oil"].sum() == 210
    assert selector.filter_by_date_range(frame, "2025-01-01", None).empty
    assert (
        selector.filter_by_date_range(frame, "2024-06-30", "2024-06-30")["oil"].sum()
        == 110
    )


def test_freshness_with_mixed_offsets():
    now = pd.Timestamp.now(tz="UTC")
    frame = pd.DataFrame(
        {
            "last_updated": [
                (now - pd.Timedelta(days=10)).tz_convert("-05:00").isoformat(),
                (now - pd.Timedelta(days=2)).tz_convert("+09:00").isoformat(),
            ]
        }
    )
    freshness = DateRangeSelector().calculate_freshness(frame)
    assert freshness["days_old"] == 2
    assert freshness["status"] == "recent"


@pytest.mark.parametrize(
    "bad",
    [
        np.nan,
        None,
        float("inf"),
        -1.0,
        0,
        True,
        np.bool_(True),
        np.timedelta64(3, "ns"),
        1 + 2j,
        "3",
    ],
)
def test_invalid_anomaly_threshold(bad):
    with pytest.raises(ValueError):
        InteractiveDashboardComponents(
            FilterConfig(anomaly_threshold=bad)
        ).initialize_components()


def test_numpy_anomaly_threshold():
    # Ten 100s and one 200: mean 109.0909, sample std 30.1511, z = 90.9091 / 30.1511 = 3.0151.
    components = InteractiveDashboardComponents(
        FilterConfig(anomaly_threshold=np.int32(3))
    ).initialize_components()
    flags = components["anomaly_highlighter"].detect_anomalies(
        pd.Series([100] * 10 + [200])
    )
    assert flags == [False] * 10 + [True]


@pytest.mark.parametrize(
    "clock", ["00:00", "12:30:00-05:00", "today", "2024-02-01T05:30+00:70"]
)
def test_update_requires_calendar_date(clock):
    frame = pd.DataFrame({"date": ["2024-01-01", clock]})
    with pytest.raises(ValueError):
        DateRangeSelector().calculate_freshness(frame)


def test_time_only_export_rejected(manager, tmp_path):
    frame = pd.DataFrame(
        {
            "well_id": ["A", "B"],
            "date": ["2024-01-01", "00:00"],
            "oil_production": [100, 300],
        }
    )
    today = datetime.now().date()
    config = ExportConfiguration(formats=["json"], date_range=(today, today))
    with pytest.raises(ValueError):
        manager.export_batch({"well_data": frame}, str(tmp_path / "clock"), config)
    assert not (tmp_path / "clock.json").exists()


def test_time_only_bounds_rejected():
    with pytest.raises(ValueError):
        DateRangeSelector().filter_by_date_range(pd.DataFrame(), None, "00:00")
    for bounds in [("00:00", None), (None, "00:00")]:
        with pytest.raises(ValueError):
            DateRangeSelector().filter_by_date_range(_noon_frame(), *bounds)


@pytest.mark.parametrize(
    "now,update,days,score,status,color",
    [
        ("2026-11-01T06:45Z", "2026-11-01T01:15-06:00", -1, 0, "unknown", "secondary"),
        ("2026-11-02T14:00Z", "2026-10-31T08:30-05:00", 2, 93.34, "recent", "warning"),
        ("2026-03-09T12:00Z", "2026-03-07T06:30-06:00", 1, 96.67, "fresh", "success"),
    ],
)
@pytest.mark.parametrize("badge", [False, True])
def test_elapsed_freshness_across_dst(
    monkeypatch, now, update, days, score, status, color, badge
):
    from worldenergydata.well_production_dashboard import components_filters

    chicago = ZoneInfo("America/Chicago")
    instant = pd.Timestamp(now).to_pydatetime()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return instant.astimezone(chicago).replace(tzinfo=None)
            return instant.astimezone(tz)

        @classmethod
        def fromtimestamp(cls, stamp, tz=None):
            if tz is None:
                return datetime.fromtimestamp(stamp, chicago).replace(tzinfo=None)
            return datetime.fromtimestamp(stamp, tz)

    monkeypatch.setattr(components_filters, "datetime", Clock)
    if badge:
        local = Clock.fromisoformat(update).astimezone(chicago)
        indicator = DataFreshnessIndicator()
        result = indicator.create_freshness_badge(local)
        assert (result["status"], result["color"]) == (status, color)
        assert indicator.calculate_age(local)["days"] == days
    else:
        frame = pd.DataFrame({"last_updated": [update]})
        info = DateRangeSelector().calculate_freshness(frame)
        assert (info["days_old"], info["freshness_score"], info["status"]) == (
            days,
            score,
            status,
        )


def test_freshness_input_domain():
    indicator = DataFreshnessIndicator()
    selector = DateRangeSelector()
    for value in [
        "00:00",
        "bad",
        True,
        np.bool_(False),
        np.int32(1),
        np.ma.masked,
        np.timedelta64(1, "s"),
        timedelta(days=1),
        1 + 2j,
    ]:
        with pytest.raises(ValueError):
            indicator.calculate_age(value)
        with pytest.raises(ValueError):
            selector.calculate_freshness(
                pd.DataFrame({"last_updated": [value]}, dtype=object)
            )
    for missing in [None, pd.NA, pd.NaT, np.nan]:
        with pytest.raises(ValueError):
            indicator.calculate_age(missing)
        frame = pd.DataFrame({"last_updated": [missing, missing]})
        assert selector.calculate_freshness(frame)["status"] == "unknown"


@pytest.mark.parametrize(
    "oil,bars",
    [
        ([100, pd.NA, 130], [100, None, None]),
        ([pd.NA, np.int32(110), 100], [None, None, -10]),
        ([100, 110, pd.NA], [100, 10, None]),
        ([pd.NA] * 3, [None] * 3),
        ([pd.NaT] * 3, [None] * 3),
    ],
)
def test_nullable_waterfall(oil, bars):
    frame = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=3), "oil": oil})
    figure = WellChartLibrary().create_waterfall_chart(frame)
    assert json.loads(figure.to_json())["data"][0]["y"] == bars


def test_waterfall_measurements():
    for bad in [
        True,
        np.bool_(True),
        np.ma.masked,
        np.timedelta64(1, "D"),
        timedelta(days=1),
        datetime(2024, 1, 1),
        np.datetime64("2024-01-01"),
        1 + 2j,
        "bad",
        "",
        np.inf,
    ]:
        frame = pd.DataFrame(
            {"date": pd.date_range("2024-01-01", periods=1), "oil": [bad]}
        )
        with pytest.raises(ValueError):
            WellChartLibrary().create_waterfall_chart(frame)
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=5),
            "oil": [np.nan, "110", np.int32(100), None, 120],
        }
    )
    figure = WellChartLibrary().create_waterfall_chart(frame)
    assert json.loads(figure.to_json())["data"][0]["y"] == [None, None, -10, None, None]


def test_waterfall_requires_dated_rows():
    for bad in [
        pd.NaT,
        True,
        np.bool_(False),
        np.int32(1),
        np.timedelta64(1, "D"),
        np.ma.masked,
        np.nan,
        None,
        1 + 2j,
        "bad",
    ]:
        with pytest.raises(ValueError):
            WellChartLibrary().create_waterfall_chart(
                pd.DataFrame({"date": [bad], "oil": [100]})
            )


def test_dashboard_requires_dataframes():
    selector = DateRangeSelector()
    for bad in [
        None,
        np.nan,
        np.int32(3),
        np.bool_(True),
        True,
        np.ma.masked,
        datetime(2024, 1, 1),
        np.timedelta64(1, "D"),
        1 + 2j,
        "bad",
    ]:
        with pytest.raises(ValueError):
            selector.calculate_freshness(bad)
        with pytest.raises(ValueError):
            selector.filter_by_date_range(bad, None, None)
        with pytest.raises(ValueError):
            WellChartLibrary().create_waterfall_chart(bad)


def test_us_calendar_export(manager, tmp_path):
    frame = pd.DataFrame(
        {
            "well_id": ["W1"] * 3,
            "date": ["12/01/2023", "01/01/2024", "02/01/2024"],
            "oil_production": [100, 110, 120],
        }
    )
    bounds = (datetime(2023, 12, 1), datetime(2024, 2, 1))
    selected = DateRangeSelector().filter_by_date_range(frame, *bounds)
    pd.testing.assert_frame_equal(selected, frame)
    config = ExportConfiguration(formats=["json"], date_range=bounds)
    (result,) = manager.export_batch({"well_data": frame}, str(tmp_path / "us"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "us.json").read_text())
    assert report["summary"]["total_production_oil"] == 330


def test_us_calendar_bounds_include_the_final_day():
    selector = DateRangeSelector()
    frame = pd.DataFrame({"date": ["02/28/2024", "2024-02-29 12:00", "03/01/2024"]})
    selected = selector.filter_by_date_range(frame, "02/29/2024", "02/29/2024")
    assert selected.index.tolist() == [1]
    for invalid in ["02/29/2023", "31/12/2024", "01/01/2024extra", "00:00"]:
        with pytest.raises(ValueError):
            selector.filter_by_date_range(frame, invalid, None)


def test_us_calendar_freshness():
    selector = DateRangeSelector()
    dates = ["12/01/2023", "01/01/2024", "02/01/2024"]
    info = selector.calculate_freshness(pd.DataFrame({"date": dates}))
    expected = selector.calculate_freshness(pd.DataFrame({"date": ["2024-02-01"]}))
    assert info == expected


@pytest.mark.parametrize("day", [datetime(1968, 6, 1), datetime(1970, 1, 1)])
def test_historical_local_freshness(monkeypatch, day):
    # Simulate the Windows limit on converting naive datetimes via localtime.
    class LimitedDateTime(datetime):
        def astimezone(self, tz=None):
            if self.tzinfo is None and self.date() <= datetime(1970, 1, 1).date():
                raise OSError(22, "Invalid argument")
            return super().astimezone(tz)

    original = pd.Timestamp.to_pydatetime

    def limited_datetime(stamp, warn=True):
        return LimitedDateTime.fromisoformat(original(stamp, warn=warn).isoformat())

    monkeypatch.setattr(pd.Timestamp, "to_pydatetime", limited_datetime)
    selector = DateRangeSelector()
    current = selector.calculate_freshness(pd.DataFrame({"date": ["2024-01-01"]}))
    frame = pd.DataFrame({"date": [day.date().isoformat(), "2024-01-01"]})
    assert selector.calculate_freshness(frame) == current
    assert current["status"] == "outdated"
    badge = DataFreshnessIndicator().create_freshness_badge(day)
    assert badge["status"] == "outdated"


def test_observation_zone_requires_tzinfo():
    from worldenergydata.well_production_dashboard.components_filters import (
        _observation_time,
    )

    for invalid in [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        np.int32(1),
        np.timedelta64(1, "h"),
        timedelta(hours=1),
        datetime(2024, 1, 1),
        1j,
        "bad",
    ]:
        with pytest.raises(ValueError):
            _observation_time("2024-01-01T00:00Z", local_zone=invalid)

    zone = ZoneInfo("America/Chicago")
    for fold, hour in [(0, 6), (1, 7)]:
        local = datetime(2026, 11, 1, 1, 15, fold=fold)
        assert _observation_time(local, local_zone=zone) == pd.Timestamp(
            2026, 11, 1, hour, 15, tz="UTC"
        )


@pytest.mark.parametrize("start,expected", [(None, 400), ("2024-02-01", 300)])
def test_name_selects_complete_well_before_date_filter(tmp_path, start, expected):
    from worldenergydata.well_production_dashboard.well_production import (
        WellDashboardConfig,
        WellProductionDashboard,
    )

    dashboard = WellProductionDashboard(
        WellDashboardConfig(title="Production", enable_verification=False)
    )
    dashboard.load_well_data(
        pd.DataFrame(
            {
                "well_id": ["W1", "W1", "W2"],
                "well_name": ["Alpha", None, "Beta"],
                "date": ["2024-01-01", "2024-02-01", "2024-01-01"],
                "oil_production": [100, 300, 250],
            }
        )
    )
    config = ExportConfiguration(
        formats=["json"],
        include_verification=False,
        wells_filter=["Alpha"],
        date_range=(start, None) if start else None,
    )
    (result,) = dashboard.export_dashboard(str(tmp_path / "named"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "named.json").read_text())
    assert report["summary"]["total_production_oil"] == expected
    assert report["summary"]["total_wells"] == 1
    rows = DateRangeSelector().filter_by_date_range(
        dashboard.get_well_data("W1"), start, None
    )
    assert report["raw_data"] == rows.to_dict("records")


def test_name_resolves_all_integer_ids_without_matching_invalid_aliases(manager):
    frame = pd.DataFrame(
        {
            "well_id": np.array([7, 7, 8, 9], dtype="int32"),
            "well_name": ["Alpha", np.nan, "Alpha", True],
        }
    )
    data = {"well_data": frame}
    config = ExportConfiguration(wells_filter=["Alpha", np.int32(7)])
    report = manager.prepare_export_data(data, config)
    assert report["raw_data"]["well_id"].tolist() == [7, 7, 8]
    config.wells_filter = [np.int32(1)]
    with pytest.raises(ValueError, match="Unknown wells"):
        manager.prepare_export_data(data, config)


@pytest.mark.parametrize(
    "dates,latest_time",
    [
        (["2024-01", "2024-02"], (0, 0)),
        (["1/1/2024", "2/1/2024"], (0, 0)),
        (["01/01/2024 08:00:00", "02/01/2024 08:00:00"], (8, 0)),
        (["1/1/2024 8:00:00 AM", "2/1/2024 1:15:00 PM"], (13, 15)),
        (["2024/01/01", "2024/02/01"], (0, 0)),
        (["2024-1-1", "2024-2-1"], (0, 0)),
    ],
)
def test_production_date_formats(tmp_path, dates, latest_time):
    from worldenergydata.well_production_dashboard.well_production import (
        WellDashboardConfig,
        WellProductionDashboard,
    )

    dashboard = WellProductionDashboard(
        WellDashboardConfig(title="Production", enable_verification=False)
    )
    dashboard.load_well_data(
        pd.DataFrame(
            {"well_id": ["W1", "W1"], "date": dates, "oil_production": [100, 300]}
        )
    )
    frame = dashboard.get_well_data("W1")
    bounds = (datetime(2023, 12, 1), datetime(2024, 3, 1))
    selector = DateRangeSelector()
    pd.testing.assert_frame_equal(selector.filter_by_date_range(frame, *bounds), frame)
    latest = pd.DataFrame({"date": [datetime(2024, 2, 1, *latest_time)]})
    assert selector.calculate_freshness(frame) == selector.calculate_freshness(latest)
    config = ExportConfiguration(
        formats=["json"], date_range=bounds, include_verification=False
    )
    (result,) = dashboard.export_dashboard(str(tmp_path / "dates"), config)
    assert result.success, result.error_message
    report = json.loads((tmp_path / "dates.json").read_text())
    assert report["summary"]["total_production_oil"] == 400
    assert [row["date"] for row in report["raw_data"]] == dates


def test_unpadded_us_bounds_distinguish_date_from_midnight():
    selector = DateRangeSelector()
    frame = pd.DataFrame({"date": ["2/29/2024 08:00:00", "2024-03"]})
    assert selector.filter_by_date_range(frame, None, "2/29/2024").index.tolist() == [0]
    assert selector.filter_by_date_range(frame, None, "2/29/2024 00:00:00").empty
    for bad in ["2/29/2023", "2024-13", "2/1/2024 25:00:00", "08:00:00"]:
        with pytest.raises(ValueError):
            selector.filter_by_date_range(frame, bad, None)
