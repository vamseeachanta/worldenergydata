"""Texas RRC CLI regressions with local data and simulated downloads."""

import json
from datetime import datetime, timedelta
from unittest.mock import Mock

import numpy as np
import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.texas_rrc import analyze, app
from worldenergydata.texas_rrc.data.texas_rrc_data import TexasRRCData


def invoke(*args):
    return CliRunner().invoke(app, list(args))


def test_radius_cannot_hide_pipelines(tmp_path):
    result = invoke(
        "build-infrastructure-access-metrics",
        "--nearby-radius-miles",
        "1",
        "--dry-run",
        "--root",
        str(tmp_path),
    )
    assert result.exit_code == 2
    assert "25" in result.output


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    monkeypatch.setattr(TexasRRCData, "client", property(lambda self: client))
    return client


@pytest.mark.parametrize(
    "filters",
    [
        ["--districts", "08"],
        ["--start-date", "2025-01-01"],
        ["--end-date", "2025-02-01"],
    ],
)
def test_bulk_production_rejects_filters(tmp_path, client, filters):
    result = invoke("collect", "--types", "production", "-o", str(tmp_path), *filters)
    assert result.exit_code != 0
    assert "filter" in result.output.lower()
    client.download_pdq_dump.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ["--types", "wells", "--districts", "08"],
        ["--types", "production"],
    ],
)
def test_download_timeout_fails(tmp_path, client, args):
    client.download_wellbore_data.side_effect = TimeoutError("timeout")
    client.download_pdq_dump.side_effect = TimeoutError("timeout")
    result = invoke("collect", "-o", str(tmp_path), *args)
    assert result.exit_code == 1
    assert "1 of 1 not completed" in result.output
    assert "Collected" not in result.output


def test_analyze_only_selected_district(tmp_path):
    (tmp_path / "production.csv").write_text(
        "district,production_date,oil_production,gas_production\n08,2025-01,100,12\n01,2024-01,200,6\n"
    )
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("texas_rrc_analysis_*.json")).read_text())[
        "production"
    ]
    assert report["total_records"] == 1
    (row,) = report["aggregated_data"]
    assert row["district"] == "08"
    assert row["oil_production"] == 100


@pytest.mark.parametrize(
    "headers,gas,boe",
    [
        ("Oil (BBL),Gas Production", 12, 102),
        ("Oil Production,Gas (MCF)", 600, 200),
        ("Oil  Production,Gas Production", 12, 102),
    ],
)
def test_analyze_preserves_loader_volume_headers(tmp_path, headers, gas, boe):
    (tmp_path / "production.csv").write_text(f"District,{headers}\n08,100,{gas}\n")
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    (row,) = report["production"]["aggregated_data"]
    assert row["boe_total"] == boe
    assert row["oil_production"] == 100
    assert row["gas_production"] == gas


