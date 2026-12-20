"""PRO-123: BSEE economics writers show missing and failed results as such.

Each test probes a writer with a missing value, an undefined IRR, a payback
that is never reached or a negative NPV, and checks that the output does not
read as zero, blank, ``nan`` or a good result.
"""

from __future__ import annotations

import math
import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.reports._verdicts import (
    coverage,
    fmt_irr_percent,
    fmt_money,
    fmt_payback_years,
)

NAN = float("nan")


# ---------------------------------------------------------------------------
# Shared wording
# ---------------------------------------------------------------------------


def test_verdict_wording_for_undefined_results():
    assert fmt_money(-1234.4) == "-$1,234"
    assert fmt_money(None) == "not evaluated"
    assert fmt_irr_percent(NAN) == "IRR not established"
    assert fmt_payback_years(math.inf) == "not reached"
    assert fmt_payback_years(None) == "not established"
    assert coverage(41, 43, "wells") == "41 of 43 wells; 2 without data"


# ---------------------------------------------------------------------------
# all_fields_report.AllFieldsReport.generate_markdown
# ---------------------------------------------------------------------------


def _fields_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "FIELD_CODE": ["A1", "B2", "C3"],
            "FIELD_NAME": ["Alpha", "Bravo", "Charlie"],
            "GEOLOGICAL_ERA": ["Miocene", "Lower Tertiary", "Lower Tertiary"],
            "CUM_OIL_MMBBL": [100.0, 50.0, NAN],
            "CUM_GAS_BCF": [10.0, 5.0, NAN],
            "WELL_COUNT": [10, 5, 2],
            "WATER_DEPTH_AVG": [1000.0, 7000.0, 8000.0],
            "GROSS_OIL_REVENUE_MM_USD": [500.0, NAN, NAN],
            "NPV10_MM_USD": [NAN, -250.0, NAN],
            "IRR_PCT": [NAN, NAN, NAN],
            "PAYBACK_YRS": [None, math.inf, None],
        }
    )


@pytest.fixture
def all_fields_markdown(tmp_path):
    from worldenergydata.bsee.reports.all_fields_report import AllFieldsReport

    out = tmp_path / "report.md"
    AllFieldsReport(_fields_frame()).generate_markdown(out)
    return out.read_text()


def _financial_rows(text: str) -> list[str]:
    section = text.split("## Lower Tertiary Financial Summary", 1)[1]
    return [line for line in section.splitlines() if line.startswith("| Bravo")]


def test_all_fields_financial_irr_not_printed_as_nan(all_fields_markdown):
    # main: "| Bravo | -250 | nan | inf |"
    (row,) = _financial_rows(all_fields_markdown)
    assert "nan" not in row.lower()
    assert "IRR not established" in row


def test_all_fields_financial_payback_never_reached(all_fields_markdown):
    (row,) = _financial_rows(all_fields_markdown)
    assert "inf" not in row.split("|")[4]
    assert "not reached" in row


def test_all_fields_financial_negative_npv_keeps_sign(all_fields_markdown):
    (row,) = _financial_rows(all_fields_markdown)
    assert row.split("|")[2].strip() == "-250"


def test_all_fields_financial_states_fields_left_out(all_fields_markdown):
    # main: the two fields without an NPV10 were dropped without a count.
    section = all_fields_markdown.split("## Lower Tertiary Financial Summary", 1)[1]
    assert "1 of 3 fields; 2 without an NPV10" in section


def test_all_fields_top_table_missing_oil_not_nan(all_fields_markdown):
    # main: "| Charlie | Lower Tertiary | nan | nan | 2 | ..."
    section = all_fields_markdown.split("## Top Fields by Production", 1)[1]
    row = next(line for line in section.splitlines() if line.startswith("| Charlie"))
    assert "nan" not in row.lower()
    assert "| no data |" in row


def test_all_fields_top_table_missing_revenue_not_blank(all_fields_markdown):
    # main: missing revenue / depth cells were written as "|  |".
    section = all_fields_markdown.split("## Top Fields by Production", 1)[1]
    row = next(line for line in section.splitlines() if line.startswith("| Bravo"))
    assert "|  |" not in row


