"""Monthly cash-flow export (issue #46). Synthetic assumed inputs only."""

import csv
from copy import deepcopy

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.npv_cashflow_export import (
    FIELDS,
    build_monthly_cashflow,
    export_monthly_cashflow,
)
from worldenergydata.bsee.analysis.production_api12 import ProductionAPI12Analysis


@pytest.fixture
def inputs():
    cfg = {
        "economics": {
            "cost": {"CAPEX": 1000.0, "OPEX": 2.0, "discount_rate_annual": 0.12}
        },
    }
    table = pd.DataFrame(
        {
            "Month": [202401, 202402, ""],
            "Monthly Oil Production": [100.0, 200.0, ""],
            "Revenue (USD)": ["$1,000.00", "$3,000.00", "$4,000.00"],
        }
    )
    return cfg, table


def _build(inputs):
    return build_monthly_cashflow(*inputs, field_id="synthetic", api12="000000000001")


def test_rows_match_hand_reference_and_reconcile_to_npv(inputs):
    cfg, table = inputs
    original_cfg, original_table = deepcopy(cfg), table.copy(deep=True)
    rows, summary = _build(inputs)

    monthly = 1.12 ** (1 / 12) - 1
    assert [row["period"] for row in rows] == [0, 1, 2]
    assert [row["month"] for row in rows] == ["", "202401", "202402"]
    assert rows[0]["net_cashflow_usd"] == -1000.0
    assert rows[1]["opex_usd"] == 200.0
    assert rows[1]["net_cashflow_usd"] == 800.0
    assert rows[2]["net_cashflow_usd"] == 2600.0
    assert rows[2]["discount_factor"] == pytest.approx(1 / (1 + monthly) ** 2)
    expected = -1000 + 800 / (1 + monthly) + 2600 / (1 + monthly) ** 2
    assert rows[-1]["cumulative_present_value_usd"] == pytest.approx(expected)
    scalar = ProductionAPI12Analysis().calculate_npv(cfg, table)
    assert summary["npv"] == pytest.approx(scalar, rel=1e-12)
    assert summary["operating_months"] == 2
    assert summary["royalty_status"] == "NOT_EVALUATED"
    assert sum(row["present_value_usd"] for row in rows) == pytest.approx(expected)
    assert cfg == original_cfg
    pd.testing.assert_frame_equal(table, original_table)


def test_csv_is_written_once_and_deterministic(inputs, tmp_path):
    first, _ = export_monthly_cashflow(
        *inputs, tmp_path / "a.csv", field_id="synthetic", api12="000000000001"
    )
    second, _ = export_monthly_cashflow(
        *inputs, tmp_path / "b.csv", field_id="synthetic", api12="000000000001"
    )
    assert first.read_bytes() == second.read_bytes()
    with first.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames) == FIELDS
        assert len(list(reader)) == 3
    with pytest.raises(FileExistsError):
        export_monthly_cashflow(
            *inputs, first, field_id="synthetic", api12="000000000001"
        )


@pytest.mark.parametrize("key", ["CAPEX", "OPEX", "discount_rate_annual"])
def test_economic_inputs_are_explicit(inputs, tmp_path, key):
    del inputs[0]["economics"]["cost"][key]
    destination = tmp_path / "missing.csv"
    with pytest.raises(ValueError):
        export_monthly_cashflow(
            *inputs, destination, field_id="synthetic", api12="000000000001"
        )
    assert not destination.exists()


@pytest.mark.parametrize("rate", [-1.0, -2.0, float("nan"), float("inf")])
def test_invalid_rate_is_rejected(inputs, rate):
    inputs[0]["economics"]["cost"]["discount_rate_annual"] = rate
    with pytest.raises(ValueError):
        _build(inputs)


def test_missing_revenue_is_not_zeroed(inputs, tmp_path):
    inputs[1]["Revenue (USD)"] = inputs[1]["Revenue (USD)"].astype(object)
    inputs[1].loc[0, "Revenue (USD)"] = ""
    destination = tmp_path / "bad.csv"
    with pytest.raises(ValueError):
        export_monthly_cashflow(
            *inputs, destination, field_id="synthetic", api12="000000000001"
        )
    assert not destination.exists()


def test_identifiers_are_required(inputs):
    with pytest.raises(ValueError):
        build_monthly_cashflow(*inputs, field_id="", api12="000000000001")


@pytest.mark.parametrize(
    "second",
    [202501, 202401, 202312, 202413, 202402.5, "12:00", "", None, float("nan")],
)
def test_invalid_operating_month_prevents_export(inputs, tmp_path, second):
    inputs[1].loc[1, "Month"] = second
    destination = tmp_path / "invalid.csv"
    with pytest.raises(ValueError, match="month"):
        export_monthly_cashflow(
            *inputs, destination, field_id="synthetic", api12="000000000001"
        )
    assert not destination.exists()


def test_final_operating_row_with_blank_month_is_not_a_subtotal(inputs):
    cfg, table = inputs
    table.loc[1, "Month"] = ""
    with pytest.raises(ValueError, match="month"):
        _build((cfg, table.iloc[:2]))


def test_consecutive_dates_across_year_end(inputs):
    inputs[1]["Month"] = ["2023-12-31", "2024-01-31", ""]
    _, summary = _build(inputs)
    assert summary["npv"] == pytest.approx(2343.832104)
