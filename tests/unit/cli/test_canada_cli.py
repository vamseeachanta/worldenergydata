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
        "101/11-36-006-05W4/2",
        "1AI102003015W4 2",
        "1AA060608114W600",
        "100143608517W601",
        "100143608517W6²0",
        "101143608517W600",
        "100143608527W600",
        "100143608917W600",
        "1AO102003015W4 2",
        "1D1102003015W4 2",
        "1F0102003015W4 2",
        "102/11-36-006-31W4/2",
        "102/11-36-006-31W5/2",
        "102/11-36-006-15W6/2",
        "102113600605W4",
        "102113600605W4/",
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


@pytest.mark.parametrize(
    "uwi",
    [
        "1AA102003015W4 2",
        "1HZ102003015W4 2",
        "100143608517W600",
        "100060608114W600",
        "100143608517W612",
        "100/14-36-085-17W6/02",
        "1AA060608112W600",
        "1D2102003015W4 2",
        "1W0102003015W4 2",
        "1F1102003015W4 2",
        "100/11-36-006-30W4/0",
        "102/11-36-006-30W5/2",
        "102/11-36-006-14W6/2",
        "102/11-36-006-34W3/2",
    ],
)
def test_valid_dls_exception_and_ranges(uwi):
    result = runner.invoke(canada.app, ["validate-uwi", uwi])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("province,expected", [("AB", 0), ("BC", 1)])
def test_w6_boundary_uses_declared_province(province, expected):
    result = runner.invoke(
        canada.app, ["validate-uwi", "1AA060608113W600", "--province", province]
    )
    assert result.exit_code == expected, result.output


def test_shared_w6_range_requires_province_only_when_rules_differ():
    # AER 2026 Subsurface Pressure Survey Schedule, p. 21, Pouce Coupe South.
    for uwi in ("100041407613W6 2", "100041407613W602"):
        assert runner.invoke(canada.app, ["validate-uwi", uwi]).exit_code == 0

    for uwi, accepted, refused in (
        ("100041407613W612", "BC", "AB"),
        ("1AA060608813W600", "AB", "BC"),
    ):
        args = ["validate-uwi", uwi]
        result = runner.invoke(canada.app, args)
        assert result.exit_code == 1, result.output
        assert "--province" in result.output
        assert runner.invoke(canada.app, [*args, "--province", accepted]).exit_code == 0
        assert runner.invoke(canada.app, [*args, "--province", refused]).exit_code == 1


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
