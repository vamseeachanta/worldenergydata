"""Figures printed by ``worldenergydata fieldecon`` against hand calculations."""

import re

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.fieldecon import app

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
