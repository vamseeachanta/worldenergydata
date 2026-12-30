"""Offline BSEE CLI regressions with synthetic local files."""

import json
import re
import sys
from datetime import datetime, timedelta
from zipfile import ZipFile

import numpy as np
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
    text = f"API_WELL_NUMBER,WELL_NAME\n{API},A\n"
    if kind == "production":
        text = _production([API]).to_csv(index=False)
    with ZipFile(source / "sample.zip", "w") as archive:
        archive.writestr("sample.txt", text)
    result = runner.invoke(bsee.app, ["refresh", "--type", kind])
    assert result.exit_code == 0, result.output
    frame = pd.read_pickle(module_dir / "bin" / folder / "sample.bin")
    assert frame.shape == (1, columns)
    if kind == "production":
        assert str(frame.iloc[0]["API_WELL_NUMBER"]) == str(API)


@pytest.mark.parametrize(
    "kind,folder,empty_member",
    [
        ("well", "apd", False),
        ("production", "production_raw", False),
        ("well", "apd", True),
    ],
)
def test_refresh_without_output_fails(module_dir, kind, folder, empty_member):
    source = module_dir / "zip" / folder
    source.mkdir(parents=True)
    if empty_member:
        with ZipFile(source / "sample.zip", "w") as archive:
            archive.writestr("sample.txt", b"")
    result = runner.invoke(bsee.app, ["refresh", "--type", kind])
    assert result.exit_code == 1, result.output
    assert not list((module_dir / "bin").rglob("*.bin"))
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


def test_analysis_does_not_reuse_previous_well(module_dir, monkeypatch, tmp_path):
    _, table = _well_tables(module_dir, monkeypatch)
    output = tmp_path / "results"
    output.mkdir()
    mode = output.stat().st_mode
    args = ["analyze", "--api", str(API), "-o", str(output)]
    first = runner.invoke(bsee.app, args)
    assert first.exit_code == 0, first.output
    summary = output / "well_summ_bsee.csv"
    assert pd.read_csv(summary)["Water Depth (feet)"].tolist() == [100]
    previous = summary.read_bytes()

    table(
        "Well_APD_Default/wells",
        **{"API Well Number": [API + 1], "Water Depth (feet)": [200]},
    )
    second = runner.invoke(bsee.app, args)
    assert second.exit_code == 1, second.output
    assert "completed successfully" not in second.output
    assert summary.read_bytes() == previous
    assert output.stat().st_mode == mode


