"""USWTDB archive loading and refresh; synthetic archives except the last test."""

import io
import json
import runpy
import zipfile
from pathlib import Path

import pytest

from worldenergydata.wind.uswtdb import load_uswtdb_archive

ROOT = Path(__file__).resolve().parents[3]
REFRESH = runpy.run_path(str(ROOT / "scripts/wind/refresh_uswtdb.py"))
HEADER = (
    "case_id,faa_ors,faa_asn,usgs_pr_id,eia_id,t_cap,t_hh,t_rd,t_rsa,t_ttlh,xlong,ylat"
)


def archive(*names, case_id="1"):
    body = f"{HEADER}\n{case_id},,,,,2000,80,90,6361.73,125,-100.25,40.5\n"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as target:
        for name in names:
            target.writestr(name, body)
        target.writestr("CHANGELOG.txt", "synthetic")
    return stream.getvalue()


@pytest.mark.parametrize(
    "name,release",
    [
        ("uswtdb_V9_1_20260928.csv", "9.1 (2026-09-28)"),
        ("uswtdb_v3_2_20201014.csv", "3.2 (2020-10-14)"),
    ],
)
def test_release_comes_from_the_member_name(name, release):
    data = load_uswtdb_archive(archive(name))
    assert data.release == release
    assert len(data.turbines) == 1


@pytest.mark.parametrize(
    "source",
    [
        b"<html>moved</html>",
        archive(),
        archive("uswtdb_v9_0_20260622.csv", "uswtdb_v9_1_20260928.csv"),
    ],
)
def test_other_files_are_rejected(source):
    with pytest.raises(ValueError, match="ZIP|exactly one"):
        load_uswtdb_archive(source)


def test_refresh_writes_archive_and_record_and_refuses_older(tmp_path):
    new, old = archive("uswtdb_v10_0_20270101.csv"), archive("uswtdb_v9_1_20260928.csv")
    REFRESH["refresh"](old, tmp_path, "2026-12-18T00:00:00+00:00")
    record = REFRESH["refresh"](new, tmp_path, "2027-01-02T00:00:00+00:00")
    assert record["release"] == "10.0 (2027-01-01)"
    assert record["turbine_count"] == 1
    with pytest.raises(ValueError, match="older"):
        REFRESH["refresh"](old, tmp_path, "2027-01-03T00:00:00+00:00")
    assert (tmp_path / "uswtdbCSV.zip").read_bytes() == new
    assert json.loads((tmp_path / "uswtdb_source.json").read_text()) == record


def test_failed_check_leaves_the_retained_archive(tmp_path):
    good = archive("uswtdb_v9_1_20260928.csv")
    REFRESH["refresh"](good, tmp_path, "2026-12-18T00:00:00+00:00")
    bad = tmp_path / "bad.zip"
    bad.write_bytes(archive("uswtdb_v9_2_20261201.csv", case_id="not-a-number"))
    assert REFRESH["main"](["--archive", str(bad), "--wind-dir", str(tmp_path)]) == 1
    assert (tmp_path / "uswtdbCSV.zip").read_bytes() == good


def test_retained_archive_matches_its_record():
    wind = ROOT / "data/modules/wind"
    data = load_uswtdb_archive((wind / "uswtdbCSV.zip").read_bytes())
    record = json.loads((wind / "uswtdb_source.json").read_text(encoding="utf-8"))
    assert record["release"] == data.release
    assert record["csv_sha256"] == data.source_sha256
    assert record["turbine_count"] == len(data.turbines)