def test_all_fields_headline_total_says_rows_left_out(all_fields_markdown):
    # main: "... $500 MM across 1 fields" with no count of fields left out.
    assert "across 1 of 3 fields; 2 without priced oil" in all_fields_markdown
    # Oil total leaves Charlie out (NaN) and must say so.
    line = next(
        x for x in all_fields_markdown.splitlines() if "Cumulative oil production" in x
    )
    assert "2 of 3 fields; 1 without data" in line


# ---------------------------------------------------------------------------
# bsee/analysis/lower_tertiary report_part2 / report_executive
# ---------------------------------------------------------------------------


def _lt_analyzer(npv_billion):
    return SimpleNamespace(
        economics={"mean_subsea_npv_billion": npv_billion, "discount_rate": 0.10},
        aggregate_metrics={
            "intervention_cost_per_well_million": 50,
            "total_investment_billion": 10.0,
            "total_dc_cost_billion": 4.0,
            "total_modu_days": 1000,
        },
        recovery_factors={
            "subsea": {"range_pct": [10, 15]},
            "dry_tree": {"range_pct": [20, 30]},
        },
        architecture_data={"systems": [1, 2], "criteria": [1]},
    )


def _capture_figs(monkeypatch, module):
    figs = []
    monkeypatch.setattr(module, "_fhtml", lambda fig, idx: figs.append(fig) or "")
    return figs


def test_part2_negative_npv_bar_not_drawn_positive(monkeypatch):
    from worldenergydata.bsee.analysis.lower_tertiary import report_part2

    figs = _capture_figs(monkeypatch, report_part2)
    report_part2.Part2Report(_lt_analyzer(-1.2))._intervention_cost()
    bar = figs[0].data[0]
    # main: abs() drew the -1.2 B NPV as a +1,200 M bar.
    assert bar.y[1] == pytest.approx(-1200.0)
    assert bar.text[1] == "-$1.2B"


def test_part2_positive_npv_not_labelled_negative(monkeypatch):
    from worldenergydata.bsee.analysis.lower_tertiary import report_part2

    figs = _capture_figs(monkeypatch, report_part2)
    report_part2.Part2Report(_lt_analyzer(0.8))._intervention_cost()
    # main: hard-coded "-$0.8B" for a positive NPV.
    assert figs[0].data[0].text[1] == "$0.8B"


def test_part2_card_missing_npv_not_printed_none():
    from worldenergydata.bsee.analysis.lower_tertiary import report_part2

    html = report_part2.Part2Report(_lt_analyzer(None))._executive_summary()["content"]
    # main: "$NoneB"
    assert "None" not in html
    assert "not evaluated" in html


def test_executive_card_negative_npv_sign_before_currency():
    from worldenergydata.bsee.analysis.lower_tertiary import report_executive

    html = report_executive.ExecutiveReport(_lt_analyzer(-1.2))._scorecard()["content"]
    # main: "$-1.2B"
    assert "-$1.2B" in html


def test_executive_annotation_follows_npv_sign(monkeypatch):
    from worldenergydata.bsee.analysis.lower_tertiary import report_executive

    figs = _capture_figs(monkeypatch, report_executive)
    report_executive.ExecutiveReport(_lt_analyzer(0.8))._investment_implications()
    notes = " ".join(a.text for a in figs[0].layout.annotations)
    # main: "Negative NPV indicates value destruction" for a positive NPV.
    assert "Negative NPV" not in notes


# ---------------------------------------------------------------------------
# comprehensive/templates/economic_tables.generate_sensitivity_analysis_tables
# ---------------------------------------------------------------------------


def _sens_context(**overrides):
    ctx = {
        "annual_oil_bbl": 100_000,
        "annual_gas_mcf": 500_000,
        "operating_costs": 2_500_000,
        "initial_capex": 10_000_000,
        "decline_rate": 0.08,
        "gas_price": 3.5,
        "oil_price": 75.0,
    }
    ctx.update(overrides)
    return ctx


def test_sensitivity_table_missing_input_not_nan():
    from worldenergydata.bsee.reports.comprehensive.templates.economic_tables import (
        generate_sensitivity_analysis_tables,
    )

    tables = generate_sensitivity_analysis_tables(_sens_context(annual_oil_bbl=NAN))
    # main: "$nan" cells coloured red.
    for html in tables.values():
        assert not re.search(r"\bnan\b", html, re.I)
    assert "not evaluated" in tables["oil_price_sensitivity"]


