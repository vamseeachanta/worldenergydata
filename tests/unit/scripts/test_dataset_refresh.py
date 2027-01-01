"""Offline refresh checks, including two retained public datasets."""

import errno
import hashlib
import io
import json
import os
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


@pytest.mark.parametrize(
    "dry, change_price", [(False, True), (False, False), (True, True)]
)
def test_overlapping_wti_downloads(tmp_path, monkeypatch, dry, change_price):
    output = tmp_path / "wti.json"
    data = (ROOT / "data/wti-monthly.csv").read_bytes()
    first = data.replace(b"22.93", b"23.93", 1)
    second = data.replace(b"89.38", b"91.38")
    monkeypatch.setattr(refresh, "download", lambda *_: data)
    refresh.refresh(EXAMPLE, output, dry=False)

    def finish_second_download(*args):
        monkeypatch.setattr(refresh, "download", lambda *_: second)
        assert refresh.refresh(EXAMPLE, output, dry=False)["diff"]["changed"] == 1
        return first if change_price else data

    monkeypatch.setattr(refresh, "download", finish_second_download)
    with pytest.raises(ValueError, match="changed"):
        refresh.refresh(EXAMPLE, output, dry=dry)
    assert json.loads(output.read_bytes())["csv"].encode() == second
    monkeypatch.setattr(refresh, "download", lambda *_: first)
    retry = refresh.refresh(EXAMPLE, output, dry=False)
    assert retry["previous_sha256"] == hashlib.sha256(second).hexdigest()
    assert retry["diff"]["changed"] == 2


@pytest.fixture
def wti_update(tmp_path, monkeypatch):
    output, competing = tmp_path / "wti.json", tmp_path / "other.json"
    data = (ROOT / "data/wti-monthly.csv").read_bytes()
    first = data.replace(b"22.93", b"23.93", 1)
    second = data.replace(b"89.38", b"91.38")
    monkeypatch.setattr(refresh, "download", lambda *_: data)
    refresh.refresh(EXAMPLE, output, dry=False)
    monkeypatch.setattr(refresh, "download", lambda *_: second)
    refresh.refresh(EXAMPLE, competing, dry=False)
    monkeypatch.setattr(refresh, "download", lambda *_: first)
    return output, competing


def test_save_into_displaced_snapshot_after_restoration(wti_update, monkeypatch):
    output, competing = wti_update
    latest = output.with_name("latest.json")
    data = (ROOT / "data/wti-monthly.csv").read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(refresh, "download", lambda *_: data.replace(b"89.38", b"93.38"))
        refresh.refresh(EXAMPLE, latest, dry=False)
    saved = latest.read_bytes()
    link = os.link

    def save_after_restore(source, target, **kwargs):
        if target == output and not source.name.startswith("wti.json.displaced-"):
            raise PermissionError("snapshot denied")
        link(source, target, **kwargs)
        if target == output:
            latest.replace(output)
            source.write_bytes(competing.read_bytes())

    monkeypatch.setattr(os, "link", save_after_restore)
    with pytest.raises(PermissionError, match="snapshot denied"):
        refresh.refresh(EXAMPLE, output, dry=False)
    assert output.read_bytes() == saved
    (kept,) = output.parent.glob(f"{output.name}.displaced-*")
    assert kept.read_bytes() == competing.read_bytes()


@pytest.mark.parametrize("dry", [False, True])
def test_no_report_against_provisional_snapshot(wti_update, monkeypatch, dry):
    output, competing = wti_update
    saved = competing.read_bytes()
    link = Path.hardlink_to

    def read_during_publication(target, staged):
        link(target, staged)
        monkeypatch.setattr(Path, "hardlink_to", link)
        (moved,) = output.parent.glob(f"{output.name}.displaced-*")
        moved.write_bytes(saved)
        with pytest.raises(FileExistsError):
            refresh.refresh(EXAMPLE, output, dry=dry)

    monkeypatch.setattr(Path, "hardlink_to", read_during_publication)
    with pytest.raises(ValueError, match="changed during publication"):
        refresh.refresh(EXAMPLE, output, dry=False)
    assert output.read_bytes() == saved
    retry = refresh.refresh(EXAMPLE, output, dry=dry)
    previous = json.loads(saved)["csv"].encode()
    assert retry["previous_sha256"] == hashlib.sha256(previous).hexdigest()
    assert retry["diff"] == {"added": 0, "changed": 2, "removed": 0}


