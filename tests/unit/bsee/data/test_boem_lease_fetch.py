"""Validate-before-write fetch of the BOEM raw lease archives (#1927), offline."""

from __future__ import annotations

import io
import json
import socket
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from worldenergydata.bsee.boem_lease_fetch import (
    ARCHIVES,
    fetch_boem_lease_archives,
    latest_run,
    validate_archive,
)
from worldenergydata.bsee.boem_lease_history import MEMBER_COLUMNS, lease_history

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "tests/fixtures/bsee/boem_raw"
WHEN = datetime(2026, 12, 19, 3, 45, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("fetch tests must remain offline")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)


def _synthetic_value(column: str) -> str:
    if "DATE" in column or column.endswith("_DT"):
        return "1/1/2000"
    return '"50"' if "PCT" in column else '"1"'


def _member_bytes(member: str) -> bytes:
    path = FIXTURES / member
    if path.is_file():
        return path.read_bytes()
    # Members without a committed fixture: header plus one synthetic row.
    columns = MEMBER_COLUMNS[member]
    row = ",".join(_synthetic_value(c) for c in columns)
    header = ",".join(f'"{c}"' for c in columns)
    return f"{header}\r\n{row}\r\n".encode("cp1252")


def _archive(name: str, *, drop: str | None = None, mutate=None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for member in (m for m in MEMBER_COLUMNS if m.startswith(name + "/")):
            if member == drop:
                continue
            raw = _member_bytes(member)
            if mutate:
                raw = mutate(member, raw)
            entry = member if name == "SerialRegRawData" else member.split("/", 1)[1]
            bundle.writestr(entry, raw)
    return buffer.getvalue()


def _reader(**overrides):
    bodies = {url: _archive(name) for name, url in ARCHIVES.items()}
    bodies.update(overrides)
    calls = []

    def read(url: str) -> bytes:
        calls.append(url)
        return bodies[url]

    read.calls = calls
    return read


def test_fetch_writes_archives_and_manifest(tmp_path):
    read = _reader()
    manifest = fetch_boem_lease_archives(tmp_path, read=read, now=WHEN)
    assert read.calls == list(ARCHIVES.values())
    run = latest_run(tmp_path)
    assert run == tmp_path / "2026-12-19T034500Z"
    assert sorted(p.name for p in run.iterdir()) == sorted(
        [f"{name}.zip" for name in ARCHIVES] + ["manifest.json"]
    )
    assert json.loads((run / "manifest.json").read_text()) == manifest
    assert manifest["retrieved_utc"] == "2026-12-19T03:45:00Z"
    lab = manifest["archives"]["LABRawData"]
    assert lab["source_url"] == ARCHIVES["LABRawData"]
    assert lab["members"]["LABRawData/mv_lease_area_block.txt"]["data_rows"] == 5
    owners = manifest["archives"]["SerialRegRawData"]["members"][
        "SerialRegRawData/mv_serreg_lease_owners.txt"
    ]
    assert owners["data_rows"] == 9 and len(owners["sha256"]) == 64
    assert not list(tmp_path.glob(".partial-*"))
    # The written run is a valid lease_history source.
    history = lease_history("MC", 252, source=run)
    assert sorted(history.lease_number.unique()) == [
        "G08487",
        "G18207",
        "G32306",
        "G35491",
    ]


@pytest.mark.parametrize(
    "body, error",
    [
        (b"<html>Please verify you are human</html>", PermissionError),
        (b"<html>maintenance</html>", ValueError),
        (_archive("LABRawData", drop="LABRawData/mv_lease_area_block.txt"), ValueError),
        (
            _archive(
                "LABRawData",
                mutate=lambda m, raw: raw.replace(b"BLOCK_NUM", b"BLOCK_NO"),
            ),
            ValueError,
        ),
        (
            _archive(
                "LABRawData", mutate=lambda m, raw: raw.split(b"\r\n")[0] + b"\r\n"
            ),
            ValueError,
        ),
    ],
)
def test_invalid_archive_writes_nothing(tmp_path, body, error):
    read = _reader(**{ARCHIVES["LABRawData"]: body})
    with pytest.raises(error):
        fetch_boem_lease_archives(tmp_path, read=read, now=WHEN)
    assert list(tmp_path.iterdir()) == []


def test_non_cp1252_member_is_rejected():
    body = _archive(
        "SerialRegRawData",
        mutate=lambda m, raw: raw.replace(b"Houston", b"Hous\x81on"),
    )
    with pytest.raises(ValueError, match="not cp1252"):
        validate_archive("SerialRegRawData", body)


def test_existing_run_is_never_overwritten(tmp_path):
    fetch_boem_lease_archives(tmp_path, read=_reader(), now=WHEN)
    before = (tmp_path / "2026-12-19T034500Z" / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        fetch_boem_lease_archives(tmp_path, read=_reader(), now=WHEN)
    assert (tmp_path / "2026-12-19T034500Z" / "manifest.json").read_bytes() == before


def test_only_boem_https_urls(monkeypatch):
    from worldenergydata.bsee import boem_lease_fetch

    with pytest.raises(ValueError):
        boem_lease_fetch.http_read(
            "http://www.data.boem.gov/x.zip", sleep=lambda s: None
        )
    with pytest.raises(ValueError):
        boem_lease_fetch.http_read("https://example.com/x.zip", sleep=lambda s: None)


def test_latest_run_requires_a_retrieval(tmp_path):
    with pytest.raises(FileNotFoundError):
        latest_run(tmp_path)
