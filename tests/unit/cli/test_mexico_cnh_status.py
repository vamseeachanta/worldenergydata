"""Regression tests for the Mexico CNH well key and local data inventory."""

import os
from datetime import datetime, timedelta

import numpy as np
import pytest
import typer
from rich.console import Console
from typer.testing import CliRunner

from worldenergydata.cli.commands import mexico_cnh


@pytest.mark.parametrize(
    "key",
    [
        "01-58-030-036-0000",
        "01-58-030-036-00006-0",
        "00-58-030-036-00006-00",
        "01-58-030-036-0000A-00",
    ],
)
def test_invalid_well_key(key):
    result = CliRunner().invoke(mexico_cnh.app, ["validate-clave", key])
    assert result.exit_code == 1
    assert "Invalid Clave" in result.output


@pytest.mark.parametrize(
    "key",
    [
        "01-58-030-036-00006-00",
        "01580300360000600",
        "01-58-030-03600006-00",
        "01-58-030-036-00006-00-01",
    ],
)
def test_well_key_fields(key):
    result = CliRunner().invoke(mexico_cnh.app, ["validate-clave", key, "--verbose"])
    assert result.exit_code == 0, result.output
    assert "Well Type" in result.output and "Region" not in result.output
    rows = {
        " ".join(line.replace("│", " ").split()) for line in result.output.splitlines()
    }
    assert "Well Code 03600006" in rows
    assert "Operator Registration 036" in rows
    assert "Well Number 00006" in rows


@pytest.mark.parametrize(
    "value",
    [
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2025, 1, 1),
        np.datetime64("2025-01-01"),
        1 + 2j,
        b"01580300360000600",
    ],
)
def test_command_inputs_are_strict(tmp_path, value):
    with pytest.raises(ValueError):
        mexico_cnh.validate_clave(value, verbose=False)
    with pytest.raises(ValueError):
        mexico_cnh.status(value, check_selenium=False, verbose=False)
    with pytest.raises(ValueError):
        mexico_cnh.validate_clave("01580300360000600", verbose=value)
    with pytest.raises(ValueError):
        mexico_cnh.status(tmp_path, check_selenium=value, verbose=False)
    with pytest.raises(ValueError):
        mexico_cnh.status(tmp_path, check_selenium=False, verbose=value)


def test_flags_and_data_are_distinct(tmp_path):
    with pytest.raises(ValueError):
        mexico_cnh.validate_clave(True, verbose=False)
    with pytest.raises(ValueError):
        mexico_cnh.status(False, check_selenium=False, verbose=False)
    with pytest.raises(ValueError):
        mexico_cnh.status(tmp_path, check_selenium=False, verbose="false")
    with pytest.raises(ValueError):
        mexico_cnh.validate_clave("01580300360000600", verbose="false")


def _status(path, monkeypatch):
    monkeypatch.setattr(mexico_cnh, "console", Console(width=140))
    result = CliRunner().invoke(
        mexico_cnh.app, ["status", "--verbose", "--data-path", str(path)]
    )
    assert result.exit_code == 0, result.output
    return " ".join(result.output.replace("│", " ").split())


def test_empty_file_is_reported_without_coverage(tmp_path, monkeypatch):
    folder = tmp_path / "open_data"
    folder.mkdir()
    (folder / "production.csv").touch()
    output = _status(tmp_path, monkeypatch)
    assert "Empty Files 1" in output and "No data files found" in output
    assert "Production 0 Not collected" in output
    assert "Data Available" not in output


def test_log_does_not_change_coverage_or_freshness(tmp_path, monkeypatch):
    for name, year in [("production.csv", 2023), ("wells.log", 2025)]:
        path = tmp_path / name
        path.write_text("oil\n1\n" if year == 2023 else "download failed")
        stamp = datetime(year, 11, 14).timestamp()
        os.utime(path, (stamp, stamp))
    output = _status(tmp_path, monkeypatch)
    assert "Data Files 1" in output and "Wells 0 Not collected" in output
    assert "Last Updated 2023-11-14" in output


def test_nested_data_source_and_type(tmp_path, monkeypatch):
    folder = tmp_path / "open_data" / "production" / "2025"
    folder.mkdir(parents=True)
    (folder / "01.csv").write_text("oil\n1\n")
    (tmp_path / "wells.csv").write_text("id\n1\n")
    output = _status(tmp_path, monkeypatch)
    assert "Production 1 Available" in output
    assert "Data Sources Datos Abiertos" in output and "Data Available" in output


@pytest.mark.parametrize(
    "directory,filename,expected",
    [
        ("open_data", "production.csv", "Data Sources Datos Abiertos"),
        ("sih", "wells.csv", "Data Sources SIH Dashboard"),
        ("production", "01.csv", "Production 1 Available"),
    ],
)
def test_selected_directory_counts(
    tmp_path, monkeypatch, directory, filename, expected
):
    folder = tmp_path / directory
    folder.mkdir()
    (folder / filename).write_text("id\n1\n")
    assert expected in _status(folder, monkeypatch)


def test_relative_parent_is_the_selected_directory(tmp_path, monkeypatch):
    child = tmp_path / "open_data" / "2025"
    child.mkdir(parents=True)
    (child / "wells.csv").write_text("id\n1\n")
    monkeypatch.chdir(child)
    assert "Data Sources Datos Abiertos" in _status("..", monkeypatch)


def test_status_refuses_file_as_directory(tmp_path):
    path = tmp_path / "production.csv"
    path.write_text("oil\n1\n")
    result = CliRunner().invoke(mexico_cnh.app, ["status", "--data-path", str(path)])
    assert result.exit_code == 2 and "--data-path" in result.output
    with pytest.raises(typer.BadParameter):
        mexico_cnh.status(path)


@pytest.mark.parametrize(
    "relative_path",
    [
        "nonproduction/2025/wells.csv",
        "production/2025/wells.csv",
        "production/2025/SIH_Wells_01.CSV",
        "production/wells/2025/01.csv",
    ],
)
def test_most_specific_type_wins(tmp_path, monkeypatch, relative_path):
    path = tmp_path / relative_path
    path.parent.mkdir(parents=True)
    path.write_text("id\n1\n")
    output = _status(tmp_path, monkeypatch)
    assert "Wells 1 Available" in output
    assert "Production 0 Not collected" in output


def test_unrelated_names_do_not_supply_coverage(tmp_path, monkeypatch):
    folder = tmp_path / "nonproduction" / "not_open_data" / "nosih"
    folder.mkdir(parents=True)
    (folder / "01.csv").write_text("id\n1\n")
    output = _status(tmp_path, monkeypatch)
    assert "Data Files 1" in output
    assert "Production 0 Not collected" in output
    assert "Data Available" not in output


def test_size_in_decimal_mb(tmp_path, monkeypatch):
    (tmp_path / "production.csv").write_bytes(b"1\n" * 500_000)
    assert "Data Size 1.00 MB" in _status(tmp_path, monkeypatch)


def test_config_matches_well_key_examples():
    import re
    from pathlib import Path

    import yaml

    path = Path(__file__).parents[3] / "config/mexico_cnh.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))["validation"][
        "clave_pozo"
    ]
    for key in ("01-58-030-036-00006-00", "01-58-030-03600006-00-01"):
        assert re.fullmatch(config["regex"], key)
        assert re.fullmatch(config["compact_regex"], key.replace("-", ""))
    assert not re.fullmatch(config["regex"], "01-01-01-00001")