def test_drilling_timeline_omits_unrequested_production(
    module_dir, monkeypatch, tmp_path
):
    binary, _ = _well_tables(module_dir, monkeypatch)
    for path in binary.rglob("*.bin"):
        frame = pd.read_pickle(path)
        if "API_WELL_NUMBER" in frame and API in frame["API_WELL_NUMBER"].values:
            other = frame.loc[frame["API_WELL_NUMBER"] == API].replace(
                {API: API + 100, "2020-01-01": "2020-06-01", "2020-01-03": "2020-06-03"}
            )
        elif "API Well Number" in frame:
            other = frame.replace({API: API + 100})
        else:
            continue
        pd.concat([frame, other], ignore_index=True).to_pickle(path)

    folder = binary / "production_raw"
    folder.mkdir()
    _production([API] * 3).assign(
        PRODUCTION_DATE=[202005, 202006, 202007],
        DAYS_ON_PROD=[31, 30, 31],
        MON_O_PROD_VOL=[3100, 3000, 3100],
    ).to_pickle(folder / "ogora2020delimit.bin")
    query = tmp_path / "block.json"
    result = runner.invoke(
        bsee.app, ["data", "--block", "759", "--type", "production", "-o", str(query)]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(query.read_text())["production_data_count"] == 3
    output = tmp_path / "analysis"
    result = runner.invoke(bsee.app, ["analyze", "--block", "759", "-o", str(output)])
    assert result.exit_code == 0, result.output
    timeline = pd.read_csv(output / "well_timeline_bsee.csv")
    assert {"2020-06-01", "2020-06-03"} <= set(timeline["date_time"])
    chart = (output / "Plot/well_timeline_bsee.html").read_text()
    assert "Wells Spudded" in chart
    assert "PRODUCING_CURRENTLY_COUNT" not in timeline
    assert "Currently Producing" not in chart


@pytest.mark.parametrize("flag", [pd.NA, np.bool_(False), np.int32(1)])
def test_analysis_requires_boolean_verbose(module_dir, monkeypatch, tmp_path, flag):
    _well_tables(module_dir, monkeypatch)
    with pytest.raises(bsee.typer.Exit) as error:
        bsee.analyze(
            api=str(API),
            block=None,
            field=None,
            lease=None,
            output=tmp_path,
            verbose=flag,
        )
    assert error.value.exit_code == 1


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


def _production(apis):
    frame = pd.DataFrame(0, index=range(len(apis)), columns=PRODUCTION_COLUMNS)
    frame["PRODUCTION_DATE"] = np.arange(202001, 202001 + len(apis), dtype=np.int32)
    frame["API_WELL_NUMBER"] = apis
    return frame


MEASURES = [
    "DAYS_ON_PROD",
    "MON_O_PROD_VOL",
    "MON_G_PROD_VOL",
    "MON_WTR_PROD_VOL",
    "INJECTION_VOLUME",
]


@pytest.mark.parametrize("route", ["local", "registry"])
def test_refreshed_production_rate(module_dir, tmp_path, route):
    from scripts.refresh_bsee_all import BSEERefreshOrchestrator
    from worldenergydata.bsee.analysis.production_api12 import ProductionAPI12Analysis
    from worldenergydata.bsee.data.production.production_data_sources import (
        ProductionDataFromSources,
    )
    from worldenergydata.bsee.data.refresh.url_registry import get_specs_for_dir

    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    path = source / "ogora1996delimit.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "ogora1996delimit.txt",
            "G12345,A,199601,31,O,3100,0,0,608114001200,08,MC759,00001,ABC,MC759,0,S01,,,\n",
        )
    if route == "local":
        result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
        assert result.exit_code == 0, result.output
    else:
        spec = get_specs_for_dir("historical_production_yearly")[0]
        refresh = BSEERefreshOrchestrator(tmp_path)
        refresh.bin_root = module_dir / "bin"
        status = refresh._process_zip_to_bins(path.read_bytes(), spec)
        assert status.status == "success", status.error

    cfg = bsee._query_config(
        tmp_path, api=str(API), block=None, lease=None, production=True
    )
    cfg, groups = ProductionDataFromSources().get_data(cfg)
    _, analysis = ProductionAPI12Analysis().analyze_data_for_api12(
        cfg, API, groups[0][API]
    )
    assert analysis["api12_df"]["O_PROD_RATE_BOPD"].tolist() == [100]
    stored = pd.read_pickle(next((module_dir / "bin").rglob("*.bin")))
    assert all(pd.api.types.is_numeric_dtype(stored[col]) for col in MEASURES)
    assert stored.loc[
        0, ["API_WELL_NUMBER", "WELL_STAT_CD", "OPERATOR_NUM"]
    ].tolist() == [str(API), "08", "00001"]


def test_headerless_production_round_trip(module_dir, monkeypatch, tmp_path):
    binary, _ = _well_tables(module_dir, monkeypatch)
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    with ZipFile(source / "ogora2020delimit.zip", "w") as archive:
        archive.writestr(
            "ogora2020delimit.txt",
            _production([API] * 12).to_csv(index=False, header=False),
        )
    refresh = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert refresh.exit_code == 0, refresh.output
    frame = pd.read_pickle(binary / "production_raw/ogora2020delimit.bin")
    assert frame["PRODUCTION_DATE"].astype(int).tolist() == list(range(202001, 202013))
    output = tmp_path / "q.json"
    result = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production", "-o", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(output.read_text())["production_data_count"] == 12


