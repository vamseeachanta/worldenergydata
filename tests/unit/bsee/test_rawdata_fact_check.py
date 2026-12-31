"""Offline, hand-counted cases for the standalone BSEE raw-data example."""

import csv
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / "examples/bsee/rawdata_fact_check/count_rawdata.py"
)
SPEC = importlib.util.spec_from_file_location("count_rawdata_example", SCRIPT)
rawdata = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rawdata)


def apd(sn, api="A", **overrides):
    return {
        "SN_APD": str(sn),
        "API_WELL_NUMBER": api,
        "PERMIT_TYPE": "New Well",
        "REGION_CODE": "G",
        "REQ_SPUD_DATE": "1/1/2005",
        "RIG_TYPE_CODE": "JACKUP",
        "WATER_DEPTH": "90",
        **overrides,
    }


def write_zip(path, member, rows, fields):
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, "\ufeff" + text.getvalue())


@pytest.mark.parametrize("with_output", [False, True])
def test_reversed_years_rejected_before_fetch(
    monkeypatch, capsys, tmp_path, with_output
):
    def no_fetch(_):
        pytest.fail("invalid years reached the download step")

    monkeypatch.setattr(rawdata, "fetch", no_fetch)
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_: None, raising=False)
    args = ["--first-year", "2006", "--last-year", "2005"]
    if with_output:
        args += ["--out", str(tmp_path / "output")]
    with pytest.raises(SystemExit) as error:
        rawdata.main(args)
    assert error.value.code == 2
    assert "--first-year must not exceed --last-year" in capsys.readouterr().err
    assert not (tmp_path / "output").exists()


def test_blank_api_numbers_are_excluded_before_grouping():
    rows = [apd(1, ""), apd(2, "  "), apd(3)]
    assert rawdata.first_new_well_permits(rows) == [rows[2]]


def test_lowest_numeric_permit_follows_region_and_type_filters():
    rows = [
        apd(10, WATER_DEPTH="100"),
        apd(9),
        apd(1, PERMIT_TYPE="Revised New Well"),
        apd(2, REGION_CODE="P"),
        apd(3, "B", REQ_SPUD_DATE=""),
        apd(4, "B", REQ_SPUD_DATE="2/1/2005"),
    ]
    permits = rawdata.first_new_well_permits(rows)
    assert permits == [rows[1], rows[4]]
    result = rawdata.count_permits(permits, 2005, 2005)
    assert result["all"] == 1
    assert result["no_spud_date"] == 1
    assert result["water_depth"]["Jack-up"] == {
        "n": 1,
        "median_ft": 90.0,
        "min_ft": 90.0,
        "max_ft": 90.0,
    }


def test_nonfinite_depths_keep_permits_but_exclude_unmeasured_depths():
    depths = ["100", "110", "90", "NaN", "120"]
    rows = [apd(i, str(i), WATER_DEPTH=d) for i, d in enumerate(depths)]
    result = rawdata.count_permits(rows, 2005, 2005)
    assert result["all"] == 5
    assert result["water_depth"]["Jack-up"] == {
        "n": 4,
        "median_ft": 105,
        "min_ft": 90,
        "max_ft": 120,
    }


@pytest.mark.parametrize("depth", ["NaN", "inf", "-Infinity"])
def test_only_nonfinite_depth_produces_strict_json(depth):
    result = rawdata.count_permits([apd(1, WATER_DEPTH=depth)], 2005, 2005)
    assert result["all"] == 1
    json.dumps(result, allow_nan=False)
    assert result["water_depth"] == {}


def test_impossible_spud_date_is_unreadable():
    rows = [
        apd(1, REQ_SPUD_DATE="2/29/2025"),
        apd(2, "B", REQ_SPUD_DATE="3/1/2025 12:34:56"),
    ]
    result = rawdata.count_permits(rows, 2025, 2025)
    assert result["all"] == 1
    assert result["no_spud_date"] == 1
    assert rawdata.mdy("2/29/2024 12:34:56") == (2024, 2, 29)


def test_impossible_incident_dates_leave_pending_investigations_undated():
    rows = [
        {"DATE_OCCURRED": "2/29/2025", "PANEL_DISTRICT": kind, "STATUS": "Pending"}
        for kind in ("PANEL", "DISTRICT")
    ]
    result = rawdata.count_investigations(rows)
    assert result["records"] == result["pending_without_date"] == 2
    assert result["first_incident"] is result["last_incident"] is None
    assert result["pending_panel_incidents"] == []
    assert result["pending_district_by_year"] == {}


