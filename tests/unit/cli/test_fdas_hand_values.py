"""Figures printed by ``worldenergydata fdas`` against hand calculations."""

import json
import re
import sys

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.fdas import app

YEAR_LATER = "[-1000" + ",0" * 11 + ",1210]"  # 1210 received after 12 months


def printed(command, *options):
    """Run a command and return its result table as {label: value}."""
    result = CliRunner().invoke(app, [command, *options])
    assert result.exit_code == 0, result.output
    rows = re.findall(r"│\s*(.+?)\s*│\s*(.+?)\s*│", result.output)
    return dict(rows)


@pytest.mark.parametrize(
    ("cashflows", "period", "expected"),
    [
        # -1000 + 660/1.1 + 605/1.21 = -1000 + 600 + 500 = 100
        ("[-1000,660,605]", "annual", "$100.00"),
        # Twelve months at 10 % a year: -1000 + 1210/1.1 = 100
        (YEAR_LATER, "monthly", "$100.00"),
        # The same list read as years: -1000 + 1210/1.1^12 = -614.46
        (YEAR_LATER, "annual", "$-614.46"),
    ],
)
def test_npv(cashflows, period, expected):
    table = printed("calculate-npv", "-c", cashflows, "-r", "0.10", "-p", period)
    assert table["Net Present Value"] == expected


def test_irr():
    """-100 now and 121 after two years: 1.1^2 = 1.21, so 10 % a year."""
    table = printed("calculate-irr", "-c", "[-100,0,121]", "-p", "annual")
    assert table["Annual IRR"] == "10.00%"


def test_mirr():
    """One receipt after 12 months: 1210/1000 - 1 = 21 % a year at any rate."""
    table = printed("calculate-mirr", "-c", YEAR_LATER, "-r", "0.10")
    assert table["Annual MIRR"] == "21.00%"


def test_mirr_compounds_receipts_at_the_reinvestment_rate():
    """500 after 6 months grows 6 months at 21 % a year: 500 x 1.1 = 550.

    550 + 600 after 12 months = 1150 on 1000, so 15 % a year.
    """
    cashflows = "[-1000,0,0,0,0,0,500,0,0,0,0,0,600]"
    table = printed("calculate-mirr", "-c", cashflows, "--reinvestment-rate", "0.21")
    assert table["Annual MIRR"] == "15.00%"


@pytest.mark.parametrize("entry", ["true", '"1"', "NaN", "Infinity"])
def test_cashflows_require_finite_json_numbers(entry):
    result = CliRunner().invoke(app, ["calculate-npv", "-c", f"[-100,{entry},110]"])
    assert result.exit_code == 1
    assert "finite JSON numbers" in result.output


def test_staged_investment():
    table = printed("calculate-npv", "-c", "[-400,-600,1210]", "-p", "annual")
    assert table["Investment"] == "$1,000.00"


@pytest.mark.parametrize("depth", ["nan", "inf", "-10"])
@pytest.mark.parametrize("fallback", [False, True])
def test_invalid_depth_is_never_classified(monkeypatch, depth, fallback):
    if fallback:
        monkeypatch.setitem(sys.modules, "worldenergydata.fdas.core.config", None)
    result = CliRunner().invoke(app, ["classify", "--", depth])
    assert result.exit_code == 2
    assert "Classification:" not in result.output


@pytest.mark.parametrize(
    "args",
    [
        ["calculate-npv", "-c", "[-100,110]", "-p", "annual"],
        ["calculate-mirr", "-c", "[-100,110]"],
        ["calculate-irr", "-c", "[-100,110]"],
        ["calculate-all", "-c", "[-100,110]"],
        ["analyze", "--field", "X"],
    ],
)
def test_missing_backend_fails(monkeypatch, args):
    monkeypatch.setitem(sys.modules, "worldenergydata.fdas.core.financial", None)
    monkeypatch.setitem(sys.modules, "worldenergydata.fdas.analysis.cashflow", None)
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1
    assert "FDAS" in result.output
    assert "Assumptions displayed" not in result.output


@pytest.mark.parametrize("rate", ["18.8", "-0.125", "nan", "inf"])
def test_invalid_royalty_rejected_before_display_or_export(tmp_path, rate):
    output = tmp_path / "result.json"
    result = CliRunner().invoke(
        app, ["analyze", "-f", "X", "--royalty-rate", rate, "-o", str(output)]
    )
    assert result.exit_code == 2
    assert "Analysis Configuration" not in result.output
    assert not output.exists()


def test_failed_export_keeps_previous_result(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    previous = b'{"oil_price":75}'
    output.write_bytes(previous)

    def fail_dump(data, stream, **kwargs):
        stream.write("{")
        raise OSError("disk full")

    monkeypatch.setattr(json, "dump", fail_dump)
    result = CliRunner().invoke(app, ["analyze", "-f", "X", "-o", str(output)])
    assert result.exit_code == 1
    assert "disk full" in result.output
    assert output.read_bytes() == previous
    assert list(tmp_path.iterdir()) == [output]


def test_export_is_strict_json(tmp_path):
    output = tmp_path / "result.json"
    args = ["analyze", "-f", "X", "-o", str(output), "--royalty-rate", "1"]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert json.loads(output.read_text())["assumptions"]["royalty_rate"] == 1
    assert CliRunner().invoke(app, [*args, "--oil-price", "nan"]).exit_code == 1
    assert json.loads(output.read_text())["configuration"]["oil_price"] == 75
