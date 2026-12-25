"""PRO-123: FieldEcon workbooks and outputs show missing and failed results as such.

Probe: a stream with no sign change (-100, -10, -10) at 10 % a year gives a
negative NPV, no IRR, an undefined MIRR and a payback that is never reached.
"""

from __future__ import annotations

import json
import math

import numpy as np
import openpyxl
import pandas as pd
import pytest

from worldenergydata.fieldecon.core.financial import calculate_all_metrics
from worldenergydata.fieldecon.reports.excel_generator import (
    ExcelReportGenerator,
    format_financial_summary,
)

LOSING = np.array([-100.0, -10.0, -10.0])


@pytest.fixture
def losing_metrics():
    return calculate_all_metrics(LOSING, 0.08, "annual")


def _summary_rows(path):
    ws = openpyxl.load_workbook(path)["Project Summary"]
    rows = {}
    for row in ws.iter_rows(values_only=True):
        if row and isinstance(row[0], str):
            rows[row[0]] = row[1:]
    return rows


def _row(rows, prefix):
    matches = [v for k, v in rows.items() if k.startswith(prefix)]
    assert len(matches) == 1, (prefix, list(rows))
    return matches[0]


def test_summary_sheet_states_undefined_metrics_not_blank(tmp_path, losing_metrics):
    """Main wrote blank cells for IRR, MIRR and the never-reached payback."""
    path = tmp_path / "s.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_project_summary_sheet("P", losing_metrics, {})
    gen.save()
    rows = _summary_rows(path)
    irr = _row(rows, "IRR")[0]
    mirr = _row(rows, "MIRR")[0]
    payback = _row(rows, "Payback")[0]
    assert isinstance(irr, str) and "does not exist" in irr
    assert isinstance(mirr, str) and "not defined" in mirr
    assert isinstance(payback, str) and "not reached" in payback
    npv = _row(rows, "NPV")[0]
    assert npv < 0  # the sign is kept


def test_summary_sheet_missing_key_is_not_zero(tmp_path):
    """Main wrote 0.0 for an absent IRR or payback key (IRR 0.00 %, payback 0)."""
    path = tmp_path / "s.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_project_summary_sheet("P", {"npv": 5.0}, {})
    gen.save()
    rows = _summary_rows(path)
    for label in ("IRR", "MIRR", "Payback"):
        value = _row(rows, label)[0]
        assert value != 0 and value is not None
        assert "not evaluated" in value


def test_summary_sheet_npv_label_uses_the_discount_rate(tmp_path, losing_metrics):
    """Main labelled every NPV '10% discount' although it was evaluated at 8 %."""
    path = tmp_path / "s.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_project_summary_sheet("P", losing_metrics, {})
    gen.save()
    labels = [k for k in _summary_rows(path) if k.startswith("NPV")]
    assert labels and "8" in labels[0] and "10%" not in labels[0]


def test_summary_sheet_payback_keeps_its_decimal(tmp_path):
    """Main used the format '#,##0', so a 2.5-year payback printed as 3."""
    path = tmp_path / "s.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_project_summary_sheet("P", {"payback_years": 2.5}, {})
    gen.save()
    ws = openpyxl.load_workbook(path)["Project Summary"]
    cell = next(
        r[1]
        for r in ws.iter_rows()
        if isinstance(r[0].value, str) and r[0].value.startswith("Payback")
    )
    assert cell.value == 2.5
    assert "0.0" in cell.number_format


def test_format_financial_summary_undefined_metrics(losing_metrics):
    """Main raised TypeError on the None IRR; NaN printed 'nan%', inf 'inf'."""
    table = format_financial_summary(losing_metrics)
    shown = dict(zip(table["Metric"], table["Formatted"]))
    irr = next(v for k, v in shown.items() if k.startswith("IRR"))
    mirr = next(v for k, v in shown.items() if k.startswith("MIRR"))
    payback = next(v for k, v in shown.items() if k.startswith("Payback"))
    npv = next(v for k, v in shown.items() if k.startswith("NPV"))
    assert "does not exist" in irr
    assert "nan" not in mirr.lower() and "not defined" in mirr
    assert payback.startswith("not reached")
    assert npv.startswith("-$")


def test_cashflow_sheet_missing_month_is_not_blank(tmp_path):
    """Main wrote NaN, which openpyxl stores as an empty cell."""
    path = tmp_path / "c.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_cashflow_detail_sheet(
        pd.DataFrame({"month": [1, 2], "net_cashflow_usd": [10.0, np.nan]})
    )
    gen.save()
    ws = openpyxl.load_workbook(path)["Monthly Cashflow"]
    assert ws.cell(row=5, column=2).value == "not evaluated"