@pytest.mark.parametrize(
    "code,label",
    [
        ("JACKUP", "Jack-up"),
        (" drillship ", "Drillship"),
        ("SEMISUBMERSIBLE", "Semisubmersible"),
        ("DP SEMISUBMERSIBLE", "DP semisubmersible"),
        ("PLATFORM", "Platform rig"),
        ("SUBMERSIBLE", "Submersible"),
        ("BARGE RIG", "Other"),
        ("", "Other"),
        ("UNRECOGNIZED", "Other"),
    ],
)
def test_rig_labels_use_fixed_mapping(code, label):
    assert rawdata.rig_label(code) == label


def test_inclusive_year_bounds_and_unreadable_dates():
    rows = [
        apd(1, REQ_SPUD_DATE="12/31/2004"),
        apd(2, REQ_SPUD_DATE="1/1/2005", RIG_TYPE_CODE=""),
        apd(3, REQ_SPUD_DATE="12/31/2006", RIG_TYPE_CODE="BARGE RIG"),
        apd(4, REQ_SPUD_DATE="1/1/2007"),
        apd(5, REQ_SPUD_DATE="not a date"),
        apd(6, REQ_SPUD_DATE=""),
    ]
    result = rawdata.count_permits(rows, 2005, 2006)
    assert [row["total"] for row in result["by_year"]] == [1, 1]
    assert result["all"] == 2
    assert result["other_grouped"] == {"(blank)": 1, "BARGE RIG": 1}
    assert result["no_spud_date"] == 2


def test_pending_investigations_count_dates_and_undated_records():
    rows = [
        {"DATE_OCCURRED": date, "PANEL_DISTRICT": kind, "STATUS": status}
        for date, kind, status in [
            ("1/4/1995", "DISTRICT", "Complete"),
            ("7/26/2020", "PANEL", "Pending"),
            ("3/9/2024", "DISTRICT", "Pending"),
            ("4/9/2024", "DISTRICT", "Pending"),
            ("", "PANEL", "Pending"),
            ("unreadable", "DISTRICT", "Pending"),
        ]
    ]
    result = rawdata.count_investigations(rows)
    assert result["records"] == 6
    assert result["first_incident"] == (1995, 1, 4)
    assert result["last_incident"] == (2024, 4, 9)
    assert result["by_kind_and_status"] == {
        "DISTRICT Complete": 1,
        "DISTRICT Pending": 3,
        "PANEL Pending": 2,
    }
    assert result["pending_panel_incidents"] == [(2020, 7, 26)]
    assert result["pending_district_by_year"] == {2024: 2}
    assert result["pending_without_date"] == 2


def test_existing_self_test_runs_under_pytest(capsys):
    rawdata.self_test()
    assert capsys.readouterr().out == "self-test passed\n"


@pytest.mark.parametrize("members", [[], ["first/data.txt", "second/data.txt"]])
def test_archive_member_must_occur_once(tmp_path, members):
    path = tmp_path / "fixture.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for member in members:
            archive.writestr(member, "value\n1\n")
    with pytest.raises(SystemExit, match="not found once"):
        rawdata.read_member(path, "data.txt")


def test_r15_can_inspect_the_second_apd_member(tmp_path):
    path = tmp_path / "APDRawData.zip"
    member = "mv_apddata_all.txt"
    write_zip(path, member, [{"SN_APD": "1"}], ["SN_APD"])
    assert rawdata.read_member(path, member) == [{"SN_APD": "1"}]


@pytest.mark.parametrize("row", ["1", "1,A,extra"])
def test_r15_member_still_requires_complete_rows(tmp_path, row):
    path = tmp_path / "APDRawData.zip"
    member = "mv_apddata_all.txt"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, f"SN_APD,API_WELL_NUMBER\n{row}\n")
    with pytest.raises(SystemExit, match="wrong field count"):
        rawdata.read_member(path, member)


