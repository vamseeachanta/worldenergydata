"""Offline C-NLOER refresh. All field reports and production rows are synthetic."""

from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from tests.unit.canada.production.test_cnloer_annual import RESERVOIRS, annual_text
from worldenergydata.scheduler.cli import ALL_JOBS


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
