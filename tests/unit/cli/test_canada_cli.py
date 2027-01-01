"""Regression tests for Canadian data CLI output."""

import json
import re
from datetime import datetime
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands import canada

runner = CliRunner()


def test_same_second_reports_survive(tmp_path, monkeypatch):
    clock = Mock()
    clock.now.return_value = datetime(2024, 1, 1, 12)
    monkeypatch.setattr(canada, "datetime", clock)
    analysis = Mock()
    monkeypatch.setattr("worldenergydata.canada.analysis.CanadaAnalysis", analysis)
    for province in ("AB", "BC"):
        analysis.return_value.run.return_value = {"province": province}
        result = runner.invoke(
            canada.app, ["analyze", "-p", province, "-o", str(tmp_path)]
        )
        assert result.exit_code == 0, result.output
    reports = tmp_path.glob("canada_analysis_*.json")
    assert sorted(json.loads(path.read_text())["province"] for path in reports) == [
        "AB",
        "BC",
    ]


@pytest.mark.parametrize(
    "uwi", ["102113600605W4 2", "102/11-36-006-05W4/2", "102113600605W402"]
)
def test_dls_components(uwi):
    result = runner.invoke(canada.app, ["validate-uwi", uwi])
    assert result.exit_code == 0, result.output
    assert re.search(r"Survey System\s*│\s*1\b", result.output)
    assert re.search(r"Location Exception\s*│\s*02\b", result.output)
    assert re.search(r"Event Sequence\s*│\s*2\b", result.output)


@pytest.mark.parametrize(
    "uwi",
    [
        "902/11-36-006-05W4/2",
        "102/11-36-000-05W4/2",
        "102/11-36-006-00W4/2",
        "102/11-36-006-05WX/2",
        "102/11-36-006-05W4/1",
        "102/11-36-006-05W4/X",
        "102113600605W401",
        "102113600605W412",
    ],
)
def test_invalid_dls_components(uwi):
    result = runner.invoke(canada.app, ["validate-uwi", uwi])
    assert result.exit_code == 1
    assert "Invalid UWI" in result.output


def test_province_codes_are_complete_tokens(tmp_path):
    (tmp_path / "BC_wells_table.csv").touch()
    result = runner.invoke(canada.app, ["status", "-d", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "British Columbia" in result.output
    assert "Alberta" not in result.output


def test_size_in_decimal_megabytes(tmp_path):
    with (tmp_path / "wells.csv").open("wb") as stream:
        stream.truncate(2_000_000)
    result = runner.invoke(canada.app, ["status", "-d", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "2.00 MB" in result.output