def test_member_suffix_cannot_bypass_the_permit_schema(tmp_path):
    path = tmp_path / "APDRawData.zip"
    write_zip(path, "data/" + rawdata.APD_MEMBER, [], ["SN_APD"])
    with pytest.raises(SystemExit, match="not found once"):
        rawdata.read_member(path, "main_all.txt")
    with pytest.raises(SystemExit, match="missing or duplicate required column"):
        rawdata.read_member(path, rawdata.APD_MEMBER)


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.int32(1),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2024, 1, 1),
        np.datetime64("2024-01-01"),
        1j,
        b"data.txt",
    ],
)
def test_archive_arguments_require_path_and_text(tmp_path, invalid):
    with pytest.raises(TypeError, match="zip_path"):
        rawdata.read_member(invalid, rawdata.APD_MEMBER)
    with pytest.raises(TypeError, match="member"):
        rawdata.read_member(tmp_path / "missing.zip", invalid)


@pytest.mark.parametrize("member", ["", "  ", "data\x00.txt", "data\n.txt"])
def test_invalid_member_text_is_refused_before_opening(tmp_path, member):
    with pytest.raises(ValueError, match="member"):
        rawdata.read_member(tmp_path / "missing.zip", member)


@pytest.mark.parametrize(
    "member,fields",
    [
        (rawdata.APD_MEMBER, list(apd(1))),
        (rawdata.INV_MEMBER, ["DATE_OCCURRED", "PANEL_DISTRICT", "STATUS"]),
    ],
)
def test_archive_requires_schema_and_complete_rows(tmp_path, member, fields):
    path = tmp_path / "fixture.zip"
    header = ",".join(fields) + "\n"
    write_zip(path, member, [], fields)
    assert rawdata.read_member(path, member) == []
    short_row = ",".join(["value"] * (len(fields) - 1))
    for raw in ("", "unrelated\n", header + short_row):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(member, raw)
        with pytest.raises(SystemExit, match=member):
            rawdata.read_member(path, member)


@pytest.mark.parametrize(
    "raw",
    [
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DISTRICT,"Pending\n'
        "1/2/2024,DISTRICT,Pending\n",
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DISTRICT,"Pend"ing\n',
        '"DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DISTRICT,Pending\n',
        # Quotes inside unquoted fields (RFC 4180, section 2, rule 5).
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DISTRICT,Pending"\n'
        "1/2/2024,DISTRICT,Pending\n",
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DIS"TRICT,Pending\n',
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS"\n1/1/2024,DISTRICT,Pending\n',
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\r\n1/1/2024,DISTRICT,Pending"',
    ],
)
def test_malformed_quoting_is_rejected(tmp_path, raw):
    path = tmp_path / "fixture.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(rawdata.INV_MEMBER, raw)
    with pytest.raises(SystemExit, match="malformed CSV"):
        rawdata.read_member(path, rawdata.INV_MEMBER)


