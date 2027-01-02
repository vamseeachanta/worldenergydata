"""Offline C-NLOER refresh. All field reports and production rows are synthetic."""

import os
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from tests.unit.canada.production.test_cnloer_annual import RESERVOIRS, annual_text
from tests.unit.scheduler.test_output_paths import make_scheduler
from worldenergydata.scheduler.cli import ALL_JOBS, DEFAULT_CONFIG
from worldenergydata.scheduler.config import load_config


def registered_job():
    jobs = {item.name: item for item in ALL_JOBS}
    assert "canada_offshore_refresh" in jobs
    return jobs["canada_offshore_refresh"]


@pytest.mark.parametrize("year", [1000, np.int32(2026), 9999])
@patch("http.client.HTTPSConnection")
@patch("subprocess.check_output")
def test_refresh_all_fields(extract, connect, tmp_path, year):
    job = registered_job()
    reports = [annual_text(field).replace("2026", str(year)) for field in RESERVOIRS]
    extract.side_effect = reports
    client = connect.return_value
    response = client.getresponse.return_value
    response.status = 200
    response.read.return_value = b"%PDF-" + bytes(8 * 1024**2 - 5)
    response.length = len(response.read.return_value)
    result = job.run({"year": year, "output_dir": tmp_path})
    assert result.status == "success", result.error_msg
    assert result.records_updated == 10  # two synthetic months for each of five fields
    frame = pd.read_parquet(tmp_path / f"{year}.parquet")
    assert list(frame.field_name.unique()) == list(RESERVOIRS)
    assert frame.month.tolist() == [1, 2] * 5
    assert (tmp_path / ".gitignore").read_text() == "*\n"
    assert connect.call_count == extract.call_count == client.request.call_count == 5
    assert response.read.call_args.args == (8 * 1024**2 + 1,)
    for i, code in enumerate(("h", "he", "n", "t", "w")):
        name = f"{year}{code}pro.pdf"
        assert connect.call_args_list[i].args == ("www.cnloer.ca",)
        path = f"/wp-content/uploads/{name}"
        assert client.request.call_args_list[i].args == ("GET", path)
        assert frame.source_url.iloc[2 * i] == "https://www.cnloer.ca" + path
        assert (tmp_path / name).read_bytes() == response.read.return_value
        cmd = extract.call_args_list[i].args[0]
        assert cmd[:2] == ["pdftotext", "-layout"] and Path(cmd[2]).name == name


@pytest.mark.parametrize("failure", ["redirect", "html", "oversize", "missing column"])
@patch("http.client.HTTPSConnection")
@patch("subprocess.check_output")
def test_last_failure_keeps_previous_cache(extract, connect, tmp_path, failure):
    (tmp_path / ".gitignore").write_text("*\n")
    old = tmp_path / "2026hpro.pdf"
    old.write_bytes(b"old")
    job = registered_job()
    reports = [annual_text(field) for field in RESERVOIRS]
    if failure == "missing column":
        reports[-1] = reports[-1].replace("  Water", "")
    extract.side_effect = reports
    response = connect.return_value.getresponse.return_value
    response.status = 302 if failure == "redirect" else 200
    response.length = None
    pdf = b"%PDF-synthetic"
    last = {"html": b"<html>", "oversize": b"%PDF-" + bytes(8 * 1024**2 - 4)}
    response.read.side_effect = [pdf] * 4 + [last.get(failure, pdf)]
    result = job.run({"year": 2026, "output_dir": tmp_path})
    assert result.status == "failure" and result.records_updated == 0
    assert old.read_bytes() == b"old" and not (tmp_path / "2026.parquet").exists()
    assert extract.call_count == {"redirect": 0, "missing column": 5}.get(failure, 4)