@pytest.mark.parametrize(
    "bad", ["header", "width", "month", "api", "truncated", *MEASURES]
)
def test_invalid_archive_preserves_cache(module_dir, bad):
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    target = module_dir / "bin/production_raw/2020.bin"
    target.parent.mkdir(parents=True)
    _production([API]).to_pickle(target)
    original = target.read_bytes()
    frame = _production([API, API])
    if bad == "header":
        frame = frame.iloc[:0]
    if bad == "width":
        frame = frame.iloc[:, :-1]
    if bad == "month":
        frame.loc[1, "PRODUCTION_DATE"] = 202013
    if bad == "api":
        frame["API_WELL_NUMBER"] = None
    if bad in MEASURES:
        frame[bad] = "invalid"
    text = frame.to_csv(index=False)
    if bad == "truncated":
        text = text.rstrip().rsplit(",", 1)[0]
    with ZipFile(source / "2020.zip", "w") as archive:
        archive.writestr("2020.txt", text)
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 1, result.output
    assert target.read_bytes() == original


@pytest.mark.parametrize("layout", ["yearly", "positional", "strings", "mixed"])
def test_production_well_cache(module_dir, monkeypatch, tmp_path, layout):
    binary, table = _well_tables(module_dir, monkeypatch)
    frame = _production([API, API, API + 1])
    folder = binary / "production_raw"
    if layout in ("yearly", "positional"):
        table("production_raw/mv_productiondata", LEASE_NUMBER=["G12345"])
        folder = binary / "historical_production_yearly"
        if layout == "positional":
            frame.columns = range(len(PRODUCTION_COLUMNS))
    else:
        frame["API_WELL_NUMBER"] = [
            np.int64(API) if layout == "mixed" else str(API),
            str(API),
            str(API + 1),
        ]
    folder.mkdir()
    frame.to_pickle(folder / "ogora2020delimit.bin")
    output = tmp_path / "q.json"
    result = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production", "-o", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(output.read_text())["production_data_count"] == 2


INVALID = [
    True,
    np.bool_(True),
    np.ma.masked,
    np.nan,
    None,
    np.timedelta64(759, "D"),
    np.datetime64("2020-01-01"),
    datetime(2020, 1, 1),
    timedelta(days=759),
    complex(API),
    "invalid",
]


def test_producing_count_requires_dated_tables():
    from worldenergydata.bsee.analysis.well_api12 import WellAPI12

    count = WellAPI12().add_currently_producing_count
    events = pd.DataFrame({"date_time": pd.to_datetime(["2020-06-01", "2020-06-03"])})
    wells = pd.DataFrame(
        {
            "START_PRODUCTION_DATE": ["2020-05-31", ""],
            "LAST_PRODUCTION_DATE": ["2020-07-31", ""],
        }
    )
    assert count(events.copy(), wells)["PRODUCING_CURRENTLY_COUNT"].tolist() == [1, 1]
    for bad in INVALID:
        with pytest.raises(TypeError):
            count(bad, wells)
        with pytest.raises(TypeError):
            count(events.copy(), bad)
        for column in wells:
            invalid = wells.copy()
            invalid[column] = pd.Series([bad, bad], dtype=object)
            with pytest.raises(ValueError, match=column):
                count(events.copy(), invalid)


def test_cached_int32_days_and_text_volume(tmp_path):
    from worldenergydata.bsee.data.ogor import read_ogor_records

    path = tmp_path / "2020.bin"
    frame = _production([API])
    frame["DAYS_ON_PROD"] = np.int32(31)
    frame["MON_O_PROD_VOL"] = "3100"
    frame.to_pickle(path)
    result = read_ogor_records(path)
    assert result.loc[0, "DAYS_ON_PROD"] == 31
    assert result.loc[0, "MON_O_PROD_VOL"] == 3100


@pytest.mark.parametrize("bad", [*INVALID, np.inf, "", "1,200", np.datetime64("1996")])
def test_invalid_production_measure_is_refused(tmp_path, bad):
    from worldenergydata.bsee.data.ogor import read_ogor_records

    path = tmp_path / "2020.bin"
    frame = _production([API])
    frame["MON_O_PROD_VOL"] = pd.Series([bad], dtype=object)
    frame.to_pickle(path)
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        read_ogor_records(path)


@pytest.mark.parametrize("bad", [*INVALID, "wrong-column", "empty"])
def test_invalid_production_binary_is_not_zero(module_dir, monkeypatch, bad):
    binary, _ = _well_tables(module_dir, monkeypatch)
    frame = _production(pd.Series([bad], dtype=object))
    if str(bad) == "wrong-column":
        frame = _production([API]).rename(columns={"API_WELL_NUMBER": "OTHER"})
    if str(bad) == "empty":
        frame = frame.iloc[:0]
    (binary / "production_raw").mkdir()
    frame.to_pickle(binary / "production_raw/2020.bin")
    result = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production"]
    )
    assert result.exit_code == 1, result.output
    assert "OGOR-A" in result.output


