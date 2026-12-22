"""Monthly cash-flow export (#46): synthetic assumed inputs only."""

import csv
from copy import deepcopy

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.npv_sensitivity_export import (
    export_monthly_cashflow,
    export_npv_sensitivity,
)


@pytest.fixture
def inputs():
    cfg = {"economics": {"cost": {"CAPEX": 1000.0, "OPEX": 2.0}}}
    table = pd.DataFrame(
        {
            "Month": [202401, 202402, ""],
            "Monthly Oil Production": [100.0, 200.0, ""],
            "Revenue (USD)": ["$1,000.00", "$3,000.00", "$4,000.00"],
        }
    )
    return cfg, table


def _read(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_rows_match_hand_calculation(inputs, tmp_path):
    cfg, table = inputs
    before_cfg, before_table = deepcopy(cfg), table.copy(deep=True)
    path = export_monthly_cashflow(
        cfg, table, tmp_path / "cf.csv", field_id="f", api12="000000000001", rate=0.12
    )
    rows = _read(path)

    assert [r["period"] for r in rows] == ["0", "1", "2"]
    assert [r["month"] for r in rows] == ["", "202401", "202402"]
    assert float(rows[0]["net_cashflow_usd"]) == -1000.0
    # 1,000 - 100 bbl x 2 USD = 800; 3,000 - 200 x 2 = 2,600.
    assert [float(r["net_cashflow_usd"]) for r in rows[1:]] == [800.0, 2600.0]
    monthly = 1.12 ** (1 / 12) - 1
    expected = -1000.0 + 800.0 / (1 + monthly) + 2600.0 / (1 + monthly) ** 2
    assert float(rows[-1]["cumulative_discounted_usd"]) == pytest.approx(expected)
    assert cfg == before_cfg
    pd.testing.assert_frame_equal(table, before_table)


@pytest.mark.parametrize("rate", [0.0, 0.05, 0.10, 1.0])
def test_last_cumulative_equals_sensitivity_npv(inputs, tmp_path, rate):
    cfg, table = inputs
    cf = export_monthly_cashflow(
        cfg, table, tmp_path / "cf.csv", field_id="f", api12="a", rate=rate
    )
    npv = export_npv_sensitivity(
        cfg, table, tmp_path / "npv.csv", field_id="f", api12="a", rates=[rate]
    )
    assert float(_read(cf)[-1]["cumulative_discounted_usd"]) == pytest.approx(
        float(_read(npv)[0]["npv"])
    )


@pytest.mark.parametrize("rate", [-1.0, 1.5, float("nan"), "x"])
def test_bad_rate_writes_nothing(inputs, tmp_path, rate):
    cfg, table = inputs
    with pytest.raises(ValueError):
        export_monthly_cashflow(
            cfg, table, tmp_path / "cf.csv", field_id="f", api12="a", rate=rate
        )
    assert not (tmp_path / "cf.csv").exists()


def test_missing_opex_and_existing_destination_are_rejected(inputs, tmp_path):
    cfg, table = inputs
    with pytest.raises(ValueError, match="CAPEX and OPEX"):
        export_monthly_cashflow(
            {"economics": {"cost": {"CAPEX": 1.0}}},
            table,
            tmp_path / "cf.csv",
            field_id="f",
            api12="a",
            rate=0.1,
        )
    existing = tmp_path / "exists.csv"
    existing.write_text("keep")
    with pytest.raises(FileExistsError):
        export_monthly_cashflow(cfg, table, existing, field_id="f", api12="a", rate=0.1)
    assert existing.read_text() == "keep"
