"""PRO-123: BSEE production/well/drilling writers show missing results as missing.

Each test probes one writer with a missing value (None), a value that is not
evaluated (NaN or absent column), or an empty production month/year, and
asserts the rendered output does not read as zero, blank, 'nan' or 'None'.
Synthetic frames only; no BSEE binary data and no network.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import pandas as pd
import pytest

NAN = float("nan")


def _no_nan_text(text: str) -> None:
    assert not re.search(r"\bnan\b", text, re.IGNORECASE), text
    assert "None" not in text, text


# ---------------------------------------------------------------------------
# production_api12: WTI revenue table
# ---------------------------------------------------------------------------


@pytest.fixture
def api12_analysis(monkeypatch):
    from worldenergydata.bsee.analysis import production_api12 as mod

    prices = pd.DataFrame(
        {
            "Month": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"]),
            "WTI_USD": [70.0, 71.0, 72.0],
        }
    )
    monkeypatch.setattr(mod, "load_extended_wti_prices", lambda through_date: prices)
    return mod.ProductionAPI12Analysis.__new__(mod.ProductionAPI12Analysis)


def test_revenue_table_marks_unreported_month_and_counts_total(api12_analysis):
    df = pd.DataFrame(
        {
            "PRODUCTION_DATE": [202401, 202402, 202403],
            "MON_O_PROD_VOL": [1000.0, None, 0.0],
        }
    )
    out = api12_analysis._generate_revenue_table_from_wti({}, df)
    missing = out.iloc[1]
    assert missing["Monthly Oil Production"] == "not reported"
    assert missing["Revenue (USD)"] == "not reported"
    # A reported zero month stays a reported zero.
    assert out.iloc[2]["Revenue (USD)"] == "$0.00"
    total = out.iloc[-1]
    assert total["Revenue (USD)"] == "$70,000.00"
    assert "2 of 3 months" in total["Avg Price (USD/bbl)"]
    assert "1 without reported volume" in total["Avg Price (USD/bbl)"]


def test_revenue_table_npv_requires_reported_months(api12_analysis):
    """The display label must survive the calculation boundary."""
    missing = pd.DataFrame(
        {"PRODUCTION_DATE": [202401, 202402], "MON_O_PROD_VOL": [1000.0, None]}
    )
    zero = pd.DataFrame(
        {"PRODUCTION_DATE": [202401, 202402], "MON_O_PROD_VOL": [1000.0, 0.0]}
    )
    cfg = {
        "economics": {"cost": {"CAPEX": 1.0, "OPEX": 1.0, "discount_rate_annual": 0.1}}
    }
    with pytest.raises(ValueError, match="202402"):
        api12_analysis.calculate_npv(
            cfg, api12_analysis._generate_revenue_table_from_wti(cfg, missing)
        )
    # First operating month is one month after the initial outlay.
    result = api12_analysis.calculate_npv(
        cfg, api12_analysis._generate_revenue_table_from_wti(cfg, zero)
    )
    assert result == pytest.approx(-1 + 69_000 / 1.1 ** (1 / 12))


# ---------------------------------------------------------------------------
# intervention brief generator: shared number formatters and planned total
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["_fmt_share", "_fmt_int", "_fmt_num", "_fmt_ratio", "_fmt_usd_m"]
)
def test_brief_formatters_render_nan_as_na(name):
    from worldenergydata.bsee.analysis.intervention import brief_generator as bg

    assert getattr(bg, name)(NAN) == "n/a"


def test_brief_planned_total_states_projects_without_well_count():
    from worldenergydata.bsee.analysis.intervention.brief_generator import (
        _section_planned,
    )

    text = _section_planned(
        {
            "on_record_projects": [
                {"name": "A", "wells": 4, "first_oil_year": 2026},
                {"name": "B", "first_oil_year": 2026},
                {"name": "C", "wells": None, "first_oil_year": 2027},
            ]
        }
    )
    assert "totalling **4 new subsea wells [on record]** over 1 of 3" in text
    assert "2 without a well count" in text
    # A year whose only project has no well count is not shown as 0 wells.
    assert "| 2027 | 0 |" not in text
    assert "| 2027 | not reported |" in text
    assert "| 2026 | 4 (1 project without a well count) |" in text


# ---------------------------------------------------------------------------
# drilling analysis report (enhanced sections)
# ---------------------------------------------------------------------------


def _drilling_report(analysis):
    from worldenergydata.bsee.analysis.intervention.drilling_report import (
        DrillingAnalysisReport,
    )

    df = pd.DataFrame(
        {
            "RIG_NAME": ["R1"],
            "YEAR": [2020],
            "RIG_TYPE": ["drillship"],
            "API_WELL_NUMBER": ["1"],
        }
    )
    return DrillingAnalysisReport.from_enriched(df, analysis, {})


def test_drilling_duration_not_computed_is_not_zero_days():
    content = _drilling_report({})._se_duration()["content"]
    assert "0.0</strong> days" not in content
    assert "not established" in content


def test_drilling_duration_nan_is_not_printed():
    analysis = {
        "drilling_efficiency": {
            "mean_drilling_days": NAN,
            "median_drilling_days": NAN,
            "total_wells_with_duration": 3,
            "by_rig_type": pd.DataFrame(
                {
                    "RIG_TYPE": ["drillship"],
                    "mean_days": [NAN],
                    "median_days": [NAN],
                    "count": [0],
                }
            ),
        }
    }
    content = _drilling_report(analysis)._se_duration()["content"]
    _no_nan_text(content)


def test_drilling_depth_not_computed_is_not_zero_feet():
    content = _drilling_report({})._se_depth()["content"]
    assert "<strong>0</strong> ft" not in content
    assert "not established" in content


def test_drilling_depth_without_area_column_still_reports_depths():
    """Review note on #2518: depths without AREA_CODE give an empty area table only."""
    from worldenergydata.bsee.analysis.intervention.comprehensive_analyzer import (
        ComprehensiveActivityAnalyzer as ComprehensiveAnalyzer,
    )

    df = pd.DataFrame({"BH_TOTAL_MD": [12000.0, 18000.0], "YEAR": [2020, 2021]})
    depth = ComprehensiveAnalyzer(df)._analyze_well_depth()
    assert depth["by_area"].empty
    content = _drilling_report({"well_depth": depth})._se_depth()["content"]
    assert "not established" not in content
    assert "<strong>15,000</strong> ft" in content
    assert "<strong>18,000</strong> ft" in content


