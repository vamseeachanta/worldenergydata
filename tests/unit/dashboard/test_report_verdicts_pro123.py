"""PRO-123: the Dash production and platform panels show missing data as such."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def _production():
    return pd.DataFrame(
        {
            "FIELD_NAME": ["F"] * 4,
            "PRODUCTION_DATE": ["2024-01-01", "2024-02-01", "2024-04-01", "bad"],
            "OIL_BBL": [100.0, np.nan, 80.0, 5.0],
            "GAS_MCF": [10.0, np.nan, 8.0, 1.0],
            "WATER_BBL": [1.0, np.nan, 1.0, 1.0],
        }
    )


def test_unreported_month_is_a_gap_not_zero(monkeypatch):
    """Main summed an all-NaN February to 0 bbl and skipped empty March."""
    from worldenergydata.dashboard import app

    monkeypatch.setattr(app, "_production_df", _production())
    oil_fig, _ = app.update_production_charts("ALL")
    trace = oil_fig.data[0]
    by_month = {pd.Timestamp(x).strftime("%Y-%m"): y for x, y in zip(trace.x, trace.y)}
    assert by_month["2024-01"] == 100.0
    assert by_month["2024-02"] is None or math.isnan(by_month["2024-02"])
    assert "2024-03" in by_month
    assert by_month["2024-03"] is None or math.isnan(by_month["2024-03"])


def test_production_title_says_rows_without_date(monkeypatch):
    """Main dropped the row with an unreadable date and said nothing."""
    from worldenergydata.dashboard import app

    monkeypatch.setattr(app, "_production_df", _production())
    oil_fig, gas_fig = app.update_production_charts("ALL")
    for fig in (oil_fig, gas_fig):
        assert "1 of 4 rows without a readable date" in fig.layout.title.text


def test_platform_map_title_says_wells_without_coordinates(monkeypatch):
    """Main left wells without coordinates off the map and said nothing."""
    from worldenergydata.dashboard import app

    frame = pd.DataFrame(
        {
            "LATITUDE": [27.0, np.nan, 28.0],
            "LONGITUDE": [-90.0, -91.0, -89.0],
            "WELL_STATUS": ["A", "B", "A"],
        }
    )
    monkeypatch.setattr(app, "_platform_df", frame)
    fig = app.update_platform_map("WELL_STATUS")
    assert "2 of 3 wells plotted; 1 without coordinates" in fig.layout.title.text
