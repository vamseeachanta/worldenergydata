"""Offline BSEE CLI regressions with synthetic local files."""

import json
import re
import sys
from zipfile import ZipFile

import pandas as pd
import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands import bsee
from worldenergydata.common import data_resolver

runner = CliRunner()
DATA = "worldenergydata.bsee.data.bsee_data"
REPORT = "worldenergydata.bsee.reports.comprehensive.controller_enhanced"


@pytest.fixture
def module_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("WED_DATA_ROOT", str(tmp_path))
    data_resolver.get_data_root.cache_clear()
    root = tmp_path / "modules" / "bsee"
    root.mkdir(parents=True)
    yield root
    data_resolver.get_data_root.cache_clear()


@pytest.mark.parametrize(
    "kind,folder,columns", [("well", "apd", 2), ("production", "production_raw", 19)]
)
def test_refresh_converts_local_archive(module_dir, kind, folder, columns):
    source = module_dir / "zip" / folder
    source.mkdir(parents=True)
    row = ",".join(map(str, range(columns)))
    with ZipFile(source / "sample.zip", "w") as archive:
        archive.writestr("sample.txt", f"{row}\n{row}\n")
    result = runner.invoke(bsee.app, ["refresh", "--type", kind])
    assert result.exit_code == 0, result.output
    frame = pd.read_pickle(module_dir / "bin" / folder / "sample.bin")
    assert frame.shape == (1, columns)


@pytest.mark.parametrize(
    "kind,folder", [("well", "apd"), ("production", "production_raw")]
)
def test_refresh_without_archives_fails(module_dir, kind, folder):
    (module_dir / "zip" / folder).mkdir(parents=True)
    result = runner.invoke(bsee.app, ["refresh", "--type", kind])
    assert result.exit_code == 1, result.output
    assert "wrote no binary files" in result.output
    assert "completed successfully" not in result.output


API = 608114001200


def _well_tables(module_dir, monkeypatch):
    """Synthetic BSEE well binaries holding one well, API ``API``."""
    from worldenergydata.bsee.data.loaders.api import well

    binary = module_dir / "bin"
    monkeypatch.setattr(well, "_BSEE_BIN", str(binary))
    (binary / "apd").mkdir(parents=True)
    api = API

    def table(name, **columns):
        path = binary / (name + ".bin")
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns).to_pickle(path)

    table(
        "apiraw/mv_api_list_all",
        API_WELL_NUMBER=[api, api + 1],
        BOTM_FLD_NAME_CD=["A", "B"],
    )
    table(
        "deepqual/mv_deep_water_field_leases",
        FIELD_NAME_CODE=["A"],
        FLD_NICK_NAME=["Jack"],
    )
    table(
        "Well_APD_Default/wells",
        **{"API Well Number": [api], "Water Depth (feet)": [100]},
    )
    table(
        "borehole/mv_boreholes_all",
        API_WELL_NUMBER=[api],
        BOREHOLE_STAT_CD=["DRL"],
        BOTM_BLOCK_NUMBER=[759],
        BOTM_LEASE_NUMBER=["G12345"],
        WELL_NAME_SUFFIX=["A"],
        BH_TOTAL_MD=[200],
        WELL_SPUD_DATE=["2020-01-01"],
        TOTAL_DEPTH_DATE=["2020-01-03"],
    )
    table(
        "ewellapd/mv_apd_main",
        API_WELL_NUMBER=[api],
        WELL_NM_ST_SFIX=[0],
        WELL_NM_BP_SFIX=[0],
        WELL_NAME=["Test"],
    )
    table(
        "eor/mv_eor_mainquery",
        API_WELL_NUMBER=[api],
        SN_EOR=[1],
        SUBSEA_TREE_HEIGHT_AML=[1],
    )
    table(
        "war/mv_war_main",
        API_WELL_NUMBER=[api],
        SN_WAR=[1],
        WAR_START_DT=["2020-01-01"],
        WAR_END_DT=["2020-01-03"],
        RIG_NAME=["Test"],
        WELL_ACTIVITY_CD=["DRL"],
    )
    table("war/mv_war_main_prop", SN_WAR=[1], DRILL_FLUID_WGT=[1])
    table("dsptsdelimit/dsptsdelimit", API_WELL_NUMBER=[api + 1])

    return binary, table


@pytest.mark.parametrize(
    "command,selector",
    [
        ("analyze", ["--field", "Jack"]),
        ("data", ["--api", "608114001200"]),
        ("data", ["--block", "759", "--lease", "OCS-G-12345"]),
    ],
)
def test_query_selects_requested_well(
    module_dir, monkeypatch, tmp_path, command, selector
):
    _well_tables(module_dir, monkeypatch)
    api = API

    if command == "analyze":
        result = runner.invoke(bsee.app, [command, *selector, "-o", str(tmp_path)])
        assert result.exit_code == 0, result.output
        assert pd.read_csv(tmp_path / "well_summ_bsee.csv")["API12"].tolist() == [api]
    else:
        output = tmp_path / "summary.json"
        result = runner.invoke(bsee.app, [command, *selector, "-o", str(output)])
        assert result.exit_code == 0, result.output
        assert json.loads(output.read_text())["well_data_count"] == 1