def test_missing_neighbor_does_not_hide_integral_block(
    module_dir, monkeypatch, tmp_path
):
    binary, _ = _well_tables(module_dir, monkeypatch)
    path = binary / "borehole/mv_boreholes_all.bin"
    wells = pd.read_pickle(path)
    wells.loc[1, "API_WELL_NUMBER"] = API + 1
    wells.to_pickle(path)
    output = tmp_path / "q.json"
    result = runner.invoke(bsee.app, ["data", "--block", "759", "-o", str(output)])
    assert result.exit_code == 0, result.output
    assert json.loads(output.read_text())["well_data_count"] == 1


@pytest.mark.parametrize("bad", INVALID)
def test_invalid_requested_production_api(tmp_path, bad):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    _production([API]).to_pickle(tmp_path / "2020.bin")
    cfg = {"parameters": {"filepath": {"production": {"bin": str(tmp_path)}}}}
    with pytest.raises(ValueError, match="API"):
        GetProdDataFromZip().get_data_by_api12_array(cfg, [bad])


@pytest.mark.parametrize("value", [*INVALID, "759.1"])
def test_block_ignores_invalid_values(module_dir, monkeypatch, tmp_path, value):
    _, table = _well_tables(module_dir, monkeypatch)
    table(
        "borehole/mv_boreholes_all",
        BOTM_BLOCK_NUMBER=pd.Series([np.int32(759), value], dtype=object),
        API_WELL_NUMBER=[API, API + 1],
    )
    cfg = bsee._query_config(tmp_path, block="759", api=None, lease=None)
    assert cfg["data"]["groups"][0]["api12"] == [API]
    table("borehole/mv_boreholes_all", BOTM_BLOCK_NUMBER=[value], API_WELL_NUMBER=[API])
    with pytest.raises(ValueError, match="No matching"):
        bsee._query_config(tmp_path, block="759", api=None, lease=None)


def test_production_query_preserves_leading_zero(module_dir, tmp_path):
    api = "012345678901"
    cfg = bsee._query_config(tmp_path, api=api, block=None, lease=None, production=True)
    assert cfg["data"]["groups"][0]["api12"] == [api]


@pytest.mark.parametrize("bad", INVALID)
def test_bad_production_month_is_refused(tmp_path, bad):
    from worldenergydata.bsee.data.ogor import read_ogor_records

    frame = _production([API])
    frame["PRODUCTION_DATE"] = pd.Series([bad], dtype=object)
    path = tmp_path / "invalid.bin"
    frame.to_pickle(path)
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        read_ogor_records(path)


def test_refresh_validates_batch_before_replacing_yearly_cache(module_dir, monkeypatch):
    from worldenergydata.lower_tertiary import ops_timeline

    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    target = module_dir / "bin/historical_production_yearly/ogora2020delimit.bin"
    target.parent.mkdir(parents=True)
    next_year = target.with_name("ogora2021delimit.bin")
    january = _production([API]).assign(MON_O_PROD_VOL=np.int32(3100))
    january.to_pickle(target)
    later = january.assign(PRODUCTION_DATE=np.int32(202101), MON_O_PROD_VOL=6200)
    later.to_pickle(next_year)
    original = target.read_bytes(), next_year.read_bytes()
    with ZipFile(source / "ogora2020delimit.zip", "w") as archive:
        archive.writestr("part1.csv", _production([API + 1]).to_csv(index=False))
        archive.writestr("part2.csv", _production([API + 2]).to_csv(index=False))
    for invalid in [later.iloc[:0], january, pd.concat([later, january])]:
        with ZipFile(source / "ogora2021delimit.zip", "w") as archive:
            archive.writestr("part.csv", invalid.to_csv(index=False))
        result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
        assert result.exit_code == 1, result.output
        assert (target.read_bytes(), next_year.read_bytes()) == original

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: target.parent)
    history = ops_timeline._load_ogor_from_bin_uncached(2020, 2021)
    assert history["PRODUCTION_DATE"].tolist() == [202001, 202101]
    assert history["MON_O_PROD_VOL"].sum() == 9300
    with ZipFile(source / "ogora2021delimit.zip", "w") as archive:
        archive.writestr("part.csv", later.to_csv(index=False))
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 0, result.output
    assert pd.read_pickle(target)["API_WELL_NUMBER"].tolist() == [
        str(API + 1),
        str(API + 2),
    ]