def test_replaced_linked_snapshot_refuses_receipt(wti_update, monkeypatch):
    output, competing = wti_update
    original, saved = output.read_bytes(), competing.read_bytes()
    link = Path.hardlink_to

    def replace_after_link(target, staged):
        link(target, staged)
        competing.replace(target)

    monkeypatch.setattr(Path, "hardlink_to", replace_after_link)
    with pytest.raises(ValueError, match="changed during publication"):
        refresh.refresh(EXAMPLE, output, dry=False)
    assert output.read_bytes() == saved
    (kept,) = output.parent.glob(f"{output.name}.displaced-*")
    assert kept.read_bytes() == original
    assert not output.with_name(f".{output.name}.lock").exists()


@pytest.mark.parametrize("moment", ["before move", "after move", "into moved copy"])
def test_independent_save_during_publication(tmp_path, monkeypatch, moment):
    """Round 3 point 2: a snapshot saved at publication is never overwritten."""
    output = tmp_path / "wti.json"
    # The second reader's hashes are of the CRLF form of the LF repository file.
    data = (ROOT / "data/wti-monthly.csv").read_bytes().replace(b"\n", b"\r\n")
    assert hashlib.sha256(data).hexdigest().startswith("e2c62281")
    first = data.replace(b"22.93", b"23.93", 1)
    second = data.replace(b"89.38", b"91.38")
    assert first.count(b"23.93") - data.count(b"23.93") == 1
    assert data.count(b"89.38") == 1
    monkeypatch.setattr(refresh, "download", lambda *_: second)
    refresh.refresh(EXAMPLE, tmp_path / "other.json", dry=False)
    restored = (tmp_path / "other.json").read_bytes()
    monkeypatch.setattr(refresh, "download", lambda *_: data)
    refresh.refresh(EXAMPLE, output, dry=False)
    original = output.read_bytes()
    replace, link = os.replace, Path.hardlink_to

    def save_around_move(source, target):
        if source == output and moment == "before move":
            output.write_bytes(restored)
        replace(source, target)
        if source == output and moment == "after move":
            output.write_bytes(restored)

    def save_into_moved_copy(target, staged):
        link(target, staged)
        if target == output and moment == "into moved copy":
            (moved,) = tmp_path.glob(f"{output.name}.displaced-*")
            moved.write_bytes(restored)

    monkeypatch.setattr(os, "replace", save_around_move)
    monkeypatch.setattr(Path, "hardlink_to", save_into_moved_copy)
    monkeypatch.setattr(refresh, "download", lambda *_: first)
    with pytest.raises((ValueError, FileExistsError)):
        refresh.refresh(EXAMPLE, output, dry=False)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(Path, "hardlink_to", link)
    assert output.read_bytes() == restored != original
    (moved,) = tmp_path.glob(f"{output.name}.displaced-*")
    expected = {output, tmp_path / "other.json", moved}
    if moment == "after move":
        assert moved.read_bytes() == original
        assert not moved.samefile(output)
    else:
        assert moved.samefile(output)
    if moment == "into moved copy":
        (published,) = tmp_path.glob(f"{output.name}.rollback-*")
        assert json.loads(published.read_bytes())["csv"].encode() == first
        expected.add(published)
    assert set(tmp_path.iterdir()) == expected
    assert not output.with_name(f".{output.name}.lock").exists()
    retry = refresh.refresh(EXAMPLE, output, dry=False)
    assert retry["previous_sha256"] == hashlib.sha256(second).hexdigest()
    assert retry["previous_sha256"].startswith("307c1dc8")
    assert retry["diff"] == {"added": 0, "changed": 2, "removed": 0}
    assert json.loads(output.read_bytes())["csv"].encode() == first