def test_drilling_yoy_not_computed_across_an_empty_year():
    from worldenergydata.bsee.analysis.intervention.drilling_report import (
        DrillingAnalysisReport,
    )

    df = pd.DataFrame(
        {
            "RIG_NAME": ["R1", "R1", "R1"],
            "YEAR": [2018, 2020, 2020],
            "RIG_TYPE": ["drillship"] * 3,
            "API_WELL_NUMBER": ["1", "2", "3"],
        }
    )
    rep = DrillingAnalysisReport.from_enriched(df, {}, {})
    content = rep._s4()["content"]
    assert "+100.0%" not in content
    assert "no records in 2019" in content


# ---------------------------------------------------------------------------
# intervention dashboard
# ---------------------------------------------------------------------------


def _dashboard(df, has_bus=False):
    from worldenergydata.bsee.analysis.intervention.dashboard import (
        InterventionDashboard,
    )

    d = InterventionDashboard.__new__(InterventionDashboard)
    d._df = df
    d._has_bus = has_bus
    d._has_con = False
    d._insights = None
    d._fi = 0
    return d


def _iv_frame(years):
    return pd.DataFrame(
        {
            "RIG_NAME": ["W"] * len(years),
            "YEAR": years,
            "RIG_TYPE": ["wireline_unit"] * len(years),
            "API_WELL_NUMBER": [str(i) for i in range(len(years))],
            "BOTM_LEASE_NUM": [f"G{i}" for i in range(len(years))],
            "AREA_CODE": ["GC"] * len(years),
        }
    )


