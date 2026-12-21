"""PRO-123: metocean reports show missing and not-evaluated results as such.

Each test feeds a writer a missing value (None), a not-evaluated value (NaN or
an absent key) or an empty result and checks that the output reads neither as
zero, blank nor 'nan'. Synthetic inputs only; no network.
"""

from __future__ import annotations

import csv
import re
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from typer.testing import CliRunner

from worldenergydata.metocean.constants import DataSource
from worldenergydata.metocean.exporters.csv_exporter import CSVExporter
from worldenergydata.metocean.processors.data_harmonizer import HarmonizedObservation
from worldenergydata.metocean.statistics import reporting
from worldenergydata.metocean.statistics.reporting import MetoceanReport
from worldenergydata.metocean.statistics.weather_windows import OperabilityResult
from worldenergydata.metocean.unified.dashboard import MetoceanDashboard
from worldenergydata.metocean.unified.unified_query import MetoceanQuery, MetoceanResult

_NAN_TOKEN = re.compile(r"(?<![A-Za-z])nan(?![A-Za-z])", re.IGNORECASE)


def _report() -> MetoceanReport:
    return MetoceanReport("Synthetic site", lat=28.0, lon=-90.0)


def _result(df: pd.DataFrame) -> MetoceanResult:
    return MetoceanResult(
        query=MetoceanQuery(
            lat=28.5,
            lon=-88.5,
            start_date=datetime(2023, 6, 1),
            end_date=datetime(2023, 6, 2),
        ),
        data=df,
        sources_used=["ndbc"],
    )


def _frame() -> pd.DataFrame:
    # One Hs value is missing; wind_speed has a single observation (std
    # undefined); Tp has no value at all (mean, min and max not evaluated).
    return pd.DataFrame(
        {
            "timestamp": [datetime(2023, 6, 1, h) for h in range(5)],
            "parameter": ["Hs", "Hs", "Hs", "wind_speed", "Tp"],
            "value": [1.0, np.nan, 2.0, 5.0, np.nan],
            "source": ["ndbc"] * 5,
            "unit": ["m", "m", "m", "m/s", "s"],
        }
    )


# ---------------------------------------------------------------------------
# statistics/reporting.py
# ---------------------------------------------------------------------------


def test_weather_windows_without_any_window_do_not_show_mean_zero_hours():
    report = _report()
    report.add_weather_windows(
        OperabilityResult(
            threshold=2.5,
            min_window_hours=12,
            operability_pct=40.0,
            mean_window_hours=0.0,
            total_windows=0,
        )
    )
    html = report._sections[0].html_content
    row = re.search(r"Mean window \(h\)</strong></td><td>([^<]*)<", html).group(1)
    assert row != "0.0"
    assert "not established" in row


def test_weather_windows_nan_operability_is_not_printed_nan():
    report = _report()
    report.add_weather_windows(
        OperabilityResult(
            threshold=2.5,
            min_window_hours=12,
            operability_pct=float("nan"),
            mean_window_hours=float("nan"),
            total_windows=3,
        )
    )
    html = report._sections[0].html_content
    assert not _NAN_TOKEN.search(html)
    assert "NOT_EVALUATED" in html


def test_eva_return_period_table_nan_is_not_printed_nan(monkeypatch):
    table = pd.DataFrame(
        {"return_period": [10.0, 100.0], "return_value": [5.0, np.nan]}
    )
    monkeypatch.setattr(
        reporting.ExtremeValueAnalysis,
        "return_period_table",
        lambda self, result: table,
    )
    monkeypatch.setattr(
        reporting.ExtremeValueAnalysis,
        "plot_return_period",
        lambda self, result: go.Figure(),
    )
    report = _report()
    report.add_eva(SimpleNamespace(method="POT", distribution="gpd", threshold=None))
    html = report._sections[0].html_content
    table_html = html.split("<h3>Return Period Curve</h3>")[0]
    assert not _NAN_TOKEN.search(table_html)
    assert "NOT_EVALUATED" in table_html


def test_joint_model_missing_conditional_parameters_are_not_blank():
    report = _report()
    report.add_joint(
        SimpleNamespace(
            n_samples=100,
            marginal_hs={"distribution": "weibull", "shape": 1.5},
            conditional_tp={"model": "lognormal"},
        )
    )
    html = report._sections[0].html_content
    for key in ("mu_tp", "variance_tp"):
        cell = re.search(rf"{key}</strong></td><td>([^<]*)<", html).group(1)
        assert cell.strip(), f"{key} rendered blank"
        assert cell == "NOT_EVALUATED"


# ---------------------------------------------------------------------------
# unified/dashboard.py
# ---------------------------------------------------------------------------


def test_dashboard_summary_table_shows_missing_values_and_no_nan():
    dash = MetoceanDashboard()
    stats = dash.build_summary_stats(_result(_frame()))
    hs = stats[stats["parameter"] == "Hs"].iloc[0]
    # The mean covers 2 of 3 rows; the table states the excluded row.
    assert int(hs["count"]) == 2
    assert int(hs["missing"]) == 1

    html = dash.build(_result(_frame()))
    stats_html = html.split("<h2>Summary Statistics</h2>")[1]
    assert not _NAN_TOKEN.search(stats_html)
    assert "NOT_EVALUATED" in stats_html


# ---------------------------------------------------------------------------
# cli.py unified
# ---------------------------------------------------------------------------


def test_cli_unified_summary_does_not_print_nan(monkeypatch):
    from worldenergydata.metocean import cli
    from worldenergydata.metocean.unified import unified_query

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def query(self, query):
            return MetoceanResult(query=query, data=_frame(), sources_used=["ndbc"])

    monkeypatch.setattr(unified_query, "UnifiedMetoceanClient", FakeClient)
    # Wide console so table cells are not wrapped across lines.
    monkeypatch.setattr(cli.console, "width", 200)
    runner = CliRunner()
    result = runner.invoke(
        cli.app,
        [
            "unified",
            "--lat",
            "28.5",
            "--lon",
            "-88.5",
            "--start",
            "2023-06-01",
            "--end",
            "2023-06-02",
        ],
        env={"COLUMNS": "200"},
    )
    assert result.exit_code == 0, result.output
    table = result.output.split("Summary Statistics")[1]
    assert not _NAN_TOKEN.search(table)
    # Hs: 2 values used, 1 missing; the table states it.
    assert "missing" in table
    assert "NOT_EVALUATED" in table


# ---------------------------------------------------------------------------
# exporters/csv_exporter.py export_summary
# ---------------------------------------------------------------------------


def test_csv_summary_field_without_values_is_not_blank_and_counts_are_stated(
    tmp_path,
):
    obs = [
        HarmonizedObservation(
            source=DataSource.NDBC,
            observation_time=datetime(2024, 6, 15, h),
            station_id="S1",
            wave_height_m=height,
        )
        for h, height in ((0, 2.0), (1, None), (2, float("nan")))
    ]
    out = tmp_path / "summary.csv"
    CSVExporter().export_summary(obs, out, group_by="day")
    with open(out, newline="", encoding="utf-8") as fh:
        row = next(csv.DictReader(fh))
    # Wave height: 1 of 3 observations carries a value.
    assert row["wave_height_m_mean"] == "2.0"
    assert row["wave_height_m_n"] == "1"
    # Wind speed: no observation carries a value.
    assert row["wind_speed_ms_mean"] == "NOT_EVALUATED"
    assert row["wind_speed_ms_n"] == "0"
    assert all(value != "" for value in row.values())
    assert not any(_NAN_TOKEN.fullmatch(value) for value in row.values())
