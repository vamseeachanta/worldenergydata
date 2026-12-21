"""PRO-123: shared report renderers show missing values as such."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from worldenergydata.reporting.export import export_report


@dataclass
class _Result:
    data: pd.DataFrame
    summary: dict = field(default_factory=dict)


def _result():
    return _Result(
        data=pd.DataFrame({"field": ["A", "B"], "npv_usd": [-5.0, np.nan]}),
        summary={"npv_usd": -5.0, "irr": float("nan"), "payback_years": None},
    )


def test_html_report_names_missing_values(tmp_path):
    """Main printed 'NaN' in the table and 'nan'/'None' in the summary."""
    manifest = export_report(_result(), formats=["pdf"], output_dir=str(tmp_path))
    html = (tmp_path / "_result.html").read_text(encoding="utf-8")
    assert manifest.formats_succeeded == ["html_report"]
    assert "NaN" not in html
    assert "<td>nan</td>" not in html
    assert "<td>None</td>" not in html
    assert html.count("not evaluated") == 3
    assert "-5.0" in html  # the sign is kept


def test_xlsx_summary_sheet_names_missing_values(tmp_path):
    """Main wrote empty summary cells for NaN and None."""
    manifest = export_report(_result(), formats=["xlsx"], output_dir=str(tmp_path))
    summary = pd.read_excel(
        manifest.files["xlsx"], sheet_name="summary", keep_default_na=False
    )
    values = dict(zip(summary["key"], summary["value"]))
    assert values["irr"] == "not evaluated"
    assert values["payback_years"] == "not evaluated"
    assert values["npv_usd"] == -5.0


def test_plotly_summary_stat_missing_value_is_named(tmp_path):
    """Main rendered a None statistic as 'None' and NaN as 'nan'."""
    from worldenergydata.reporting.templates.plotly_report_template import (
        PlotlyReportGenerator,
    )

    report = PlotlyReportGenerator("T", "m", "r")
    report.add_summary_stat("Missing", None, "%")
    report.add_summary_stat("NaN", float("nan"), "bbl")
    report.add_summary_stat("Blank", "")
    out = tmp_path / "r.html"
    report.generate_html(str(out))
    html = out.read_text(encoding="utf-8")
    assert ">None<" not in html and ">nan<" not in html
    assert html.count("not evaluated") == 3
