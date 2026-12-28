"""Input and output checks for the Lower Tertiary portfolio commands."""

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.lower_tertiary import app


@pytest.mark.parametrize(
    "option,value",
    [
        ("--discount-rate", "-1"),
        ("--discount-rate", "1.01"),
        ("--discount-rate", "nan"),
        ("--discount-rate", "inf"),
        ("--oil-price", "nan"),
        ("--oil-price", "inf"),
    ],
)
def test_reject_invalid_scenario_before_writing(tmp_path, option, value):
    args = ["portfolio-economics", "--output-csv", str(tmp_path / "out.csv")]
    result = CliRunner().invoke(app, [*args, option, value])
    assert result.exit_code == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("section", ["hse", "hsee", ""])
def test_write_only_selected_csv(tmp_path, section):
    existing = tmp_path / "operator_concentration.csv"
    existing.write_text("previous")
    args = ["portfolio-analytics", "--output-dir", str(tmp_path), "--section", section]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == (0 if section == "hse" else 1)
    assert existing.read_text() == "previous"
    expected = {existing}
    if section == "hse":
        hse = tmp_path / "hse_per_field.csv"
        assert "field_id" in hse.read_text()
        expected.add(hse)
    assert set(tmp_path.iterdir()) == expected


@pytest.mark.parametrize("command", ["portfolio-economics", "portfolio-analytics"])
def test_reject_colliding_outputs_before_writing(tmp_path, command):
    csv = tmp_path / "hse_per_field.csv"
    csv.write_text("previous")
    args = ["--output-dir", str(tmp_path)]
    if command == "portfolio-economics":
        args = ["--output-csv", str(csv)]
    alias = tmp_path / ".." / tmp_path.name / csv.name
    result = CliRunner().invoke(app, [command, *args, "--output-html", str(alias)])
    assert result.exit_code == 2
    assert csv.read_text() == "previous"
    assert list(tmp_path.iterdir()) == [csv]