def test_dashboard_share_without_classified_activity_is_not_zero_percent():
    df = pd.DataFrame(
        {
            "RIG_NAME": ["X"],
            "YEAR": [2020],
            "RIG_TYPE": ["unknown"],
            "API_WELL_NUMBER": ["1"],
            "BOTM_LEASE_NUM": ["G1"],
            "AREA_CODE": ["GC"],
        }
    )
    content = _dashboard(df)._s1(1, 2020, 2020)["content"]
    assert "<strong>0%</strong>" not in content
    assert "not established" in content


def test_dashboard_decom_share_without_operator_column_is_not_evaluated():
    content = _dashboard(_iv_frame([2021, 2022]))._s9()["content"]
    assert "<strong>0.0%</strong>" not in content
    assert "not evaluated" in content


def test_dashboard_services_without_intervention_records_are_not_zero():
    df = pd.DataFrame(
        {
            "RIG_NAME": ["D"],
            "YEAR": [2020],
            "RIG_TYPE": ["drillship"],
            "API_WELL_NUMBER": ["1"],
            "BOTM_LEASE_NUM": ["G1"],
            "AREA_CODE": ["GC"],
        }
    )
    content = _dashboard(df)._s9()["content"]
    assert "<strong>0%</strong>" not in content
    assert "<strong>0</strong> wells" not in content


def test_dashboard_annual_average_states_years_covered():
    content = _dashboard(_iv_frame([2016, 2020]))._s8()["content"]
    # 2020 is the latest year, so it is a WAR reporting-lag year (#2690).
    assert "1 of 5 years in 2015-2019" in content


# ---------------------------------------------------------------------------
# intervention detail report
# ---------------------------------------------------------------------------


def _detail(has_bus=False):
    from worldenergydata.bsee.analysis.intervention.intervention_detail_report import (
        InterventionDetailReport,
    )

    r = InterventionDetailReport.__new__(InterventionDetailReport)
    r._hb = has_bus
    r._fi = 0
    return r


def test_detail_operators_without_operator_column_not_zero():
    content = _detail()._s2(_iv_frame([2021, 2022]))["content"]
    assert "Operators: <strong>0</strong>" not in content
    assert "Operators: <strong>not reported</strong>" in content


def test_detail_comparison_empty_service_not_zero_days():
    content = _detail()._s3(_iv_frame([2021, 2022]))["content"]
    # Coil tubing has no records: campaign days and operators are not computed.
    row = re.search(r"<tr><td>Coil Tubing Unit</td>(.*?)</tr>", content).group(1)
    assert row.count("<td>0</td>") == 2  # records and unique wells are true zeros
    assert "not computed" in row


def test_detail_duration_table_empty_service_not_zero_days():
    content = _detail()._s7(_iv_frame([2021, 2022]))["content"]
    row = re.search(r"<tr><td>Coil Tubing Unit</td>(.*?)</tr>", content).group(1)
    assert "<td>0</td><td>0</td><td>0</td>" not in row
    assert "not computed" in row


def test_detail_yoy_not_computed_across_an_empty_year():
    from worldenergydata.bsee.analysis.intervention.intervention_detail_report import (
        _yoy,
    )

    assert _yoy(_iv_frame([2018, 2020, 2020])) == "N/A (no records in 2019)"


# ---------------------------------------------------------------------------
# completion/intervention characterisation report
# ---------------------------------------------------------------------------


def test_completion_report_format_value_nan_not_printed():
    from worldenergydata.bsee.analysis.completion_intervention.report import (
        format_value,
    )

    assert format_value(NAN) == "not established"


# ---------------------------------------------------------------------------
# pipeline field report
# ---------------------------------------------------------------------------