def test_two_intervening_snapshot_saves_are_both_kept(config, monkeypatch):
    output = config.with_suffix(".snapshot.json")
    monkeypatch.setattr(refresh, "download", lambda *_: CSV)
    refresh.refresh(config, output, dry=False)
    late, new = b"late save into the moved snapshot", b"new snapshot save"
    replace = os.replace

    def two_saves(source, target):
        replace(source, target)
        if Path(source) == output:
            Path(target).write_bytes(late)
            output.write_bytes(new)

    monkeypatch.setattr(os, "replace", two_saves)
    monkeypatch.setattr(refresh, "download", lambda *_: CSV.replace(b"Q1", b"Q3"))
    with pytest.raises(ValueError, match="earlier save kept as"):
        refresh.refresh(config, output, dry=False)
    monkeypatch.undo()
    (kept,) = config.parent.glob(f"{output.name}.displaced-*")
    assert output.read_bytes() == new and kept.read_bytes() == late
    assert set(config.parent.iterdir()) == {config, output, kept}


@pytest.mark.parametrize("fail_after_move", [False, True])
def test_persistent_link_failure_keeps_snapshot(config, monkeypatch, fail_after_move):
    output = config.with_suffix(".snapshot.json")
    monkeypatch.setattr(refresh, "download", lambda *_: CSV)
    refresh.refresh(config, output, dry=False)
    original = output.read_bytes()
    link = os.link

    def unsupported(source, target, **kwargs):
        if fail_after_move and output.exists():
            return link(source, target, **kwargs)
        raise OSError(errno.ENOTSUP, "no links")

    monkeypatch.setattr(os, "link", unsupported)
    monkeypatch.setattr(refresh, "download", lambda *_: CSV.replace(b"Q1", b"Q3"))
    with pytest.raises((OSError, ValueError), match="no links|kept"):
        refresh.refresh(config, output, dry=False)
    if fail_after_move:
        (saved,) = config.parent.glob(f"{output.name}.displaced-*")
        assert saved.read_bytes() == original
    else:
        assert output.read_bytes() == original
    assert not output.with_name(f".{output.name}.lock").exists()


def test_rollback_keeps_both_snapshot_edits(config, monkeypatch):
    output = config.with_suffix(".snapshot.json")
    monkeypatch.setattr(refresh, "download", lambda *_: CSV)
    refresh.refresh(config, output, dry=False)
    link = Path.hardlink_to
    # Hold the same file through another name so Windows can move the target.
    alias = config.parent / "open-snapshot"
    alias.hardlink_to(output)
    with alias.open("ab") as held:

        def edit_both(target, staged):
            link(target, staged)
            target.write_bytes(b"manual snapshot")
            held.write(b"independent edit")
            held.flush()

        monkeypatch.setattr(Path, "hardlink_to", edit_both)
        monkeypatch.setattr(refresh, "download", lambda *_: CSV.replace(b"Q1", b"Q3"))
        with pytest.raises(ValueError, match="changed"):
            refresh.refresh(config, output, dry=False)
    assert output.read_bytes() == b"manual snapshot"
    (saved,) = config.parent.glob(f"{output.name}.displaced-*")
    assert saved.samefile(alias)
    assert saved.read_bytes().endswith(b"independent edit")


def test_snapshot_handle_survives_final_read(tmp_path, monkeypatch):
    output = tmp_path / "wti.json"
    data = (ROOT / "data/wti-monthly.csv").read_bytes()
    manual = tmp_path / "manual.json"
    monkeypatch.setattr(
        refresh, "download", lambda *_: data.replace(b"89.38", b"91.38")
    )
    refresh.refresh(EXAMPLE, manual, dry=False)
    saved = manual.read_bytes()
    monkeypatch.setattr(refresh, "download", lambda *_: data)
    refresh.refresh(EXAMPLE, output, dry=False)
    original = output.read_bytes()
    read_bytes = Path.read_bytes
    alias = tmp_path / "open-snapshot"
    alias.hardlink_to(output)
    with alias.open("r+b") as held:

        def late_save(path):
            result = read_bytes(path)
            if path != output and output.exists() and read_bytes(output) != original:
                held.write(saved)
                held.truncate()
                held.flush()
            return result

        monkeypatch.setattr(Path, "read_bytes", late_save)
        monkeypatch.setattr(
            refresh, "download", lambda *_: data.replace(b"22.93", b"23.93", 1)
        )
        refresh.refresh(EXAMPLE, output, dry=False)
    monkeypatch.undo()
    (kept,) = tmp_path.glob(f"{output.name}.displaced-*")
    assert kept.samefile(alias)
    assert kept.read_bytes() == saved
    assert json.loads(output.read_bytes())["csv"].encode() == data.replace(
        b"22.93", b"23.93", 1
    )


