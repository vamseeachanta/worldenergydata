"""PRO-160: ``fieldecon analyze --royalty-rate`` is used, 0 included.

Main passed the given rate only as the fallback of the assumptions lookup, so
the development system's assumption (18.80 % for subsea15) was shown whatever
was given: ``--royalty-rate 0`` printed 0.00 % in the configuration panel and
18.80 % in the analysis table.
"""

import re

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.fieldecon import app
from worldenergydata.fieldecon.core.config import AssumptionsManager


def analysis_table(*options):
    result = CliRunner().invoke(app, ["analyze", "--field", "X", *options])
    assert result.exit_code == 0, result.output
    return dict(re.findall(r"│\s*(.+?)\s*│\s*(.+?)\s*│", result.output))


@pytest.mark.parametrize(("given", "shown"), [("0", "0.00%"), ("0.125", "12.50%")])
def test_given_royalty_rate_is_used(given, shown):
    table = analysis_table("--royalty-rate", given)
    assert table["Royalty Rate"] == f"{shown} (--royalty-rate)"


def test_default_royalty_rate_comes_from_the_assumptions():
    expected = AssumptionsManager().get("subsea15", "ROYALTY_RATE", 0.188)
    table = analysis_table()
    assert table["Royalty Rate"] == f"{expected:.2%} (subsea15 assumptions)"
