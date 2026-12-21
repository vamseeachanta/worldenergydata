"""Plotted monthly totals and incident counts against hand sums."""

import pandas as pd
import pytest


@pytest.fixture
def app(monkeypatch):
    """The dashboard module with its data replaced by a small known table."""
    from worldenergydata.dashboard import app as module

    production = pd.DataFrame(
        [
            # date, field, oil bbl, gas mcf, water bbl
            ("2024-02-01", "Alpha", 90.0, 45.0, 12.0),
            ("2024-01-01", "Alpha", 100.0, 50.0, 10.0),
            ("2024-01-01", "Alpha", 25.5, 4.5, 2.0),
            ("2024-01-01", "Beta", 200.0, 80.0, 30.0),
        ],
        columns=["PRODUCTION_DATE", "FIELD_NAME", "OIL_BBL", "GAS_MCF", "WATER_BBL"],
    )
    incidents = pd.DataFrame(
        [
            ("Dropped Object", 2022, "Area 1", "Operator X"),
            ("Dropped Object", 2022, "Area 1", "Operator Y"),
            ("Dropped Object", 2023, "Area 2", "Operator X"),
            ("Near Miss", 2023, "Area 1", "Operator X"),
        ],
        columns=["INCIDENT_TYPE", "INCIDENT_YEAR", "AREA_NAME", "OPERATOR"],
    )
    monkeypatch.setattr(module, "_production_df", production)
    monkeypatch.setattr(module, "_incident_df", incidents)
    return module


def series(figure):
    return {
        trace.name: dict(zip(pd.to_datetime(trace.x).strftime("%Y-%m"), trace.y))
        for trace in figure.data
    }


def test_all_fields_chart_shows_the_monthly_hand_sums(app):
    """January oil: 100 + 25.5 + 200 = 325.5 bbl; gas 134.5 mcf; water 42 bbl."""
    oil, gas_water = app.update_production_charts("ALL")
    assert list(series(oil).values()) == [{"2024-01": 325.5, "2024-02": 90.0}]
    assert series(gas_water) == {
        "GAS_MCF": {"2024-01": 134.5, "2024-02": 45.0},
        "WATER_BBL": {"2024-01": 42.0, "2024-02": 12.0},
    }


def test_field_filter_leaves_out_the_other_field(app):
    """Alpha only: 100 + 25.5 = 125.5 bbl in January."""
    oil, gas_water = app.update_production_charts("Alpha")
    assert list(series(oil).values()) == [{"2024-01": 125.5, "2024-02": 90.0}]
    assert series(gas_water)["GAS_MCF"] == {"2024-01": 54.5, "2024-02": 45.0}


@pytest.mark.parametrize(
    ("area", "operator", "years", "counts"),
    [
        (
            "ALL",
            "ALL",
            ["2022", "2023"],
            {"Dropped Object": [2, 1], "Near Miss": [0, 1]},
        ),
        (
            "Area 1",
            "ALL",
            ["2022", "2023"],
            {"Dropped Object": [2, 0], "Near Miss": [0, 1]},
        ),
        ("Area 1", "Operator Y", ["2022"], {"Dropped Object": [1]}),
    ],
)
def test_incident_heatmap_counts(app, area, operator, years, counts):
    (heatmap,) = app.update_incident_heatmap(area, operator).data
    assert list(heatmap.x) == years
    assert dict(zip(heatmap.y, [list(row) for row in heatmap.z])) == counts