def test_repeated_snapshot_conflicts_keep_each_original(config, monkeypatch):
    output = config.with_suffix(".snapshot.json")
    monkeypatch.setattr(refresh, "download", lambda *_: CSV)
    refresh.refresh(config, output, dry=False)
    original = output.read_bytes()
    replace = os.replace

    def conflict(source, target):
        replace(source, target)
        if source == output:
            target.write_bytes(late)
            output.write_bytes(new)

    monkeypatch.setattr(os, "replace", conflict)
    monkeypatch.setattr(refresh, "download", lambda *_: CSV.replace(b"Q1", b"Q3"))
    for late, new in [(b"late one", b"new one"), (b"late two", b"new two")]:
        output.write_bytes(original)
        with pytest.raises((ValueError, FileExistsError)):
            refresh.refresh(config, output, dry=False)
        assert output.read_bytes() == new
    copies = config.parent.glob(f"{output.name}.displaced-*")
    assert {path.read_bytes() for path in copies} == {b"late one", b"late two"}


@pytest.mark.parametrize("field", ["config", "output", "dry", "show_keys"])
def test_refresh_rejects_invalid_arguments(config, monkeypatch, field):
    import datetime

    import numpy as np

    monkeypatch.setattr(refresh, "download", lambda *_: pytest.fail("unexpected fetch"))
    args = dict(
        config=config, output=config.with_suffix(".json"), dry=True, show_keys=False
    )
    invalid = [
        None,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        np.int32(1),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        1j,
        "bad",
        datetime.datetime(2026, 1, 1),
        datetime.timedelta(days=1),
    ]
    if field in ("config", "output"):
        invalid.append(True)
    for value in invalid:
        with pytest.raises(ValueError, match=field):
            refresh.refresh(**{**args, field: value})


def test_file_created_during_download(config, monkeypatch):
    output = config.with_suffix(".snapshot.json")

    def download(*args):
        output.write_bytes(b"unrelated data")
        return CSV

    monkeypatch.setattr(refresh, "download", download)
    with pytest.raises(ValueError, match="changed"):
        refresh.refresh(config, output, dry=False)
    assert output.read_bytes() == b"unrelated data"


def test_concurrent_refresh_before_replace(config, monkeypatch):
    output = config.with_suffix(".snapshot.json")
    monkeypatch.setattr(refresh, "download", lambda *_: CSV)
    refresh.refresh(config, output, dry=False)
    first = CSV.replace(b"Q1", b"Q3")
    monkeypatch.setattr(refresh, "download", lambda *_: first)
    link = Path.hardlink_to

    def interleave(target, staged):
        monkeypatch.setattr(Path, "hardlink_to", link)
        monkeypatch.setattr(refresh, "download", lambda *_: CSV.replace(b"Q2", b"Q4"))
        with pytest.raises(FileExistsError):
            refresh.refresh(config, output, dry=False)
        return link(target, staged)

    monkeypatch.setattr(Path, "hardlink_to", interleave)
    refresh.refresh(config, output, dry=False)
    assert json.loads(output.read_bytes())["csv"].encode() == first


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

    monkeypatch.setattr(Path, "hardlink_to", fail)
    monkeypatch.setattr(refresh, "download", lambda *args: CSV.replace(b"Q1", b"Q3"))
    assert refresh.main([str(config)]) != 0
    assert "cannot replace" in capsys.readouterr().err
    assert snapshot.read_bytes() == before
    (kept,) = config.parent.glob(f"{snapshot.name}.displaced-*")
    assert kept.samefile(snapshot)
    assert set(config.parent.iterdir()) == {config, snapshot, kept}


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
