"""Offline CLI regression tests for NDBC analysis."""

from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands import ndbc
from worldenergydata.metocean.ndbc import NDBCClient

SAMPLE = Path(__file__).parents[2] / "fixtures/ndbc/42001h2023.txt"


def _run(output, *options, years="2023", sample=SAMPLE):
    args = ["--station", "42001", "--years", years, "--output", str(output)]
    if sample is not None:
        args.extend(["--sample-file", str(sample)])
    return CliRunner().invoke(ndbc.app, [*args, *options])


def test_wrong_observation_year(tmp_path):
    result = _run(tmp_path, years="2024")
    assert result.exit_code == 0, result.output
    assert "No records" in result.output and not list(tmp_path.iterdir())


def _scatter(path, rows, *options):
    sample = path / "sample.txt"
    sample.write_text("#YY MM DD hh WVHT DPD\n" + rows)
    result = _run(path, *options, sample=sample)
    assert result.exit_code == 0, result.output
    return pd.read_csv(path / "42001_scatter_pct.csv", index_col=0)


@pytest.mark.parametrize("period", [26.0, 26.67])
def test_long_period_in_scatter(tmp_path, period):
    matrix = _scatter(tmp_path, f"2023 01 01 00 1 8\n2023 01 01 01 4 {period}\n")
    assert matrix.loc["1.0-2.0", "8.0-10.0"] == 50
    assert matrix.loc["4.0-5.0", "26.0-28.0"] == 50


def test_quarter_width_labels(tmp_path):
    matrix = _scatter(
        tmp_path,
        "2023 01 01 00 1.24 8.24\n",
        "--hs-bin-size",
        "0.25",
        "--tp-bin-size",
        "0.25",
    )
    assert matrix.loc["1.00-1.25", "8.00-8.25"] == 100


@pytest.mark.parametrize("heights", [[1, None, 3], [1, None, 3, 2]])
def test_missing_downloaded_height(tmp_path, monkeypatch, heights):
    frame = pd.DataFrame(
        {
            "observation_time": pd.Timestamp("2023-01-01"),
            "hs": heights,
            "dpd": 8,
            "mwd": 90,
        }
    )
    monkeypatch.setattr(NDBCClient, "get_historical", lambda *args: frame)
    result = _run(tmp_path, sample=None)
    assert result.exit_code == 0, result.output
    output = " ".join(result.output.replace("│", " ").split())
    assert "Mean Hs (m) 2.00" in output and "Max Hs (m) 3.00" in output
    assert (tmp_path / "42001_weibull_2p.json").exists() == (len(heights) == 4)


@pytest.mark.parametrize(
    "option,value",
    [
        ("--hs-bin-size", "0"),
        ("--tp-bin-size", "nan"),
        ("--hs-bin-size", "inf"),
        ("--tp-bin-size", "-1"),
        ("--weibull-params", "4"),
    ],
)
def test_invalid_analysis_option(tmp_path, option, value):
    result = _run(tmp_path, option, value)
    assert result.exit_code != 0 and option in result.output
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("years", ["2024-2023", "0000", "123", "10000"])
def test_invalid_years(tmp_path, years):
    result = _run(tmp_path, years=years)
    assert result.exit_code != 0 and "--years" in result.output
    assert not list(tmp_path.iterdir())


def test_missing_input_file(tmp_path):
    result = _run(tmp_path, sample=tmp_path / "missing.txt")
    assert result.exit_code != 0 and "--sample-file" in result.output
