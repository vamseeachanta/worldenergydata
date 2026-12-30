"""Exercise SODIR commands against small, synthetic local inputs."""

import json
from datetime import datetime

import pandas as pd
import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands import sodir
from worldenergydata.sodir.data import SodirData


@pytest.fixture
def analyze(tmp_path):
    (tmp_path / "sodir_fields.csv").write_text(
        "field_name,recoverable_oil_mmbbl,recoverable_gas_bcf,recovery_factor,water_depth_m,status\n"
        "Troll,2.0,3.0,,100,Active\nEkofisk,1.0,2.0,,90,Active\n"
    )

    def run(*args):
        return CliRunner().invoke(
            sodir.app, ["analyze", "-d", str(tmp_path), "-o", str(tmp_path), *args]
        )

    return run


@pytest.mark.parametrize("price", [100, 85])
def test_field_revenue_uses_requested_price(analyze, tmp_path, price):
    result = analyze(
        "-t", "field", "-f", "Troll", "--include-npv", "--oil-price", str(price)
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    economics = report["field"]["economics"]
    assert economics["oil_price_assumption"] == price
    assert economics["estimated_revenue_mmusd"] == 2 * price


@pytest.mark.parametrize("price", ["nan", "inf"])
def test_nonfinite_price_is_refused(analyze, tmp_path, price):
    result = analyze(
        "-t", "field", "-f", "Troll", "--include-npv", "--oil-price", price
    )
    assert result.exit_code != 0
    assert "--oil-price" in result.output
    assert not list(tmp_path.glob("*.json"))


def test_same_second_reports_survive(analyze, tmp_path, monkeypatch):
    class FrozenTime(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 12, 26, 15, 48, 48)

    monkeypatch.setattr(sodir, "datetime", FrozenTime)
    for name in ("Troll", "Ekofisk"):
        result = analyze("-t", "field", "-f", name)
        assert result.exit_code == 0, result.output
    names = [
        json.loads(path.read_text())["field"]["field_name"]
        for path in tmp_path.glob("sodir_analysis_*.json")
    ]
    assert sorted(names) == ["Ekofisk", "Troll"]


@pytest.mark.parametrize(
    "options", [[], ["-t", "field"], ["-t", "portfolio"], ["-t", "temporal"]]
)
def test_missing_field_fails_before_saving(analyze, tmp_path, options):
    result = analyze(*options, "--field", "NonExistent")
    assert result.exit_code == 1
    assert "Field not found" in result.output
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize(
    "collected,code", [([], 1), (["fields"], 1), (["fields", "wellbores"], 0)]
)
def test_collect_requires_all_requested_datasets(
    monkeypatch, tmp_path, collected, code
):
    records = {"fields": [{"fldName": "Troll"}], "wellbores": [{"wlbName": "31/2-1"}]}

    def fetch(self, dataset_type, since, filters):
        return records[dataset_type] if dataset_type in collected else []

    monkeypatch.setattr(SodirData, "_fetch_data", fetch)
    result = CliRunner().invoke(
        sodir.app, ["collect", "-t", "fields", "-t", "wellbores", "-o", str(tmp_path)]
    )
    assert result.exit_code == code, result.output
    assert ("Data saved to" in result.output) == bool(collected)
    assert ("Pending" in result.output) == bool(code)
    assert result.output.count("Collected") == len(collected)
    for dataset, name in [("fields", "Troll"), ("wellbores", "31/2-1")]:
        path = tmp_path / f"sodir_{dataset}.parquet"
        assert path.exists() == (dataset in collected)
        if path.exists():
            column = f"{dataset[:-1]}_name"
            assert pd.read_parquet(path)[column].tolist() == [name]


@pytest.mark.parametrize("fmt", ["csv", "json", "excel"])
def test_collect_uses_requested_format(monkeypatch, tmp_path, fmt):
    monkeypatch.setattr(SodirData, "_fetch_data", lambda *args: [{"fldName": "Troll"}])
    result = CliRunner().invoke(
        sodir.app, ["collect", "-t", "fields", "-f", fmt, "-o", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    extension = "xlsx" if fmt == "excel" else fmt
    read = {"csv": pd.read_csv, "json": pd.read_json, "excel": pd.read_excel}[fmt]
    assert read(tmp_path / f"sodir_fields.{extension}")["field_name"].tolist() == [
        "Troll"
    ]


def test_collect_write_failure_is_not_a_save(monkeypatch, tmp_path):
    monkeypatch.setattr(SodirData, "_fetch_data", lambda *args: [{"fldName": "Troll"}])
    (tmp_path / "sodir_fields.parquet").mkdir()
    result = CliRunner().invoke(
        sodir.app, ["collect", "-t", "fields", "-o", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "Data saved to" not in result.output
    assert "Collected" not in result.output


def test_missing_measurements_are_json_null(analyze, tmp_path):
    result = analyze("-t", "comprehensive", "-f", "Troll")
    assert result.exit_code == 0, result.output
    report = json.loads(
        next(tmp_path.glob("*.json")).read_text(), parse_constant=pytest.fail
    )
    assert report["portfolio"]["average_recovery_factor"] is None
    assert report["field"]["metrics"]["recovery_efficiency"] is None
    ranking = report["portfolio"]["field_rankings"]["by_recovery_factor"]
    assert ranking[0]["recovery_factor"] is None


@pytest.mark.parametrize("factor", [-1, 45])
def test_impossible_recovery_factor_is_rejected(factor):
    with pytest.raises(ValueError, match="recovery"):
        sodir.portfolio_summary_rows(
            {"total_fields": 1, "average_recovery_factor": factor}
        )


def test_small_reserves_retain_precision():
    rows = dict(
        sodir.portfolio_summary_rows(
            {
                "total_fields": 1,
                "total_recoverable_oil": 0.04,
                "total_recoverable_gas": 0.04,
            }
        )
    )
    assert rows["Total Recoverable Oil"] == "0.04 MMbbl"
    assert rows["Total Recoverable Gas"] == "0.04 BCF"


def test_empty_file_is_not_available(tmp_path):
    (tmp_path / "sodir_fields.csv").touch()
    (tmp_path / "sodir_wellbores.csv").write_text("name\nA\n")
    result = CliRunner().invoke(sodir.app, ["status", "--verbose", "-d", str(tmp_path)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert any("Fields" in line and "Not collected" in line for line in lines)
    assert any("Wellbores" in line and "Available" in line for line in lines)


def test_nested_nonfinite_values_become_null():
    results = {
        "profile": pd.DataFrame({"oil": [float("inf"), 0.0]}),
        "values": pd.Series({"gas": float("-inf")}),
    }
    assert sodir._convert_results_to_serializable(results) == {
        "profile": [{"oil": None}, {"oil": 0.0}],
        "values": {"gas": None},
    }


@pytest.mark.parametrize(
    "options,factors",
    [
        (["-t", "portfolio"], [45, 45]),
        (["-t", "portfolio"], [1.5, 0.2]),
        (["-t", "field", "-f", "Troll"], [45, 0.2]),
        (["-f", "Troll"], [0.2, -0.1]),
    ],
)
def test_invalid_recovery_fails_before_writing_report(
    analyze, tmp_path, options, factors
):
    path = tmp_path / "sodir_fields.csv"
    fields = pd.read_csv(path)
    fields["recovery_factor"] = factors
    fields.to_csv(path, index=False)
    result = analyze(*options)
    assert result.exit_code == 1
    assert "recovery" in result.output
    assert not list(tmp_path.glob("*.json"))