@pytest.mark.parametrize("oil", [3100, 6200])
def test_partial_refresh_of_legacy_production(module_dir, monkeypatch, tmp_path, oil):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    binary, _ = _well_tables(module_dir, monkeypatch)
    folder = binary / "production_raw"
    folder.mkdir()
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    rolling = source / "ogoradelimit.zip"
    row = (
        "G12345,A,199601,31,O,3100,0,0,608114001200,12,MC759,12345,ABC,MC759,0,S01,,,\n"
    )
    csv = ",".join(PRODUCTION_COLUMNS) + "\n" + row
    with ZipFile(rolling, "w") as archive:
        archive.writestr("part.csv", csv)

    # Use the same ZipFilestoDf conversion and pickle layout as the old writer.
    loader = GetProdDataFromZip()
    legacy = loader._load_dataframe_from_zip(rolling, PRODUCTION_COLUMNS)
    assert legacy.iloc[0, -3:].isna().all()
    annual_bin = folder / "ogora1996delimit.bin"
    rolling_bin = folder / "ogoradelimit.bin"
    legacy.to_pickle(annual_bin)
    legacy.to_pickle(rolling_bin)
    original = annual_bin.read_bytes(), rolling_bin.read_bytes()
    with ZipFile(rolling, "w") as archive:
        archive.writestr("part.csv", csv.replace("3100", str(oil)))

    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    if oil == 6200:
        assert result.exit_code == 1, result.output
        assert "MON_O_PROD_VOL" in result.output
        assert (annual_bin.read_bytes(), rolling_bin.read_bytes()) == original
    else:
        assert result.exit_code == 0, result.output
        assert pd.read_pickle(rolling_bin).loc[0, "UNIT_AGT_NUMBER"] == ""
    cfg = {"parameters": {"filepath": {"production": {"bin": folder}}}}
    rows = loader.get_data_by_api12_array(cfg, [API])[API]
    assert rows["MON_O_PROD_VOL"].tolist() == [3100]
    output = tmp_path / "query.json"
    query = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production", "-o", str(output)]
    )
    assert query.exit_code == 0, query.output
    assert json.loads(output.read_text())["production_data_count"] == 1


@pytest.mark.parametrize("oil", [3100, 6200])
@pytest.mark.parametrize("incoming", ["ogoradelimit", "ogora1996delimit"])
def test_partial_refresh_refuses_lost_padding(module_dir, incoming, oil):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    source = module_dir / "zip/production_raw"
    folder = module_dir / "bin/production_raw"
    source.mkdir(parents=True)
    folder.mkdir(parents=True)
    stems = ["ogora1996delimit", "ogoradelimit"]
    header = ",".join(PRODUCTION_COLUMNS) + "\n"
    row = "G12345,004,199601,31,O,3100,0,0,608114001200,12,MC759,12345,ABC,MC759,0,S01,,,\n"
    archive_path = source / f"{incoming}.zip"
    with ZipFile(archive_path, "w") as archive:
        archive.writestr("part.csv", header + row)

    # Main's ZipFilestoDf conversion infers the completion as an integer.
    loader = GetProdDataFromZip()
    legacy = loader._load_dataframe_from_zip(archive_path, PRODUCTION_COLUMNS)
    assert legacy.loc[0, "COMPLETION_NAME"] == 4
    paths = [folder / f"{stem}.bin" for stem in stems]
    for path in paths:
        legacy.to_pickle(path)
    original = [path.read_bytes() for path in paths]
    cfg = {"parameters": {"filepath": {"production": {"bin": folder}}}}
    assert loader.get_data_by_api12_array(cfg, [API])[API][
        "MON_O_PROD_VOL"
    ].tolist() == [3100]

    updated = row.replace("3100", str(oil))
    with ZipFile(archive_path, "w") as archive:
        archive.writestr("part.csv", header + updated)
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 1, result.output
    assert "rebuild" in result.output.lower()
    assert [path.read_bytes() for path in paths] == original
    assert loader.get_data_by_api12_array(cfg, [API])[API][
        "MON_O_PROD_VOL"
    ].tolist() == [3100]

    # With both original spellings available, only exact copies collapse.
    for stem in stems:
        with ZipFile(source / f"{stem}.zip", "w") as archive:
            archive.writestr("part.csv", header + updated + row.replace("004,", "4,"))
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 0, result.output
    rows = loader.get_data_by_api12_array(cfg, [API])[API]
    assert rows["COMPLETION_NAME"].tolist() == ["004", "4"]
    assert rows["MON_O_PROD_VOL"].tolist() == [oil, 3100]


