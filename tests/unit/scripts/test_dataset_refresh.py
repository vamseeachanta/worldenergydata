"""Offline refresh checks, including two retained public datasets."""

import hashlib
import io
import json
import urllib.request
import urllib.response
from pathlib import Path

import pytest
import yaml

from scripts.reusable import dataset_refresh as refresh

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "scripts/reusable/examples/wti-monthly.yaml"
URL = "https://data.example.org/reports.csv"
HEADER = b"year,period,count,unit\r\n"
CSV = HEADER + b"2020,Q1,2,people\r\n2020,Q2,0,people\r\n"


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "reports.yaml"
    path.write_text(
        f"""source: {URL}
allowed_host: data.example.org
columns: [year, period, count, unit]
key_columns: [year, period]
units: {{count: people}}
unit_columns: {{count: unit}}
expected_rows: [1, 3]
ranges: {{count: [0, 10]}}
"""
    )
    return path


def run(config, monkeypatch, capsys, payload, *args):
    monkeypatch.setattr(refresh, "download", lambda *a, **kw: payload)
    assert refresh.main([str(config), *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_diff_and_repeat(config, monkeypatch, capsys):
    snapshot = config.with_suffix(".snapshot.json")
    first = run(config, monkeypatch, capsys, CSV, "--dry")
    assert not snapshot.exists()
    assert first["diff"] == {"added": 2, "changed": 0, "removed": 0}
    assert first["sha256"] == hashlib.sha256(CSV).hexdigest()
    assert first["source"] == URL and first["retrieved_utc"]
    assert first["units"] == {"count": "people"}
    assert first == run(config, monkeypatch, capsys, CSV)
    original = snapshot.read_bytes()
    assert json.loads(original)["csv"].encode() == CSV
    modified = snapshot.stat().st_mtime_ns
    same = run(config, monkeypatch, capsys, CSV)
    assert snapshot.stat().st_mtime_ns == modified
    assert same["diff"] == {"added": 0, "changed": 0, "removed": 0}
    assert snapshot.read_bytes() == original
    new = HEADER + b"2020,Q3,3,people\n2020,Q1,1,people\n"
    diff = run(config, monkeypatch, capsys, new, "--dry")
    assert diff["diff"] == {"added": 1, "changed": 1, "removed": 1}
    assert diff["previous_sha256"] == first["sha256"]
    assert snapshot.read_bytes() == original
    assert run(config, monkeypatch, capsys, new) == diff
    assert run(config, monkeypatch, capsys, new)["diff"] == same["diff"]


@pytest.mark.parametrize(
    "bad,reason",
    [
        (b"<html>moved</html>", "header"),
        (CSV.replace(b"count", b"total"), "header"),
        (CSV.replace(b"year,period", b"period,year"), "header"),
        (CSV.replace(b"Q2", b"Q1"), "duplicate"),
        (CSV.replace(b"Q2", b" "), "key"),
        (CSV.replace(b"people", b"days"), "unit"),
        (CSV.replace(b",2,", b",10.00000000000000001,"), "range"),
        (CSV.replace(b",2,", b",NaN,"), "count"),
        (CSV.replace(b",2,", b",,"), "count"),
        (CSV + b"2021,Q1,2\n", "width"),
        (HEADER, "rows"),
        (CSV + CSV.replace(HEADER, b"").replace(b"2020", b"2021"), "rows"),
    ],
)
def test_refusal_preserves_last_copy(config, monkeypatch, capsys, bad, reason):
    run(config, monkeypatch, capsys, CSV)
    snapshot = config.with_suffix(".snapshot.json")
    old = snapshot.read_bytes()
    monkeypatch.setattr(refresh, "download", lambda *a, **kw: bad)
    assert refresh.main([str(config)]) != 0
    assert reason in capsys.readouterr().err
    assert snapshot.read_bytes() == old


@pytest.mark.parametrize(
    "old,new",
    [
        ("https:", "http:"),
        ("https://", "https://user@"),
        ("org/reports", "org.invalid/reports"),
        ("data.example.org", "127.0.0.1"),
        ("data.example.org", "localhost"),
        ("data.example.org", "169.254.169.254"),
        ("[year, period]", "[missing]"),
        ("[1, 3]", "[3, 1]"),
        ("[0, 10]", "[0, .inf]"),
        ("[0, 10]", "[0, 010]"),
        ("units: {count: people}", "units: {}"),
        ("expected_rows:", "expected_rows: 1\nexpected_rows:"),
    ],
)
def test_bad_contract_before_fetch(config, monkeypatch, capsys, old, new):
    config.write_text(config.read_text().replace(old, new))
    monkeypatch.setattr(refresh, "download", lambda *a: pytest.fail("unsafe fetch"))
    assert refresh.main([str(config)]) != 0
    assert capsys.readouterr().err
    assert list(config.parent.iterdir()) == [config]


def test_corrupt_or_linked_snapshot_is_never_overwritten(config, monkeypatch, capsys):
    run(config, monkeypatch, capsys, CSV)
    snapshot = config.with_suffix(".snapshot.json")
    snapshot.write_bytes(snapshot.read_bytes().replace(b"Q1", b"Q4"))
    damaged = snapshot.read_bytes()
    assert refresh.main([str(config)]) != 0
    assert "hash" in capsys.readouterr().err
    assert snapshot.read_bytes() == damaged
    snapshot.unlink()
    snapshot.symlink_to(config)
    assert refresh.main([str(config)]) != 0
    assert snapshot.is_symlink()


def test_wti_monthly(tmp_path, monkeypatch, capsys):
    path = tmp_path / EXAMPLE.name
    path.write_bytes(EXAMPLE.read_bytes())
    data = (ROOT / "data/wti-monthly.csv").read_bytes()
    report = run(path, monkeypatch, capsys, data)
    assert report["rows"] == len(data.splitlines()) - 1
    assert run(path, monkeypatch, capsys, data)["diff"]["added"] == 0


def test_bsee_fatalities_by_period(config, monkeypatch, capsys):
    data = (ROOT / "data/modules/hse/incident_statistics/fatalities.csv").read_bytes()
    spec = yaml.safe_load(config.read_text())
    spec.update(
        columns=[
            "year",
            "period_type",
            "period_start",
            "period_end",
            "partial_year",
            "category",
            "published_count",
            "unit",
            "note",
            "source_url",
            "retrieved_at_utc",
        ],
        key_columns=["year", "period_type"],
        expected_rows=20,
        units={"published_count": "people"},
        unit_columns={"published_count": "unit"},
        ranges={"published_count": [0, 12]},
    )
    config.write_text(yaml.safe_dump(spec))
    assert run(config, monkeypatch, capsys, data)["rows"] == 20
    assert run(config, monkeypatch, capsys, data)["diff"]["changed"] == 0


def test_redirect_stops_before_a_second_request(monkeypatch):
    calls = []

    def redirect(handler, request):
        calls.append(request.full_url)
        response = urllib.response.addinfourl(
            io.BytesIO(), {"location": "https://other.example.org/moved"}, URL, 302
        )
        response.msg = "Moved"
        return response

    monkeypatch.setattr(refresh.PublicHTTPSHandler, "https_open", redirect)
    with pytest.raises(ValueError, match="redirect"):
        refresh.download(URL, "data.example.org")
    assert calls == [URL]


def test_private_resolution(monkeypatch):
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(
        refresh.socket, "getaddrinfo", lambda *a, **kw: [(None, ("10.0.0.1", 443))]
    )
    with pytest.raises(ValueError, match="non-public"):
        refresh.download(URL, "data.example.org")


def test_incomplete_download(monkeypatch):
    def truncated(handler, request):
        response = urllib.response.addinfourl(
            io.BytesIO(CSV), {"Content-Length": str(len(CSV) + 1)}, URL, 200
        )
        response.msg = "OK"
        return response

    monkeypatch.setattr(refresh.PublicHTTPSHandler, "https_open", truncated)
    with pytest.raises(ValueError, match="incomplete"):
        refresh.download(URL, "data.example.org")


def test_failed_write_keeps_baseline(config, monkeypatch, capsys):
    run(config, monkeypatch, capsys, CSV)
    snapshot = config.with_suffix(".snapshot.json")
    before = snapshot.read_bytes()

    def fail(*args):
        raise OSError("cannot replace snapshot")

    monkeypatch.setattr(Path, "replace", fail)
    monkeypatch.setattr(refresh, "download", lambda *args: CSV.replace(b"Q1", b"Q3"))
    assert refresh.main([str(config)]) != 0
    assert "cannot replace" in capsys.readouterr().err
    assert snapshot.read_bytes() == before
    assert set(config.parent.iterdir()) == {config, snapshot}


def test_missing_config(tmp_path, capsys):
    assert refresh.main([str(tmp_path / "missing.yaml")]) != 0
    assert "missing.yaml" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_diff_keys_and_reordering(config, monkeypatch, capsys):
    run(config, monkeypatch, capsys, CSV)
    shuffled = HEADER + b"2020,Q2,0,people\n2020,Q1,2,people\n"
    report = run(config, monkeypatch, capsys, shuffled, "--show-keys")
    assert report["keys"] == {"added": [], "changed": [], "removed": []}
    new = HEADER + b"2020,Q3,3,people\n2020,Q1,1,people\n"
    report = run(config, monkeypatch, capsys, new, "--show-keys")
    assert report["keys"] == {
        "added": [["2020", "Q3"]],
        "changed": [["2020", "Q1"]],
        "removed": [["2020", "Q2"]],
    }