def test_field_report_table_renders_missing_cells_as_not_reported():
    from worldenergydata.bsee.pipeline.field_report import _dataframe_to_html

    html = _dataframe_to_html(
        pd.DataFrame({"CUM_OIL_MMBBL": [NAN, 1.5], "FIELD_NAME": [None, "X"]})
    )
    _no_nan_text(html)
    assert html.count("not reported") == 2


def test_field_report_chart_names_row_when_table_has_several_fields():
    from worldenergydata.bsee.pipeline.field_report import _production_chart

    html = _production_chart(
        pd.DataFrame({"FIELD_CODE": ["AA", "BB"], "CUM_OIL_MMBBL": [2.0, 1.0]})
    )
    assert "AA" in html
    assert "1 of 2" in html


# ---------------------------------------------------------------------------
# Buckskin field report
# ---------------------------------------------------------------------------


def test_buckskin_wellbore_table_without_depth_column_not_zero():
    from worldenergydata.bsee.analysis.buckskin.report import BuckskinReport

    html = BuckskinReport._wellbore_table(
        pd.DataFrame({"API_WELL_NUMBER": ["608124000100"], "WELL_NAME": ["A"]})
    )
    assert "<td>0</td>" not in html
    assert "<td>N/A</td>" in html


def test_buckskin_annual_table_without_gas_column_not_zero(monkeypatch):
    from worldenergydata.bsee.analysis.buckskin import report as mod

    monkeypatch.setattr(mod, "_HAS_PLOTLY", False)
    rep = mod.BuckskinReport.__new__(mod.BuckskinReport)
    rep._analyzer = SimpleNamespace(
        _data={
            "production": pd.DataFrame(
                {"PROD_YEAR": [2020, 2021], "MON_O_PROD_VOL": [100.0, 200.0]}
            )
        }
    )
    html = rep._production_chart_html()
    assert "<td>0</td>" not in html
    assert "not reported" in html


def test_buckskin_summary_without_gas_column_not_zero():
    from worldenergydata.bsee.analysis.buckskin.analyzer import BuckskinAnalyzer
    from worldenergydata.bsee.analysis.buckskin.report import BuckskinReport

    prod = BuckskinAnalyzer(
        {
            "production": pd.DataFrame(
                {
                    "PROD_YEAR": [2020],
                    "MON_O_PROD_VOL": [365_000.0],
                    "BOTM_BLOCK_NUM": [872],
                }
            )
        }
    ).production_summary()
    html = BuckskinReport._production_section(prod)
    assert "0.00" not in html  # no gas/water volumes were supplied
    assert "<td>0.000</td>" not in html
    assert "not reported" in html
    # Oil remains a reported figure.
    assert "0.36" in html


def test_buckskin_summary_without_production_not_zero():
    from worldenergydata.bsee.analysis.buckskin.analyzer import BuckskinAnalyzer
    from worldenergydata.bsee.analysis.buckskin.report import BuckskinReport

    prod = BuckskinAnalyzer({}).production_summary()
    html = BuckskinReport._production_section(prod)
    assert "0.00" not in html
    assert "~0 bopd" not in html


# ---------------------------------------------------------------------------
# well data verification report formatter
# ---------------------------------------------------------------------------


def test_verification_summary_without_wells_not_zero_percent():
    from worldenergydata.bsee.analysis.well_data_verification.reports import (
        VerificationReportGenerator,
        VerificationSummary,
    )

    text = VerificationReportGenerator()._format_summary(
        VerificationSummary(0, 0, 0, 0)
    )
    assert "0.0%" not in text
    assert "not established" in text


def test_quality_report_nan_score_not_printed_or_graded():
    from worldenergydata.bsee.analysis.well_data_verification.reports import (
        DataQualityReport,
        VerificationReportGenerator,
    )

    text = VerificationReportGenerator()._format_quality_report(
        DataQualityReport(
            completeness_score=NAN, accuracy_score=0.9, consistency_score=0.9
        )
    )
    _no_nan_text(text)
    assert "Quality Grade: F" not in text
    assert "not evaluated" in text