@pytest.mark.parametrize(
    "column",
    [
        "LEASE_NUMBER",
        "COMPLETION_NAME",
        "PROD_INTERVAL_CD",
        "UNIT_AGT_NUMBER",
        "UNIT_ALOC_SUFFIX",
        "PRODUCT_CODE",
    ],
)
def test_query_refuses_ambiguous_legacy_key(tmp_path, column):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    frame = _production([API])
    frame[column] = np.int32(4)
    frame.to_pickle(tmp_path / "annual.bin")
    frame[column] = "004"
    frame.to_pickle(tmp_path / "rolling.bin")
    cfg = {"parameters": {"filepath": {"production": {"bin": tmp_path}}}}
    with pytest.raises(ValueError, match="(?i)rebuild"):
        GetProdDataFromZip().get_data_by_api12_array(cfg, [np.int64(API)])


def test_legacy_codes_preserve_distinct_text():
    from worldenergydata.bsee.data.ogor import read_ogor_records

    frame = _production([API] * 4)
    frame["UNIT_ALOC_SUFFIX"] = [np.int32(7), 7.0, "07", "A.0"]
    frame["FIRST_PROD_DATE"] = [19960101.0, np.nan, np.nan, np.nan]
    frame["UNIT_AGT_NUMBER"] = np.nan
    result = read_ogor_records(frame)
    assert result["UNIT_ALOC_SUFFIX"].tolist() == ["7", "7", "07", "A.0"]
    assert result["FIRST_PROD_DATE"].tolist() == ["19960101", "", "", ""]
    assert result["UNIT_AGT_NUMBER"].tolist() == [""] * 4


@pytest.mark.parametrize("bad", [*INVALID[:-1], np.inf, 1.5])
def test_invalid_cached_identifier(bad):
    from worldenergydata.bsee.data.ogor import read_ogor_records

    frame = _production([API])
    frame["LEASE_NUMBER"] = pd.Series([bad], dtype=object)
    with pytest.raises(ValueError, match="LEASE_NUMBER"):
        read_ogor_records(frame)


@pytest.mark.parametrize("incoming", ["ogora1996delimit", "ogoradelimit"])
def test_refresh_checks_retained_production_before_replacement(
    module_dir, monkeypatch, tmp_path, incoming
):
    from worldenergydata.bsee.data.ogor import read_ogor_records

    binary, table = _well_tables(module_dir, monkeypatch)
    table("production_raw/mv_productiondata", LEASE_NUMBER=["G12345"])
    folder = binary / "production_raw"
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    row = (
        "G12345,A,199601,31,O,3100,0,0,608114001200,08,MC759,00001,ABC,MC759,0,S01,,,\n"
    )
    annual = folder / "ogora1996delimit.bin"
    rolling = folder / "ogoradelimit.bin"
    previous = read_ogor_records(row.encode())
    previous.to_pickle(annual)
    # Retained and incoming tables must compare as they do in a well query.
    previous["API_WELL_NUMBER"] = np.int64(API)
    previous["PRODUCTION_DATE"] = np.int32(199601)
    previous["MON_O_PROD_VOL"] = "3100"
    previous.to_pickle(rolling)
    original = annual.read_bytes(), rolling.read_bytes()
    corrected = row.replace("3100", "6200")
    with ZipFile(source / f"{incoming}.zip", "w") as archive:
        archive.writestr("part.csv", corrected)
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 1, result.output
    assert "duplicate production key" in result.output
    assert (annual.read_bytes(), rolling.read_bytes()) == original
    output = tmp_path / "query.json"
    query = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production", "-o", str(output)]
    )
    assert query.exit_code == 0, query.output
    assert json.loads(output.read_text())["production_data_count"] == 1

    # A coordinated correction supersedes both old versions. The rolling
    # archive can also include a month from the next year.
    with ZipFile(source / "ogora1996delimit.zip", "w") as archive:
        archive.writestr("part.csv", corrected)
    with ZipFile(source / "ogoradelimit.zip", "w") as archive:
        archive.writestr("part.csv", corrected + row.replace("199601", "199701"))
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 0, result.output
    assert pd.read_pickle(annual)["MON_O_PROD_VOL"].tolist() == [6200]
    assert pd.read_pickle(rolling)["PRODUCTION_DATE"].tolist() == [199601, 199701]


