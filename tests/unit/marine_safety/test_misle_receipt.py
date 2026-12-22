"""Offline MISLE receipt validation and importer readback (#153)."""

from __future__ import annotations

import importlib.util
import json
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "marine_safety" / "validate_misle_receipt.py"

CSV_TEXT = (
    "CASE_NUMBER,INCIDENT_DATE,INCIDENT_TYPE,FATALITIES,INJURIES,VESSEL_NAME\n"
    "MC1001,2015-03-04,collision,0,1,ALPHA\n"
    "MC1002,2016-07-19,grounding,1,0,BRAVO\n"
    "MC1001,2015-03-04,collision,0,1,ALPHA\n"
    ",2016-01-01,fire,0,0,\n"
    "MC1003,not-a-date,fire,0,0,CHARLIE\n"
)


@pytest.fixture(scope="module")
def receipt():
    spec = importlib.util.spec_from_file_location("validate_misle_receipt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network use in an offline test")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def csv_file(tmp_path):
    path = tmp_path / "misle.csv"
    path.write_text(CSV_TEXT, encoding="utf-8")
    return path


def _run(receipt, csv_file, tmp_path, **kwargs):
    return receipt.validate_receipt(
        csv_file,
        "synthetic test extract",
        tmp_path / "out" / "misle.db",
        tmp_path / "out" / "summary.json",
        **kwargs,
    )


def test_readback_counts_ids_and_dates(receipt, csv_file, tmp_path):
    before = csv_file.read_bytes()
    summary = _run(receipt, csv_file, tmp_path)

    assert summary["status"] == "pass", summary["problems"]
    assert summary["input_rows"] == 5
    assert summary["accepted_ids"] == ["MC1001", "MC1002"]
    assert summary["stored_records"] == 2
    assert summary["importer"]["imported"] == 2
    assert summary["importer"]["duplicates"] == 1  # MC1001 repeated in the file
    assert summary["importer"]["skipped"] == 2  # blank case number, bad date
    assert summary["first_incident_date"] == "2015-03-04"
    assert summary["last_incident_date"] == "2016-07-19"
    assert summary["coverage"] == "unknown"
    assert csv_file.read_bytes() == before
    import hashlib

    assert summary["input_sha256"] == hashlib.sha256(before).hexdigest()
    on_disk = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert on_disk == json.loads(json.dumps(summary))
    import sqlite3

    with sqlite3.connect(tmp_path / "out" / "misle.db") as db:
        stored = db.execute(
            "SELECT source_incident_id, incident_date FROM incidents ORDER BY 1"
        ).fetchall()
    assert stored == [("MC1001", "2015-03-04"), ("MC1002", "2016-07-19")]


def test_expected_count_sets_coverage(receipt, csv_file, tmp_path):
    assert _run(receipt, csv_file, tmp_path, expected_rows=5)["coverage"] == "complete"


def test_short_file_against_expected_count_fails(receipt, csv_file, tmp_path):
    summary = _run(receipt, csv_file, tmp_path, expected_rows=9)
    assert summary["status"] == "fail"
    assert summary["coverage"] == "incomplete"


@pytest.mark.parametrize("which", ["database", "summary"])
def test_existing_destination_is_refused_unchanged(receipt, csv_file, tmp_path, which):
    out = tmp_path / "out"
    out.mkdir()
    target = out / ("misle.db" if which == "database" else "summary.json")
    target.write_bytes(b"keep me")
    with pytest.raises(receipt.ReceiptError, match="overwrite"):
        _run(receipt, csv_file, tmp_path)
    assert target.read_bytes() == b"keep me"


@pytest.mark.parametrize(
    "name, payload",
    [
        ("misle.accdb", b"\x00\x01Standard ACE DB"),
        ("misle.xlsx", b"PK\x03\x04rest"),
        ("misle.csv", b"PK\x03\x04zip named csv"),
        ("misle.csv", b""),
    ],
)
def test_unsupported_input_creates_no_output(receipt, tmp_path, name, payload):
    path = tmp_path / name
    path.write_bytes(payload)
    with pytest.raises(receipt.ReceiptError):
        _run(receipt, path, tmp_path)
    assert not (tmp_path / "out").exists()


def test_cli_exit_codes(receipt, csv_file, tmp_path):
    out = tmp_path / "cli"
    args = ["--input", str(csv_file), "--source", "synthetic"]
    ok = receipt.main(
        args + ["--database", str(out / "a.db"), "--summary", str(out / "a.json")]
    )
    short = receipt.main(
        args
        + ["--database", str(out / "b.db"), "--summary", str(out / "b.json")]
        + ["--expected-rows", "6"]
    )
    refused = receipt.main(
        args + ["--database", str(out / "a.db"), "--summary", str(out / "c.json")]
    )
    assert (ok, short, refused) == (0, 1, 2)
    assert json.loads((out / "b.json").read_text())["status"] == "fail"