def test_sensitivity_table_no_irr_and_negative_npv():
    from worldenergydata.bsee.reports.comprehensive.templates.economic_tables import (
        generate_sensitivity_analysis_tables,
    )

    # Net cash flow negative every year: no sign change, so no IRR.
    tables = generate_sensitivity_analysis_tables(
        _sens_context(annual_oil_bbl=1, annual_gas_mcf=1)
    )
    html = tables["oil_price_sensitivity"]
    # main: "N/A" for the IRR and "$-25,000,000" for the NPV.
    assert "IRR not established" in html
    assert "-$" in html and "$-" not in html


# ---------------------------------------------------------------------------
# comprehensive/templates/economic_calculations.get_economic_kpis
# ---------------------------------------------------------------------------


def test_economic_kpis_absent_payback_irr_npv_not_zero():
    from worldenergydata.bsee.reports.comprehensive.templates.economic_calculations import (
        get_economic_kpis,
    )

    netback = {
        "netback_calculation": {},
        "revenue_per_boe_breakdown": {},
        "cost_per_boe_breakdown": {},
        "netback_percentages": {},
    }
    kpis = get_economic_kpis({}, netback)
    # main: 0 for each, i.e. "0 years" payback, IRR 0 and NPV 0.
    assert kpis["financial_ratios"]["payback_period"] is None
    assert kpis["secondary_kpis"]["irr"] is None
    assert kpis["primary_kpis"]["npv"] is None


# ---------------------------------------------------------------------------
# comprehensive/templates/economic_well_analysis
# ---------------------------------------------------------------------------


def _well_context(net_income):
    return {
        "goby_economic_summary": {"net_income": net_income, "netback_per_boe": 1.0},
        "production_metrics": {"oil_bbls": 1000.0, "gas_mcf": 0.0},
    }


def test_well_payback_never_reached_is_not_well_life():
    from worldenergydata.bsee.reports.comprehensive.templates.economic_well_analysis import (
        analyze_individual_well_economics,
    )

    result = analyze_individual_well_economics(
        "W1", _well_context(10_000.0), initial_well_cost=8_000_000.0
    )
    # main: 20 (the well life), which reads as payback in year 20.
    assert result["roi_metrics"]["payback_period_years"] == math.inf


def test_well_portfolio_stats_without_irr_or_payback_not_zero():
    from worldenergydata.bsee.reports.comprehensive.templates.economic_well_analysis import (
        analyze_individual_well_economics,
        compare_wells_economic_performance,
    )

    wells = {
        w: analyze_individual_well_economics(w, _well_context(-1.0)) for w in ("A", "B")
    }
    stats = compare_wells_economic_performance(wells)["portfolio_statistics"]
    # main: average_irr 0 and median_payback 0 ("0.0 years") with no well counted.
    assert stats["average_irr"] is None
    assert stats["median_payback"] is None
    assert stats["wells_with_irr"] == 0
    assert stats["wells_with_payback"] == 0


# ---------------------------------------------------------------------------
# comprehensive/exporters: pdf financial section, excel financial sheet
# ---------------------------------------------------------------------------


def _financial_data():
    return {"npv": -1234.0, "irr": NAN, "payback_period_years": math.inf, "capex": None}


def test_pdf_financial_section_undefined_results():
    from worldenergydata.bsee.reports.comprehensive.exporters.pdf_exporter import (
        PDFExporter,
    )

    html = PDFExporter.__new__(PDFExporter)._generate_financial_section(
        _financial_data()
    )
    # main: "$-1,234.00", "$nan", "$inf", "None".
    assert not re.search(r"\bnan\b", html, re.I)
    assert "$inf" not in html and "None" not in html
    assert "-$1,234.00" in html
    assert "IRR not established" in html
    assert "not reached" in html


def test_excel_financial_sheet_undefined_results():
    openpyxl = pytest.importorskip("openpyxl")
    from worldenergydata.bsee.reports.comprehensive.exporters.excel_exporter import (
        ExcelExporter,
    )

    exporter = ExcelExporter.__new__(ExcelExporter)
    exporter.workbook = openpyxl.Workbook()
    for name in ("title", "currency"):
        style = openpyxl.styles.NamedStyle(name=name)
        exporter.workbook.add_named_style(style)
    exporter._create_financial_sheet(_financial_data())
    ws = exporter.workbook["Financial Data"]
    values = {
        ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value
        for r in range(3, 7)
    }
    # main: NaN and inf written as numbers, None as a blank cell.
    assert values["Irr"] == "IRR not established"
    assert values["Payback Period Years"] == "not reached"
    assert values["Capex"] == "not evaluated"
    assert values["Npv"] == -1234.0