@pytest.mark.parametrize("bad", [*INVALID, "missing", "conflict"])
def test_refresh_refuses_invalid_retained_binary(module_dir, bad):
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    folder = module_dir / "bin/production_raw"
    folder.mkdir(parents=True)
    frame = _production([API])
    if str(bad) == "missing":
        frame = frame.drop(columns="PRODUCTION_DATE")
    elif str(bad) == "conflict":
        frame = pd.concat([frame, frame.assign(MON_O_PROD_VOL=3100)])
    else:
        frame["PRODUCTION_DATE"] = pd.Series([bad], dtype=object)
    frame.to_pickle(folder / "ogoradelimit.bin")
    with ZipFile(source / "ogora2021delimit.zip", "w") as archive:
        later = _production([API]).assign(PRODUCTION_DATE=np.int32(202101))
        archive.writestr("part.csv", later.to_csv(index=False))
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 1, result.output
    assert "OGOR-A" in result.output
    assert not (folder / "ogora2021delimit.bin").exists()


def test_mixed_api_duplicates_across_years(tmp_path):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    _production([API]).to_pickle(tmp_path / "a.bin")
    _production([str(API)]).to_pickle(tmp_path / "b.bin")
    cfg = {"parameters": {"filepath": {"production": {"bin": str(tmp_path)}}}}
    result = GetProdDataFromZip().get_data_by_api12_array(cfg, [np.int64(API)])
    assert len(result[API]) == 1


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


@pytest.mark.parametrize("route", ["local", "registry"])
@pytest.mark.parametrize("reader", ["timeline", "latest"])
def test_refreshed_year_reaches_lower_tertiary(
    module_dir, monkeypatch, tmp_path, route, reader
):
    """Six pairs (101 + 112 through 106 + 107) give 6 × 213 = 1,278."""
    from scripts.refresh_bsee_all import BSEERefreshOrchestrator
    from worldenergydata.bsee.data.refresh.url_registry import get_specs_for_dir
    from worldenergydata.lower_tertiary import ops_timeline

    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    path = source / "ogora1996delimit.zip"
    frame = _production([API] * 12)
    frame["PRODUCTION_DATE"] = np.arange(199601, 199613, dtype=np.int32)
    frame["MON_O_PROD_VOL"] = np.arange(101, 113, dtype=np.int32)
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "ogora1996delimit.txt", frame.to_csv(index=False, header=False)
        )
    if route == "local":
        result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
        assert result.exit_code == 0, result.output
        folder = module_dir / "bin/production_raw"
    else:
        spec = get_specs_for_dir("historical_production_yearly")[0]
        refresh = BSEERefreshOrchestrator(tmp_path)
        refresh.bin_root = module_dir / "bin"
        status = refresh._process_zip_to_bins(path.read_bytes(), spec)
        assert status.status == "success", status.error
        folder = module_dir / "bin/historical_production_yearly"

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: folder)
    if reader == "latest":
        assert ops_timeline.detect_latest_ogor_month() == pd.Timestamp("1996-12-01")
    else:
        cached = ops_timeline._load_ogor_from_bin_cached
        cached.cache_clear()
        try:
            result = ops_timeline.load_ogor_from_bin(np.int32(1996), np.int32(1996))
            assert result.MON_O_PROD_VOL.tolist() == list(range(101, 113))
            assert result.MON_O_PROD_VOL.sum() == 1278
        finally:
            cached.cache_clear()