def test_valid_quoted_fields_are_still_read(tmp_path):
    path = tmp_path / "fixture.zip"
    raw = (
        '"DATE_OCCURRED","PANEL_DISTRICT","STATUS"\r\n'
        '1/1/2024,"DIS""TRICT","Pending, A\r\nB"\r\n'
        '"",DISTRICT,""""'
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(rawdata.INV_MEMBER, raw)
    rows = rawdata.read_member(path, rawdata.INV_MEMBER)
    assert [list(row.values()) for row in rows] == [
        ["1/1/2024", 'DIS"TRICT', "Pending, A\r\nB"],
        ["", "DISTRICT", '"'],
    ]


def test_cli_rejects_stray_quote_that_would_undercount_pending(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    rows = [apd(1)]
    write_zip(data_dir / "APDRawData.zip", rawdata.APD_MEMBER, rows, list(rows[0]))
    with zipfile.ZipFile(data_dir / "IncInvRawData.zip", "w") as archive:
        archive.writestr(
            rawdata.INV_MEMBER,
            'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,DISTRICT,Pending"\n'
            "1/2/2024,DISTRICT,Pending\n",
        )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--data-dir", "data"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert "quote in an unquoted field" in result.stderr
    assert result.stdout == ""


def test_quoted_newline_in_field_is_still_read(tmp_path):
    path = tmp_path / "fixture.zip"
    raw = (
        'DATE_OCCURRED,PANEL_DISTRICT,STATUS\n1/1/2024,"A\nB",Pending\n'
        "1/2/2024,DISTRICT,Pending\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(rawdata.INV_MEMBER, raw)
    rows = rawdata.read_member(path, rawdata.INV_MEMBER)
    assert [row["PANEL_DISTRICT"] for row in rows] == ["A\nB", "DISTRICT"]


@pytest.mark.parametrize("bad_depth", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_depths_are_counted_but_excluded_from_statistics(bad_depth):
    rows = [
        apd(i, str(i), WATER_DEPTH=value)
        for i, value in enumerate(["100", bad_depth, "300", "400", "500"])
    ]
    result = rawdata.count_permits(rows, 2005, 2005)
    assert result["all"] == 5
    assert result["water_depth"]["Jack-up"] == {
        "n": 4,
        "median_ft": 350,
        "min_ft": 100,
        "max_ft": 500,
    }
    assert result["nonfinite_water_depth"] == 1
    json.dumps(result, allow_nan=False)


def test_impossible_dates_use_missing_date_counters():
    permits = rawdata.count_permits([apd(1, REQ_SPUD_DATE="2/30/2005")], 2005, 2005)
    assert permits["all"] == 0
    assert permits["no_spud_date"] == 1
    investigations = rawdata.count_investigations(
        [
            {"DATE_OCCURRED": value, "PANEL_DISTRICT": "DISTRICT", "STATUS": "Pending"}
            for value in ("2/29/2023", "2/29/2024 12:00:00")
        ]
    )
    assert investigations["pending_without_date"] == 1
    assert investigations["pending_district_by_year"] == {2024: 1}
    assert investigations["first_incident"] == (2024, 2, 29)
    assert investigations["last_incident"] == (2024, 2, 29)


@pytest.fixture
def cached_inputs(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    rows = [
        apd(1),
        apd(2, ""),
        apd(3, "  "),
        apd(4, "", PERMIT_TYPE="Revised New Well"),
        apd(5, "", REGION_CODE="P"),
    ]
    write_zip(data_dir / "APDRawData.zip", rawdata.APD_MEMBER, rows, list(rows[0]))
    write_zip(
        data_dir / "IncInvRawData.zip",
        rawdata.INV_MEMBER,
        [],
        ["DATE_OCCURRED", "PANEL_DISTRICT", "STATUS"],
    )
    before = {path.name: path.read_bytes() for path in data_dir.iterdir()}
    return data_dir, before


def test_cached_cli_writes_matching_csv_json_and_missing_api_count(
    tmp_path, cached_inputs
):
    data_dir, before = cached_inputs
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--data-dir",
            "data",
            "--out",
            "output",
            "--first-year",
            "2005",
            "--last-year",
            "2005",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    printed = json.loads(result.stdout)
    saved = json.loads((tmp_path / "output/counts.json").read_text())
    assert saved == printed
    assert saved["permits"]["no_api_well_number"] == 2
    assert saved["permits"]["all"] == 1
    assert saved["investigations"]["records"] == 0
    with (tmp_path / "output/new-well-permits-by-rig-type.csv").open(newline="") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == 1
    assert csv_rows[0]["year"] == "2005"
    assert csv_rows[0]["total"] == "1"
    assert csv_rows[0]["Jack-up"] == "1"
    for name, original in before.items():
        assert (data_dir / name).read_bytes() == original
        assert saved["files"][name]["sha256"] == hashlib.sha256(original).hexdigest()
        assert saved["files"][name]["retrieved_utc"] == "already in data dir"


def test_fetch_downloads_missing_files_and_reuses_cache(tmp_path, monkeypatch):
    calls = []
    payload = b"synthetic download bytes; not a source snapshot"

    def download(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(payload)

    monkeypatch.setattr(rawdata.urllib.request, "urlopen", download)
    first = rawdata.fetch(tmp_path)
    assert calls == [
        ("https://www.data.bsee.gov/Well/Files/APDRawData.zip", 300),
        ("https://www.data.bsee.gov/Other/Files/IncInvRawData.zip", 300),
    ]
    second = rawdata.fetch(tmp_path)
    assert len(calls) == 2
    for name in first:
        assert (tmp_path / name).read_bytes() == payload
        assert first[name]["sha256"] == hashlib.sha256(payload).hexdigest()
        assert first[name]["retrieved_utc"].endswith("Z")
        assert second[name]["retrieved_utc"] == "already in data dir"