def test_capex_total_says_how_many_categories_it_covers(tmp_path):
    """Main raised TypeError on a missing amount (None + float)."""
    path = tmp_path / "x.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_capex_summary_sheet({"Host": 450.0, "SURF": None, "Wells": 300.0})
    gen.save()
    ws = openpyxl.load_workbook(path)["CAPEX Summary"]
    values = [(r[0], r[1]) for r in ws.iter_rows(min_row=4, values_only=True)]
    assert ("SURF", "not evaluated") in values
    total_label, total = values[-1]
    assert total == 750.0
    assert "2 of 3" in total_label and "1 without data" in total_label


def test_zero_npv_is_printed_as_zero_not_a_dash():
    """The accounting format printed an exact zero as '-' (reads as missing)."""
    zero_section = ExcelReportGenerator.CURRENCY_FORMAT.split(";")[2]
    assert '"-"' not in zero_section


def _run_router(tmp_path, cashflows):
    from worldenergydata.fieldecon.fieldecon import FieldEcon

    (tmp_path / "in").mkdir()
    pd.DataFrame({"cashflow": cashflows}).to_csv(tmp_path / "in" / "cf.csv")
    cfg = {
        "Analysis": {
            "analysis_root_folder": str(tmp_path / "in"),
            "result_folder": str(tmp_path / "out"),
        },
        "analysis": {"type": "field_npv"},
        "cashflow": {"file": "cf.csv", "period": "annual", "discount_rate": 0.1},
        "meta": {"label": "t"},
        "field": {"name": "F"},
    }
    return FieldEcon().router(cfg)["fieldecon"]["outputs"]


def test_router_metrics_csv_states_metric_status(tmp_path):
    """Main wrote empty IRR and MIRR cells and 'inf' with no status column."""
    out = _run_router(tmp_path, LOSING)
    with open(out["metrics_csv"], encoding="utf-8") as handle:
        table = pd.read_csv(handle, keep_default_na=False)
    row = table.iloc[0]
    assert row["irr_status"].startswith("does not exist")
    assert row["mirr_status"].startswith("not defined")
    assert row["payback_status"] == "not reached"
    assert row["npv_status"] == "evaluated"


def test_router_summary_json_keeps_payback_not_reached(tmp_path):
    """Main turned the +inf payback into null with nothing saying 'not reached'."""
    out = _run_router(tmp_path, LOSING)
    with open(out["summary_json"], encoding="utf-8") as handle:
        summary = json.load(handle)
    assert summary["metrics"]["payback_years"] is None
    assert summary["metric_status"]["payback"] == "not reached"
    assert summary["metric_status"]["irr"].startswith("does not exist")
    assert not math.isnan(summary["metrics"]["npv"])


def test_router_sensitivity_matrix_states_status(tmp_path):
    """Main wrote an empty IRR and 'inf' payback for a losing case, no status."""
    from worldenergydata.fieldecon.fieldecon import FieldEcon

    cfg = {
        "Analysis": {
            "analysis_root_folder": str(tmp_path),
            "result_folder": str(tmp_path / "out"),
        },
        "analysis": {"type": "npv_sensitivity"},
        "cashflow": {"period": "annual", "discount_rate": 0.1},
        "sensitivity": {
            "base_capex": 100.0,
            "oil_price": 10.0,
            "production_bbl_per_period": 1.0,
            "opex_per_period": 20.0,
            "periods": 3,
            "price_multipliers": [1.0],
            "rate_multipliers": [1.0],
        },
        "meta": {"label": "s"},
    }
    out = FieldEcon().router(cfg)["fieldecon"]["outputs"]
    with open(out["matrix_csv"], encoding="utf-8") as handle:
        row = pd.read_csv(handle, keep_default_na=False).iloc[0]
    assert row["irr_status"].startswith("does not exist")
    assert row["payback_status"] == "not reached"


def test_production_sheet_missing_month_is_not_blank(tmp_path):
    """Main wrote NaN, which openpyxl stores as an empty cell."""
    path = tmp_path / "p.xlsx"
    gen = ExcelReportGenerator(str(path))
    gen.create_production_summary_sheet(
        pd.DataFrame({"month": [1, 2], "oil_bbl": [np.nan, 5.0]})
    )
    gen.save()
    ws = openpyxl.load_workbook(path)["Production Summary"]
    assert ws.cell(row=4, column=2).value == "not evaluated"
    assert ws.cell(row=5, column=2).value == 5.0