@pytest.mark.parametrize("split", ["same-member", "members", "archives"])
def test_conflicting_production_refresh_preserves_cache(
    module_dir, monkeypatch, tmp_path, split
):
    binary, _ = _well_tables(module_dir, monkeypatch)
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    target = binary / "production_raw/ogora1996delimit.bin"
    target.parent.mkdir()
    previous = _production([API])
    previous["PRODUCTION_DATE"] = np.int32(199601)
    previous.to_pickle(target)
    original = target.read_bytes()
    first = (
        "G12345,A,199601,31,O,3100,0,0,608114001200,08,MC759,00001,ABC,MC759,0,S01,,,\n"
    )
    second = first.replace("3100", "6200")
    with ZipFile(source / "ogora1996delimit.zip", "w") as archive:
        archive.writestr("a.txt", first + second if split == "same-member" else first)
        if split == "members":
            archive.writestr("b.txt", second)
    if split == "archives":
        with ZipFile(source / "ogoradelimit.zip", "w") as archive:
            archive.writestr("more.txt", second)

    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 1, result.output
    assert "duplicate production key" in result.output
    assert target.read_bytes() == original
    assert list(target.parent.glob("*.bin")) == [target]
    output = tmp_path / "query.json"
    query = runner.invoke(
        bsee.app, ["data", "--api", str(API), "--type", "production", "-o", str(output)]
    )
    assert query.exit_code == 0, query.output
    assert json.loads(output.read_text())["production_data_count"] == 1


def test_refresh_stores_exact_copies_once(module_dir):
    source = module_dir / "zip/production_raw"
    source.mkdir(parents=True)
    row = _production([API]).to_csv(index=False, header=False)
    with ZipFile(source / "ogora2020delimit.zip", "w") as archive:
        archive.writestr("rows.txt", row + row)
    result = runner.invoke(bsee.app, ["refresh", "--type", "production"])
    assert result.exit_code == 0, result.output
    stored = pd.read_pickle(module_dir / "bin/production_raw/ogora2020delimit.bin")
    assert len(stored) == 1


@pytest.mark.parametrize("bound", ["start_year", "end_year"])
def test_history_year_must_be_an_integer(module_dir, monkeypatch, bound):
    from worldenergydata.lower_tertiary import ops_timeline

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: module_dir)
    for value in [*INVALID, np.timedelta64(1996, "Y"), 1996.0]:
        with pytest.raises(ValueError, match=bound):
            ops_timeline.load_ogor_from_bin(**{bound: value})


@pytest.mark.parametrize("column", ["PRODUCTION_DATE", "MON_O_PROD_VOL"])
def test_history_refuses_missing_named_column(tmp_path, monkeypatch, column):
    from worldenergydata.lower_tertiary import ops_timeline

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    frame = _production([API])
    path = tmp_path / "ogora2020delimit.bin"
    for value in INVALID:
        frame[column] = pd.Series([value], dtype=object)
        frame.to_pickle(path)
        with pytest.raises(ValueError, match=column):
            ops_timeline._load_ogor_from_bin_uncached(2020, 2020)
    frame.drop(columns=column).to_pickle(path)
    with pytest.raises(ValueError, match="columns"):
        ops_timeline._load_ogor_from_bin_uncached(2020, 2020)


@pytest.mark.parametrize("key", ["zip", "bin"])
def test_refresh_refuses_invalid_directory_before_conversion(tmp_path, key):
    from worldenergydata.bsee.data.sources.zip.production_data import GetProdDataFromZip

    loader = GetProdDataFromZip()
    paths = {"zip": tmp_path, "bin": tmp_path}
    cfg = {"parameters": {"filepath": {"production": paths}}}
    for value in ["", "   ", *INVALID[:-1]]:
        paths[key] = value
        with pytest.raises(ValueError, match=key):
            loader.save_zip_data_to_binary(cfg)


def test_history_pickle_must_contain_a_table(tmp_path):
    from worldenergydata.bsee.data.ogor import read_ogor_history

    path = tmp_path / "history.bin"
    pd.to_pickle(_production([API]).to_csv(index=False).encode(), path)
    with pytest.raises(ValueError, match="DataFrame"):
        read_ogor_history(path)