@pytest.mark.parametrize("blocked", ["2026npro.pdf", "2026.parquet"])
@pytest.mark.parametrize("populated", [False, True])
@patch("http.client.HTTPSConnection")
@patch("subprocess.check_output")
def test_replacement_failure_rolls_back_cache(
    extract, connect, tmp_path, blocked, populated
):
    job = registered_job()
    config = {"year": np.int32(2026), "output_dir": tmp_path}
    response = connect.return_value.getresponse.return_value
    response.status = 200
    response.length = None
    if populated:
        response.read.return_value = b"%PDF-previous"
        extract.side_effect = [annual_text(field) for field in RESERVOIRS]
        assert job.run(config).status == "success"
        assert len(pd.read_parquet(tmp_path / "2026.parquet")) == 2 * len(RESERVOIRS)
    else:
        (tmp_path / ".gitignore").write_text("*\n")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    response.read.return_value = b"%PDF-updated"
    extract.side_effect = [annual_text(field, populated=3) for field in RESERVOIRS]
    replace = os.replace

    def deny_locked_file(src, dst):
        if Path(dst) == tmp_path / blocked:
            raise PermissionError(blocked)
        return replace(src, dst)

    with patch("os.replace", side_effect=deny_locked_file):
        result = job.run(config)
    assert result.status == "failure" and result.records_updated == 0
    assert result.retryable and "PermissionError" in result.error_msg
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize(
    "override", [None, "WORLDENERGYDATA_DATA_DIR", "WED_DATA_ROOT"]
)
@patch("http.client.HTTPSConnection")
@patch("subprocess.check_output")
def test_scheduler_refuses_linked_relative_cache(
    extract, connect, tmp_path, monkeypatch, override
):
    job = registered_job()
    config = load_config(str(Path(__file__).resolve().parents[3] / DEFAULT_CONFIG))
    relative = config.get_job_config(job.name)["output_dir"]
    assert relative == "data/modules/canada_offshore"
    monkeypatch.delenv("WORLDENERGYDATA_DATA_DIR", raising=False)
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)
    output = tmp_path / relative
    if override:
        monkeypatch.setenv(override, str(tmp_path / "external"))
        output = tmp_path / "external" / Path(relative).relative_to("data")
    cache = tmp_path / "existing"
    output.parent.mkdir(parents=True)
    try:
        output.symlink_to(cache, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")

    response = connect.return_value.getresponse.return_value
    response.status = 200
    response.length = None
    response.read.return_value = b"%PDF-previous"
    extract.side_effect = [annual_text(field, populated=3) for field in RESERVOIRS]
    assert job.run({"year": 2026, "output_dir": cache}).status == "success"
    assert len(pd.read_parquet(cache / "2026.parquet")) == 3 * len(RESERVOIRS)
    before = {p.name: p.read_bytes() for p in cache.iterdir()}

    connect.reset_mock()
    response.read.return_value = b"%PDF-updated"
    extract.side_effect = [annual_text(field, populated=2) for field in RESERVOIRS]
    scheduler = make_scheduler(
        tmp_path, job, enabled=True, year=2026, output_dir=relative
    )
    result = scheduler.run_once(job.name)
    assert result.status == "failure" and result.records_updated == 0
    assert not result.retryable
    connect.assert_not_called()
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == before


@patch("http.client.HTTPSConnection")
def test_linked_cache_file_is_refused_before_download(connect, tmp_path):
    (tmp_path / ".gitignore").write_text("*\n")
    try:
        (tmp_path / "2026.parquet").symlink_to(tmp_path / ".gitignore")
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    result = registered_job().run({"year": 2026, "output_dir": tmp_path})
    assert result.status == "failure"
    connect.assert_not_called()


def test_invalid_settings_never_download(tmp_path):
    job = registered_job()
    bad = [True, np.bool_(False), np.ma.masked, float("nan"), None, timedelta()]
    bad += [np.timedelta64(2026, "D"), datetime.now(), 1j, " ", "bad\x00path"]
    with patch("http.client.HTTPSConnection") as connect:
        for value in bad + [999, 10000, "2026", 2026.5]:
            assert job.run({"year": value, "output_dir": tmp_path}).status == "failure"
        for value in bad:
            assert job.run({"output_dir": value}).status == "failure"
            assert job.run(value).status == "failure"
        (tmp_path / ".gitignore").write_text("*\n!*.pdf\n")
        assert job.run({"output_dir": tmp_path}).status == "failure"
        connect.assert_not_called()