@pytest.mark.parametrize(
    "content",
    [
        "District,District  Name,Oil Production\n08,01,100\n",
        "District,Oil Production,Oil  Production\n08,100,200\n",
        "District,Oil Production,Oil (BBL)\n08,100,200\n",
        "District,Oil (BBL),Gas Production\n08,invalid,12\n",
    ],
    ids=["district-conflict", "duplicate", "volume-conflict", "bad-volume"],
)
def test_analyze_rejects_invalid_loader_columns(tmp_path, content):
    (tmp_path / "production.csv").write_text(content)
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 1
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("options", [[], ["--district", "05"]])
@pytest.mark.parametrize(
    "content",
    [
        "district,oil_production\n05,100\n5.0,200\n",
        "District Name,district,oil_production\n 05.00 ,05,100\n5.0,,200\n",
    ],
    ids=["district", "aliases"],
)
def test_analyze_normalizes_decimal_districts(tmp_path, content, options):
    (tmp_path / "production.csv").write_text(content)
    result = invoke(
        "analyze", "--data-path", str(tmp_path), "-o", str(tmp_path), *options
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    (row,) = report["production"]["aggregated_data"]
    assert row["district"] == "05"
    assert row["oil_production"] == 300


@pytest.mark.parametrize(
    "leases,expected",
    [
        (("123456", " 123456 ", ""), 1),
        (("001234", "1234", "5678"), 2),
        (("", "  ", ""), 0),
    ],
)
def test_analyze_counts_only_distinct_reported_leases(tmp_path, leases, expected):
    (tmp_path / "production.csv").write_text(
        "district,oil_production,lease_number\n"
        f"08,100,{leases[0]}\n08,200,{leases[1]}\n08,300,{leases[2]}\n"
    )
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    (row,) = report["production"]["aggregated_data"]
    assert row["oil_production"] == 600
    assert row["lease_count"] == expected


@pytest.mark.parametrize("lease", ["NaN", "None", "123.5", "True", "invalid"])
def test_analyze_rejects_malformed_lease_number(tmp_path, lease):
    (tmp_path / "production.csv").write_text(
        f"district,oil_production,lease_number\n08,100,{lease}\n"
    )
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 1
    assert "lease" in result.output.lower()
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize(
    "rows,line", [("08\n", 2), ("08,100\n01\n", 3), ("08,100,200\n", 2)]
)
def test_analyze_rejects_wrong_width_before_filtering(tmp_path, rows, line):
    (tmp_path / "production.csv").write_text(f"district,oil_production\n{rows}")
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 1
    assert f"line {line}" in result.output
    assert not list(tmp_path.glob("*.json"))


def test_analyze_explicit_blank_cells_keep_the_record(tmp_path):
    (tmp_path / "production.csv").write_text(
        "district,oil_production,lease_number\n08,,\n"
    )
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())["production"]
    assert report["total_records"] == 1
    (row,) = report["aggregated_data"]
    assert row["oil_production"] == 0
    assert row["lease_count"] == 0


@pytest.mark.parametrize(
    "value",
    [
        None,
        np.bool_(False),
        np.int32(1),
        np.ma.masked,
        float("nan"),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2025, 1, 1),
        np.datetime64("2025-01-01"),
        1 + 2j,
        "false",
    ],
)
def test_analyze_requires_a_boolean_verbose_flag(tmp_path, value):
    (tmp_path / "production.csv").write_text("district,oil_production\n08,100\n")
    with pytest.raises(ValueError):
        analyze(None, None, None, False, tmp_path, tmp_path, value)
    assert not list(tmp_path.glob("*.json"))


def test_status_ignores_dates(tmp_path):
    (tmp_path / "production_district_08_2025-01-03.csv").touch()
    result = invoke("status", "-d", str(tmp_path))
    assert result.exit_code == 0
    line = next(
        line for line in result.output.splitlines() if "Districts Covered" in line
    )
    assert "08" in line and "," not in line


def test_status_decimal_megabytes(tmp_path):
    with (tmp_path / "production.csv").open("wb") as stream:
        stream.truncate(1048576)
    assert "1.05 MB" in invoke("status", "-d", str(tmp_path)).output


@pytest.mark.parametrize(
    "api",
    [
        "42-123-12345-6",
        "42-123-12345-67-8",
        "42-123-1234５",
        "42-999-45678",
        "42-000-00000",
        "42-002-12345",
        "42-607-12345",
        "42-716-12345",
    ],
)
def test_invalid_api(api):
    result = invoke("validate-api", api)
    assert result.exit_code == 1
    assert "Invalid API Number" in result.output


@pytest.mark.parametrize("api", ["42-123-12345", "426001234567", "42-715-12345-67-89"])
def test_valid_api(api):
    assert invoke("validate-api", api).exit_code == 0


def test_status_recognizes_downloaded_well_district(tmp_path):
    (tmp_path / "texas_rrc_wellbore_d8_20250103.csv").touch()
    result = invoke("status", "-d", str(tmp_path))
    line = next(
        line for line in result.output.splitlines() if "Districts Covered" in line
    )
    assert "08" in line and "," not in line


def test_incomplete_district_set_fails(tmp_path, client):
    client.download_wellbore_data.side_effect = [
        tmp_path / "one.csv",
        TimeoutError("timeout"),
    ]
    result = invoke(
        "collect",
        "-o",
        str(tmp_path),
        "--types",
        "wells",
        "--districts",
        "01",
        "--districts",
        "08",
    )
    assert result.exit_code == 1
    assert "1 of 1 not completed" in result.output


