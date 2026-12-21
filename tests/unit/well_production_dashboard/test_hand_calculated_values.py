"""Field totals and ratios of the dashboard against hand calculations.

Two synthetic wells, three months, volumes per month (not rates):

    month   A oil  B oil  field oil   A gas  B gas   A water  B water
    Jan       600    400       1000    1200    800       100      150
    Feb       540    360        900    1080    720       150      200
    Mar       486    324        810     972    648       200      200
    total    1626   1084       2710    3252   2168       450      550

Field oil falls by 100/1000 and 90/900, so the decline is 10 % a month.
"""

import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.field_aggregation import (
    FieldAggregationConfig,
    FieldAggregationDashboard,
)
from worldenergydata.well_production_dashboard.views_production import (
    ProductionChartBuilder,
)

MONTHS = pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"])


def well(oil, gas, water, status="active"):
    return {
        "status": status,
        "production_data": pd.DataFrame(
            {"date": MONTHS, "oil_bbls": oil, "gas_mcf": gas, "water_bbls": water}
        ),
    }


@pytest.fixture
def wells():
    return [
        well([600.0, 540.0, 486.0], [1200.0, 1080.0, 972.0], [100.0, 150.0, 200.0]),
        well(
            [400.0, 360.0, 324.0],
            [800.0, 720.0, 648.0],
            [150.0, 200.0, 200.0],
            status="shut-in",
        ),
    ]


@pytest.fixture
def dashboard():
    return FieldAggregationDashboard(
        FieldAggregationConfig(field_name="Synthetic", include_verification=False)
    )


def test_rollup_totals_equal_the_hand_sums(dashboard, wells):
    rollup = dashboard.create_field_rollup(wells)
    assert rollup["production_summary"] == {
        "total_oil_bbls": 2710.0,
        "total_gas_mcf": 5420.0,  # 3252 + 2168
        "total_water_bbls": 1000.0,  # 450 + 550
        "oil_per_well": 1355.0,  # 2710 / 2
        "gas_per_well": 2710.0,  # 5420 / 2
        "wells_with_data": 2,  # PRO-123: the totals state their coverage
        "coverage": "total over all 2 wells",
    }
    assert (rollup["well_count"], rollup["active_wells"]) == (2, 1)


def test_field_metrics_equal_the_hand_ratios(dashboard, wells):
    metrics = dashboard.calculate_field_metrics(wells)
    assert metrics["average_production_per_well"] == 1355.0
    assert metrics["gas_oil_ratio"] == 2.0  # 5420 mcf / 2710 bbl
    assert metrics["water_cut"] == pytest.approx(1000 / 3710)  # water / (oil + water)
    assert metrics["field_efficiency"] == 0.5  # one of two wells is active


def test_field_decline_uses_field_totals_not_well_after_well(dashboard, wells):
    """Reading well B after well A would count the step 486 -> 400 as decline."""
    metrics = dashboard.calculate_field_metrics(wells)
    assert metrics["field_decline_rate"] == pytest.approx(0.10)
    metrics = dashboard.calculate_field_metrics(wells[::-1])
    assert metrics["field_decline_rate"] == pytest.approx(0.10)


def test_field_decline_matches_months_by_date(dashboard, wells):
    """Well B starts in February: totals 600, 900, 810.

    Declines: (600 - 900) / 600 = -0.5 and (900 - 810) / 900 = 0.1; mean -0.2.
    """
    wells[1]["production_data"] = wells[1]["production_data"].iloc[1:]
    metrics = dashboard.calculate_field_metrics(wells)
    assert metrics["field_decline_rate"] == pytest.approx(-0.2)


def test_field_decline_without_dates_matches_rows_by_position(dashboard, wells):
    for item in wells:
        item["production_data"] = item["production_data"].drop(columns="date")
    metrics = dashboard.calculate_field_metrics(wells)
    assert metrics["field_decline_rate"] == pytest.approx(0.10)


@pytest.mark.parametrize("missing", [[0], [1], [2], [0, 1, 2]])
def test_missing_volume_leaves_the_field_decline_unknown(dashboard, wells, missing):
    """A missing month is not zero production, so it must not show as decline."""
    wells[1]["production_data"].loc[missing, "oil_bbls"] = None
    metrics = dashboard.calculate_field_metrics(wells)
    assert pd.isna(metrics["field_decline_rate"])


def test_rendered_chart_carries_the_monthly_volumes(wells):
    """The oil trace must plot 600, 540 and 486 bbl: 1626 bbl in total."""
    frame = wells[0]["production_data"].rename(
        columns={"oil_bbls": "oil", "gas_mcf": "gas", "water_bbls": "water"}
    )
    figure = ProductionChartBuilder().create_time_series_chart(frame, "A")["figure"]
    totals = {trace.name.split()[0]: sum(trace.y) for trace in figure.data}
    assert totals == {"Oil": 1626.0, "Gas": 3252.0, "Water": 450.0}
    assert list(figure.data[0].y) == [600.0, 540.0, 486.0]
