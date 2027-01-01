"""PRO-123: CLI summaries show missing and failed results as such."""

from __future__ import annotations

import pandas as pd
from typer.testing import CliRunner

from worldenergydata.cli.commands import bsee as bsee_cli
from worldenergydata.cli.commands import fdas as fdas_cli
from worldenergydata.cli.commands import sodir as sodir_cli
from worldenergydata.cli.verdicts import completion_line

runner = CliRunner()


def _calculate_all(cashflows: str) -> str:
    result = runner.invoke(
        fdas_cli.app, ["calculate-all", "-c", cashflows, "-p", "annual"]
    )
    assert result.exit_code == 0, result.output
    return " ".join(result.output.split())


def test_calculate_all_no_investment_payback_is_not_zero_years() -> None:
    # Main printed "Payback Period │ 0.0 years" for cashflows with no outlay.
    output = _calculate_all("[100,200]")
    assert "0.0 years" not in output
    assert "Not applicable (no negative cashflow)" in output


def test_calculate_all_rejects_nonfinite_input() -> None:
    result = runner.invoke(fdas_cli.app, ["calculate-all", "-c", "[NaN,100,200]"])
    assert result.exit_code == 1
    assert "finite JSON numbers" in result.output


def test_calculate_all_missing_payback_row_is_shown(monkeypatch) -> None:
    from worldenergydata.fdas.core import financial

    def fail_payback(cashflows, period):
        raise financial.FinancialCalculationError("payback failed")

    monkeypatch.setattr(financial, "payback_analysis", fail_payback)
    output = _calculate_all("[-100,100,200]")
    assert "Payback Period" in output
    assert "Not established (payback failed)" in output


def test_calculate_all_irr_without_sign_change_states_reason() -> None:
    rows = dict(
        fdas_cli.summary_metric_rows(
            {
                "npv": 529.75,
                "irr_annual": None,
                "irr_error": "IRR calculation failed: no rate gives a net present value of zero",
                "mirr_annual": float("nan"),
                "payback_years": 0.0,
                "validation": {"has_negative": False},
            }
        )
    )
    assert rows["Annual IRR"].startswith(
        "[yellow]Not established (IRR calculation failed"
    )
    assert "0.0%" not in rows["Annual IRR"] and "nan" not in rows["Annual MIRR"]


def test_calculate_all_negative_npv_and_never_payback() -> None:
    output = _calculate_all("[-1000,100,100]")
    assert "$-826.45" in output
    assert "Never" in output


def test_fdas_analyze_does_not_report_ready_without_economics() -> None:
    # Main showed a green "Analysis Ready" and "Analysis completed" although no
    # production, NPV, IRR or payback was computed.
    assert "Analysis Ready" not in fdas_cli.ANALYZE_STATUS_TEXT
    assert "Not evaluated" in fdas_cli.ANALYZE_STATUS_TEXT
    assert "not evaluated" in fdas_cli.ANALYZE_CLOSING_TEXT


def test_sodir_portfolio_total_states_coverage_and_missing_reads_not_zero() -> None:
    rows = dict(
        sodir_cli.portfolio_summary_rows(
            {
                "total_fields": 43,
                "total_recoverable_oil": 10.0,
                "recoverable_oil_field_count": 41,
                "total_recoverable_gas": 0.0,
                "recoverable_gas_field_count": 0,
                "average_recovery_factor": float("nan"),
            }
        )
    )
    # Main: "10.0 MMbbl", "0.0 BCF" and "nan%".
    assert rows["Total Recoverable Oil"] == (
        "10.0 MMbbl (total over 41 of 43 fields; 2 without data)"
    )
    assert "Not established" in rows["Total Recoverable Gas"]
    assert "Not established" in rows["Avg Recovery Factor"]


def test_sodir_analyze_missing_field_is_not_success() -> None:
    line = sodir_cli.analysis_closing_line({}, "TROLL")
    assert "successfully" not in line and "TROLL" in line


def test_collection_with_pending_types_is_not_success() -> None:
    # Main printed "Data collection completed successfully" with types pending
    # (sodir, texas_rrc, canada and mexico_cnh collect/scrape/download).
    line = completion_line("Data collection", ["fields", "wellbores"], ["fields"])
    assert "successfully" not in line
    assert "1 of 2 not completed (wellbores)" in line
    assert "successfully" in completion_line("Download", ["a"], ["a"])


def test_bsee_data_retrieval_missing_is_not_zero_and_empty_is_not_available() -> None:
    # Main: not found printed records "0"; an empty frame printed "Available".
    assert bsee_cli.retrieval_status(None) == (
        "Not established",
        "[yellow]Not found[/yellow]",
    )
    assert "Available" not in bsee_cli.retrieval_status(pd.DataFrame())[1]
    line = bsee_cli.retrieval_closing_line(
        [
            ("Well Data", "3", "[green]Available[/green]"),
            ("Production Data", *bsee_cli.retrieval_status(None)),
        ]
    )
    assert "incomplete: 1 of 2" in line and "Production Data" in line