@pytest.mark.parametrize("volume", ["oil_production\n08,invalid", "unknown\n08,100"])
def test_analyze_refuses_invalid_production(tmp_path, volume):
    (tmp_path / "production.csv").write_text(f"district,{volume}\n")
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 1
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("options", [[], ["--district", "08"]])
def test_conflicting_district_aliases_fail_before_filtering(tmp_path, options):
    (tmp_path / "production.csv").write_text(
        "district,district_name,oil_production\n08,01,100\n"
    )
    result = invoke(
        "analyze", "--data-path", str(tmp_path), "-o", str(tmp_path), *options
    )
    assert result.exit_code == 1
    assert "conflicting district" in result.output.lower()
    assert not list(tmp_path.glob("*.json"))


def test_district_aliases_keep_one_value_per_record(tmp_path):
    (tmp_path / "production.csv").write_text(
        "district,District Name,oil_production\n08,,100\n,08,200\n8,08,50\n"
    )
    result = invoke(
        "analyze", "--district", "08", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    (row,) = report["production"]["aggregated_data"]
    assert row["district"] == "08"
    assert row["oil_production"] == 350


@pytest.mark.parametrize(
    "duplicate", ["oil_production", " OIL_PRODUCTION ", "Oil-Production"]
)
def test_duplicate_production_headers_fail(tmp_path, duplicate):
    (tmp_path / "production.csv").write_text(
        f"district,oil_production,{duplicate}\n08,100,\n"
    )
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 1
    assert "duplicate" in result.output.lower()
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("district", ["", "99"])
def test_unclassified_production_is_json_null(tmp_path, district):
    (tmp_path / "production.csv").write_text(
        f"district,oil_production\n{district},100\n"
    )
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 0, result.output
    report = json.loads(
        next(tmp_path.glob("*.json")).read_text(), parse_constant=pytest.fail
    )
    (row,) = report["production"]["aggregated_data"]
    assert row["district"] is None
    assert row["oil_production"] == 100


def test_nonfinite_total_leaves_no_report(tmp_path):
    (tmp_path / "production.csv").write_text(
        "district,gas_production\n08,1e308\n08,1e308\n"
    )
    result = invoke("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert result.exit_code == 1
    assert not list(tmp_path.glob("*.json"))


def test_empty_district_cannot_select_all(tmp_path):
    (tmp_path / "production.csv").write_text(
        "district,oil_production\n08,100\n01,200\n"
    )
    result = invoke(
        "analyze", "--district", "", "--data-path", str(tmp_path), "-o", str(tmp_path)
    )
    assert result.exit_code == 1
    assert "Invalid district" in result.output
    assert not list(tmp_path.glob("*.json"))


def test_same_second_reports_survive(tmp_path, monkeypatch):
    clock = Mock()
    clock.now.return_value = datetime(2025, 1, 1)
    monkeypatch.setattr("worldenergydata.cli.commands.texas_rrc.datetime", clock)
    (tmp_path / "production.csv").write_text(
        "district,oil_production\n08,100\n01,200\n"
    )
    for district in ("08", "01"):
        result = invoke(
            "analyze",
            "--district",
            district,
            "--data-path",
            str(tmp_path),
            "-o",
            str(tmp_path),
        )
        assert result.exit_code == 0, result.output

    reports = list(tmp_path.glob("texas_rrc_analysis_*.json"))
    assert len(reports) == 2
    rows = [
        json.loads(path.read_text())["production"]["aggregated_data"][0]
        for path in reports
    ]
    assert {row["district"]: row["oil_production"] for row in rows} == {
        "08": 100,
        "01": 200,
    }


def test_report_name_collision_preserves_existing_file(tmp_path, monkeypatch):
    clock = Mock()
    clock.now.return_value = datetime(2025, 1, 1)
    monkeypatch.setattr("worldenergydata.cli.commands.texas_rrc.datetime", clock)
    monkeypatch.setattr(
        "worldenergydata.cli.commands.texas_rrc.uuid4",
        Mock(return_value=Mock(hex="abc")),
    )
    (tmp_path / "production.csv").write_text("district,oil_production\n08,100\n")
    args = ("analyze", "--data-path", str(tmp_path), "-o", str(tmp_path))
    assert invoke(*args).exit_code == 0
    (report,) = tmp_path.glob("*.json")
    before = report.read_bytes()
    (tmp_path / "production.csv").write_text("district,oil_production\n01,200\n")
    assert invoke(*args).exit_code == 1
    assert report.read_bytes() == before