PRODUCTION_COLUMNS = [
    "LEASE_NUMBER",
    "COMPLETION_NAME",
    "PRODUCTION_DATE",
    "DAYS_ON_PROD",
    "PRODUCT_CODE",
    "MON_O_PROD_VOL",
    "MON_G_PROD_VOL",
    "MON_WTR_PROD_VOL",
    "API_WELL_NUMBER",
    "WELL_STAT_CD",
    "AREA_CODE_BLOCK_NUM",
    "OPERATOR_NUM",
    "SORT_NAME",
    "BOEM_FIELD",
    "INJECTION_VOLUME",
    "PROD_INTERVAL_CD",
    "FIRST_PROD_DATE",
    "UNIT_AGT_NUMBER",
    "UNIT_ALOC_SUFFIX",
]


@pytest.mark.parametrize("kind,expected", [("production", 2), ("well", None)])
def test_data_production_counts_returned_records(
    module_dir, monkeypatch, tmp_path, kind, expected
):
    binary, _ = _well_tables(module_dir, monkeypatch)
    rows = {column: [0, 0, 0] for column in PRODUCTION_COLUMNS}
    rows["PRODUCTION_DATE"] = [202001, 202002, 202001]
    rows["API_WELL_NUMBER"] = [API, API, API + 1]
    (binary / "production_raw").mkdir()
    pd.DataFrame(rows).to_pickle(binary / "production_raw" / "2020.bin")
    output = tmp_path / "q.json"
    result = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", kind, "-o", str(output)]
    )
    assert result.exit_code == 0, result.output
    saved = json.loads(output.read_text())
    assert saved["well_data_count"] == 1
    # Two of the three rows belong to the requested well.
    assert saved.get("production_data_count") == expected
    assert ("Production Data" in result.output) == (kind == "production")
    assert "Data retrieval completed" in result.output


def test_report_controller_error_fails(tmp_path, monkeypatch):
    from worldenergydata.bsee.reports.comprehensive.controller_enhanced import (
        ReportController,
    )

    monkeypatch.setattr(
        ReportController,
        "generate_report",
        lambda *args: {"status": "error", "error": "no aggregator"},
    )
    result = runner.invoke(bsee.app, ["report", "--id", "Jack", "-o", str(tmp_path)])
    assert result.exit_code == 1
    assert "no aggregator" in result.output
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "module,args",
    [(REPORT, ["report", "--id", "Jack"]), (DATA, ["data", "--api", "608114001200"])],
)
def test_missing_module_fails(monkeypatch, tmp_path, module, args):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, module, None)
    result = runner.invoke(bsee.app, args)
    assert result.exit_code == 1
    assert "Could not import" in result.output


def test_stats_counts_only_bsee(module_dir, tmp_path):
    war = module_dir / "bin" / "war"
    war.mkdir(parents=True)
    (war / "one.bin").write_bytes(bytes(1_048_576))
    other = tmp_path / "raw" / "eia"
    other.mkdir(parents=True)
    (other / "other.bin").write_bytes(bytes(2_000_000))
    result = runner.invoke(bsee.app, ["stats"])
    assert result.exit_code == 0
    assert re.search(r"Data Files.*?\b1\b", result.output)
    assert "1.05 MB" in result.output


@pytest.mark.parametrize("available", [True, False])
def test_stats_decimal_mb_without_import_dependency(module_dir, monkeypatch, available):
    (module_dir / "one.bin").write_bytes(bytes(1_000_000))
    if not available:
        monkeypatch.setitem(sys.modules, DATA, None)
    result = runner.invoke(bsee.app, ["stats"])
    assert result.exit_code == 0
    assert re.search(r"Data Files.*?\b1\b", result.output)
    assert "1.00 MB" in result.output
    assert ("Not loaded" in result.output) == (not available)


def test_stats_reports_unresolved_override(tmp_path, monkeypatch):
    project = tmp_path / "project"
    default = project / "data" / "modules" / "bsee"
    default.mkdir(parents=True)
    (default / "one.bin").write_bytes(bytes(1_048_576))
    monkeypatch.setattr(data_resolver, "_get_project_root", lambda: project)
    monkeypatch.setenv("WED_DATA_ROOT", str(tmp_path / "missing"))
    data_resolver.get_data_root.cache_clear()
    try:
        result = runner.invoke(bsee.app, ["stats"])
    finally:
        data_resolver.get_data_root.cache_clear()
    assert result.exit_code == 1, result.output
    assert "WED_DATA_ROOT" in result.output
    assert "1.05 MB" not in result.output


def test_stats_without_any_data_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(data_resolver, "_get_project_root", lambda: tmp_path)
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)
    data_resolver.get_data_root.cache_clear()
    try:
        result = runner.invoke(bsee.app, ["stats"])
    finally:
        data_resolver.get_data_root.cache_clear()
    assert result.exit_code == 0, result.output
    assert "No data files found" in result.output