# ---------------------------------------------------------------------------
# comprehensive/visualizations/economic_charts.create_roi_analysis
# ---------------------------------------------------------------------------


def test_roi_gauges_undefined_irr_and_payback():
    from worldenergydata.bsee.reports.comprehensive.visualizations.economic_charts import (
        EconomicChart,
        EconomicMetrics,
    )

    metrics = EconomicMetrics(
        revenue=1.0,
        operating_costs=2.0,
        capital_costs=1.0,
        net_income=-1.0,
        roi=-5.0,
        payback_period=math.inf,
        npv=-1_000_000.0,
        irr=NAN,
    )
    fig = EconomicChart().create_roi_analysis(metrics)
    values = [t.value for t in fig.data]
    # main: indicator values NaN and inf (plotly shows blank / "∞").
    assert all(v is None or math.isfinite(v) for v in values)
    titles = " ".join(t.title.text for t in fig.data)
    assert "IRR not established" in titles
    assert "not reached" in titles


# ---------------------------------------------------------------------------
# analysis/financial report_generator and cli_interface
# ---------------------------------------------------------------------------


def _dev_data(mirr=NAN, npv=None, wti=None):
    metrics = {"total_oil_bbls": 1.0, "mirr_annual": mirr}
    if npv is not None:
        metrics["npv"] = npv
    data = {"metrics": metrics}
    if wti is not None:
        data["cash_flow"] = pd.DataFrame({"WTI_Price": wti})
    return {"Dev": data}


def _generator():
    from worldenergydata.bsee.analysis.financial.report_generator import (
        ReportGenerator,
    )

    return ReportGenerator.__new__(ReportGenerator)


def test_v20_exec_summary_mirr_undefined_not_blank():
    row = _generator()._format_executive_summary_data(_dev_data(npv=-5.0))[0]
    # main: NaN, written to the sheet as a blank cell.
    assert isinstance(row["MIRR afterTax"], str)
    assert "not established" in row["MIRR afterTax"]
    assert row["NPV10 afterTax"] == -5.0


def test_v20_exec_summary_missing_npv_not_zero():
    row = _generator()._format_executive_summary_data(_dev_data())[0]
    # main: 0
    assert row["NPV10 afterTax"] == "not evaluated"


def test_v20_exec_summary_price_model_matches_cash_flow():
    rows = _generator()._format_executive_summary_data(
        _dev_data(mirr=0.1, npv=1.0, wti=np.array([60.0, 60.0]))
    )
    # main: "Flat WTI $75/bbl" whatever price the cash flow used.
    assert rows[0]["Price Model Used"] == "Flat WTI $60.00/bbl"
    rows = _generator()._format_executive_summary_data(_dev_data(mirr=0.1, npv=1.0))
    assert "75" not in rows[0]["Price Model Used"]


def test_cli_summary_missing_and_negative_npv(caplog):
    from worldenergydata.bsee.analysis.financial import cli_interface

    caplog.set_level("INFO")
    result = SimpleNamespace(
        success=True,
        output_file="x.xlsx",
        metrics_summary={"development_count": 1},
        execution_time=0.1,
    )
    cli_interface.print_results_summary(result)
    # main: "Total NPV: $0"
    assert "Total NPV: not evaluated" in caplog.text
    caplog.clear()
    result.metrics_summary = {"total_npv": -5000.0, "development_count": 1}
    cli_interface.print_results_summary(result)
    # main: "Total NPV: $-5,000"
    assert "Total NPV: -$5,000" in caplog.text


def test_pandas_na_reads_as_missing_not_an_error():
    """Review note on #2518: pd.NA from a nullable column must read as missing."""
    import pandas as pd

    from worldenergydata.bsee.reports import _verdicts as v

    assert v.is_missing(pd.NA)
    assert v.fmt_money(pd.NA) == v.NOT_EVALUATED
    assert v.fmt_number(pd.NA) == v.NOT_EVALUATED
    cell = pd.array([None], dtype="Float64")[0]
    assert v.fmt_money(cell) == v.NOT_EVALUATED
