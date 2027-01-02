"""Tests for Oklahoma OCC source manifesting (#740)."""

import hashlib
import io
import json
from datetime import timedelta
from unittest.mock import MagicMock
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
import yaml
from openpyxl import Workbook

from worldenergydata.modules.state_regulators.oklahoma_occ.parsers import (
    CORE_COLUMNS,
    build_pressure_observations,
    read_completion_workbook,
)
from worldenergydata.modules.state_regulators.oklahoma_occ.pipeline import (
    download_source,
    load_config,
    run_pipeline,
    write_manifest,
)


def test_load_config_reads_yaml(tmp_path):
    config_path = tmp_path / "oklahoma_occ.yml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "storage": {
                    "base_dir": str(tmp_path / "oklahoma_occ"),
                    "raw_dir": "raw",
                },
                "sources": {
                    "completion_dictionary": {
                        "url": "https://example.test/dictionary.xlsx",
                        "raw_path": "dictionary.xlsx",
                        "refresh": "occasional",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config["storage"]["raw_dir"] == "raw"
    assert config["sources"]["completion_dictionary"]["raw_path"] == "dictionary.xlsx"


def _workbook_bytes(*, completion=False):
    book = Workbook()
    if completion:
        book.active.append(sorted(CORE_COLUMNS))
        book.active.append(["3500323456", "01", 1000, 1500, "2020-01-01"])
    else:
        book.active.append(["Test_Date"])
        book.active.append(["2020-01-01"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def test_download_source_writes_bytes_and_response_metadata(tmp_path, monkeypatch):
    payload = _workbook_bytes()

    class FakeResponse:
        status = 200
        headers = {"Last-Modified": "Tue, 26 Aug 2025 15:33:40 GMT", "ETag": "abc"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, size=-1):
            if self._used:
                return b""
            self._used = True
            return payload

        def __init__(self):
            self._used = False

    def fake_urlopen(url, timeout):
        assert url == "https://example.test/dictionary.xlsx"
        assert timeout == 120
        return FakeResponse()

    monkeypatch.setattr(
        "worldenergydata.modules.state_regulators.oklahoma_occ.pipeline.urlopen",
        fake_urlopen,
    )
    destination = tmp_path / "raw" / "dictionary.xlsx"

    metadata = download_source("https://example.test/dictionary.xlsx", destination)

    assert destination.read_bytes() == payload
    assert metadata["url"] == "https://example.test/dictionary.xlsx"
    assert metadata["path"] == str(destination)
    assert metadata["size_bytes"] == len(payload)
    assert metadata["sha256"] == hashlib.sha256(payload).hexdigest()
    assert metadata["last_modified"] == "Tue, 26 Aug 2025 15:33:40 GMT"
    assert metadata["etag"] == "abc"


def test_write_manifest_records_source_hashes_and_refresh(tmp_path):
    base_dir = tmp_path / "oklahoma_occ"
    raw_dir = base_dir / "raw"
    raw_dir.mkdir(parents=True)
    workbook = raw_dir / "completions.xlsx"
    dictionary = raw_dir / "dictionary.xlsx"
    workbook.write_bytes(b"workbook")
    dictionary.write_bytes(b"dictionary")
    config = {
        "storage": {"raw_dir": "raw"},
        "sources": {
            "completion_workbook": {
                "url": "https://example.test/completions.xlsx",
                "raw_path": "completions.xlsx",
                "refresh": "daily",
            },
            "completion_dictionary": {
                "url": "https://example.test/dictionary.xlsx",
                "raw_path": "dictionary.xlsx",
                "refresh": "occasional",
            },
        },
    }

    manifest = write_manifest(config, base_dir, downloads=[])

    assert set(manifest) == {"completion_workbook", "completion_dictionary"}
    assert manifest["completion_workbook"]["source_url"] == (
        "https://example.test/completions.xlsx"
    )
    assert manifest["completion_workbook"]["size_bytes"] == len(b"workbook")
    assert (
        manifest["completion_workbook"]["sha256"]
        == hashlib.sha256(b"workbook").hexdigest()
    )
    assert manifest["completion_workbook"]["refresh"] == "daily"
    assert "manifest_written_at" in manifest["completion_workbook"]
    written = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    assert written == manifest


@pytest.mark.parametrize("end", [TimeoutError(), b""])
def test_incomplete_download_preserves_workbook(tmp_path, monkeypatch, end):
    destination = tmp_path / "existing.xlsx"
    Workbook().save(destination)
    original = destination.read_bytes()
    response = MagicMock()
    response.__enter__.return_value = response
    response.headers = {"Content-Length": "1000"}
    response.read.side_effect = [b"part", end]
    monkeypatch.setattr(
        "worldenergydata.modules.state_regulators.oklahoma_occ.pipeline.urlopen",
        lambda url, timeout: response,
    )
    with pytest.raises(OSError):
        download_source("https://example.test/completions.xlsx", destination)
    assert destination.read_bytes() == original
    assert list(tmp_path.iterdir()) == [destination]


URLOPEN = "worldenergydata.modules.state_regulators.oklahoma_occ.pipeline.urlopen"


def _serve(monkeypatch, body, status=200, headers=None):
    response = MagicMock()
    response.__enter__.return_value = response
    response.status = status
    response.headers = headers or {}
    response.read.side_effect = [body, b""]
    calls = []
    monkeypatch.setattr(URLOPEN, lambda url, timeout: calls.append(url) or response)
    return calls


@pytest.fixture
def existing(tmp_path):
    destination = tmp_path / "existing.xlsx"
    book = Workbook()
    book.active.append(sorted(CORE_COLUMNS) + ["True_Vertical_Depth"])
    book.active.append(["3500323456", "01", 1000, 1500, "2020-01-01", 5000])
    book.save(destination)
    assert len(read_completion_workbook(destination)) == 1
    return destination


@pytest.mark.parametrize("column", sorted(CORE_COLUMNS))
@pytest.mark.parametrize("damage", ["missing", "duplicate"])
def test_bad_completion_header_preserves_observation(
    existing, monkeypatch, column, damage
):
    config = load_config("config/oklahoma_occ.yml")
    url = config["sources"]["completion_workbook"]["url"]
    original = existing.read_bytes()
    incoming = read_completion_workbook(existing)
    if damage == "missing":
        incoming = incoming.drop(columns=column)
    else:
        incoming.insert(len(incoming.columns), column, None, allow_duplicates=True)
    buffer = io.BytesIO()
    incoming.to_excel(buffer, index=False)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError, match=column):
        download_source(url, existing)
    assert existing.read_bytes() == original
    observations = build_pressure_observations(
        read_completion_workbook(existing), config["pressure_observations"]
    )
    assert observations["gradient_psi_ft"].tolist() == [pytest.approx(0.30294)]


def test_pipeline_uses_source_keys_even_with_misleading_urls(tmp_path, monkeypatch):
    config = load_config("config/oklahoma_occ.yml")
    config["storage"]["base_dir"] = str(tmp_path)
    sources = config["sources"]
    sources["completion_dictionary"]["url"] = "https://example.test/data.xlsx"
    sources["completion_workbook"]["url"] = "https://example.test/dictionary.xlsx"
    config_path = tmp_path / "occ.yml"
    # Sorted keys put the dictionary first so both responses are exercised.
    config_path.write_text(yaml.safe_dump(config, sort_keys=True), encoding="utf-8")
    # A dictionary may contain the field names alone. A completion may not.
    dictionary = Workbook()
    dictionary.active.append(sorted(CORE_COLUMNS))
    buffer = io.BytesIO()
    dictionary.save(buffer)
    response = MagicMock()
    response.__enter__.return_value = response
    response.status = 200
    response.headers = {}
    response.read.side_effect = [buffer.getvalue(), b"", _workbook_bytes(), b""]
    monkeypatch.setattr(URLOPEN, lambda url, timeout: response)
    with pytest.raises(OSError, match="API_Number"):
        run_pipeline(config_path)
    raw = tmp_path / config["storage"]["raw_dir"]
    saved = raw / sources["completion_dictionary"]["raw_path"]
    assert saved.read_bytes() == buffer.getvalue()
    assert not (raw / sources["completion_workbook"]["raw_path"]).exists()


def _corrupt_member(workbook):
    """Same length, one byte changed inside the first member's data."""
    data = bytearray(workbook)
    data[60] ^= 0xFF
    return bytes(data)


@pytest.mark.parametrize(
    "case",
    [
        "partial_206",
        "short_200_no_length",
        "corrupt_member",
        "html_error",
        "bad_length",
    ],
)
def test_unusable_download_preserves_workbook(existing, monkeypatch, case):
    original = existing.read_bytes()
    total = len(original)
    responses = {
        # Review case: first four bytes of the workbook, HTTP 206, length 4.
        "partial_206": (
            original[:4],
            206,
            {"Content-Length": "4", "Content-Range": f"bytes 0-3/{total}"},
        ),
        "short_200_no_length": (original[:4], 200, {}),
        "corrupt_member": (_corrupt_member(original), 200, {}),
        "html_error": (
            b"<html><title>Service unavailable</title></html>",
            200,
            {"Content-Type": "text/html"},
        ),
        "bad_length": (original, 200, {"Content-Length": "abc"}),
    }
    _serve(monkeypatch, *responses[case])
    with pytest.raises(OSError):
        download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == original
    assert list(existing.parent.iterdir()) == [existing]


@pytest.mark.parametrize("damage", ["missing", "truncated", "empty"])
def test_unreadable_worksheet_preserves_workbook(existing, monkeypatch, damage):
    original = existing.read_bytes()
    buffer = io.BytesIO()
    with ZipFile(io.BytesIO(original)) as source, ZipFile(buffer, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                if damage == "missing":
                    continue
                if damage == "truncated":
                    data = data[: data.index(b"</sheetData>")]
                else:
                    start = data.index(b"<sheetData>")
                    end = data.index(b"</sheetData>")
                    data = data[:start] + b"<sheetData>" + data[end:]
            target.writestr(name, data)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError):
        download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == original


@pytest.mark.parametrize("cell", [b"", b"  "])
def test_blank_text_preserves_workbook(existing, monkeypatch, cell):
    original = existing.read_bytes()
    buffer = io.BytesIO()
    # Force an actual inline text element even for the empty string.
    with (
        ZipFile(io.BytesIO(_workbook_bytes())) as source,
        ZipFile(buffer, "w") as target,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                data = data.replace(b"Test_Date", cell).replace(b"2020-01-01", cell)
            target.writestr(name, data)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError, match="Empty active worksheet"):
        download_source("https://example.test/dictionary.xlsx", existing)
    assert existing.read_bytes() == original


@pytest.mark.parametrize("extra", [[], [None], ["   "], [None] * 7 + ["Notes"]])
def test_empty_completion_records_preserve_workbook(existing, monkeypatch, extra):
    original = existing.read_bytes()
    book = Workbook()
    book.active.append(
        sorted(CORE_COLUMNS) + ["True_Vertical_Depth", "Formation_Depth"]
    )
    if extra:
        book.active.append(extra)
    buffer = io.BytesIO()
    book.save(buffer)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError, match="completion record"):
        download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == original
    assert len(read_completion_workbook(existing)) == 1


def test_zero_in_last_active_sheet_is_data(existing, monkeypatch):
    book = Workbook()
    book.active.append(["Notes"])
    book.active = book.create_sheet("Dictionary")
    book.active.append(["  "])
    book.active.append([0])
    buffer = io.BytesIO()
    book.save(buffer)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    download_source("https://example.test/dictionary.xlsx", existing)
    assert existing.read_bytes() == payload


@pytest.mark.parametrize(
    "damage", ["missing_member", "wrong_relationship", "shared_target", "shared_id"]
)
def test_notes_cannot_replace_active_worksheet(existing, monkeypatch, damage):
    original = existing.read_bytes()
    book = Workbook()
    book.active.title = "Completions"
    book.active.append(["Test_Date"])
    book.create_sheet("Notes").append(["Read me"])
    complete = io.BytesIO()
    book.save(complete)
    buffer = io.BytesIO()
    with ZipFile(complete) as source, ZipFile(buffer, "w") as target:
        for name in source.namelist():
            if damage != "wrong_relationship" and name == "xl/worksheets/sheet1.xml":
                continue
            data = source.read(name)
            if damage == "wrong_relationship" and name == "xl/_rels/workbook.xml.rels":
                data = data.replace(b'/worksheet"', b'/styles"', 1)
            if damage == "shared_target" and name == "xl/_rels/workbook.xml.rels":
                data = data.replace(b"sheet1.xml", b"sheet2.xml")
            if damage == "shared_id" and name == "xl/workbook.xml":
                data = data.replace(b'r:id="rId1"', b'r:id="rId2"')
            target.writestr(name, data)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError):
        download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == original
    assert list(existing.parent.iterdir()) == [existing]


def test_complete_workbook_without_length_replaces(existing, monkeypatch):
    payload = _workbook_bytes(completion=True)
    _serve(monkeypatch, payload)
    metadata = download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == payload
    assert metadata["size_bytes"] == len(payload)


@pytest.mark.parametrize(
    "argument,value",
    [
        ("url", None),
        ("url", True),
        ("url", b"https://example.test/completions.xlsx"),
        ("url", "ftp://example.test/completions.xlsx"),
        ("url", "https://user:secret@example.test/completions.xlsx"),
        ("destination", True),
        ("destination", 5),
        ("destination", "completions.csv"),
        ("timeout", True),
        ("timeout", np.bool_(True)),
        ("timeout", 0),
        ("timeout", -1),
        ("timeout", float("nan")),
        ("timeout", float("inf")),
        ("timeout", np.int64(120)),
        ("timeout", np.timedelta64(120, "s")),
        ("timeout", timedelta(seconds=120)),
        ("timeout", complex(120, 0)),
        ("timeout", "120"),
        ("timeout", None),
        ("source_name", None),
        ("source_name", "dictionary"),
        ("source_name", True),
        ("source_name", np.bool_(False)),
        ("source_name", np.ma.masked),
        ("source_name", np.nan),
        ("source_name", np.int32(1)),
        ("source_name", np.timedelta64(1, "D")),
        ("source_name", timedelta(days=1)),
        ("source_name", np.datetime64("2020-01-01")),
        ("source_name", complex(1, 0)),
    ],
    ids=repr,
)
def test_download_input_domain_refused(existing, monkeypatch, argument, value):
    original = existing.read_bytes()
    calls = _serve(monkeypatch, _workbook_bytes(completion=True))
    arguments = {
        "url": "https://example.test/completions.xlsx",
        "destination": existing,
        "timeout": 120,
    }
    if argument == "destination" and isinstance(value, str):
        value = existing.parent / value  # never write outside tmp_path
    arguments[argument] = value
    with pytest.raises((TypeError, ValueError)):
        download_source(**arguments)
    assert calls == []
    assert existing.read_bytes() == original


@pytest.mark.parametrize("timeout", [30, 30.5, np.float64(30.0)], ids=repr)
def test_download_timeout_domain_accepted(existing, monkeypatch, timeout):
    payload = _workbook_bytes(completion=True)
    _serve(monkeypatch, payload)
    download_source("https://example.test/completions.xlsx", str(existing), timeout)
    assert existing.read_bytes() == payload


def test_stale_dimensions_keep_every_downloaded_row(existing, monkeypatch, tmp_path):
    """A stale <dimension ref="A1:G1"> must not hide the data row after download.

    Hand calculation: (1500 + 14.7) / 5000 = 0.30294 psi/ft.
    """
    completion = pd.DataFrame(
        {
            "API_Number": ["3500323456"],
            "Completion_No": ["01"],
            "Test_Date": ["2020-01-01"],
            "Shut_In_Pressure": [1500],
            "Flow_Tubing_Pressure": [1000],
            "True_Vertical_Depth": [5000],
            "Formation_Depth": [4500],
        }
    )
    source = tmp_path / "source.xlsx"
    completion.to_excel(source, index=False)
    buffer = io.BytesIO()
    with ZipFile(source) as original, ZipFile(buffer, "w") as target:
        for name in original.namelist():
            data = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                assert b'ref="A1:G2"' in data
                data = data.replace(b'ref="A1:G2"', b'ref="A1:G1"')
            target.writestr(name, data)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == payload
    settings = {
        "atmospheric_psi": 14.7,
        "test_type": "OCC Form 1002A initial completion test",
        "gradient_method": "completion_pressure_over_reference_depth_screening_only",
        "min_test_year": 2010,
        "max_test_year": 2026,
        "depth_priority": ["True_Vertical_Depth", "Formation_Depth"],
    }
    rows = read_completion_workbook(existing)
    observations = build_pressure_observations(rows, settings)
    assert observations["gradient_psi_ft"].tolist() == [pytest.approx(0.30294)]


_DEPTH_SETTINGS = {
    "atmospheric_psi": 14.7,
    "test_type": "OCC Form 1002A initial completion test",
    "gradient_method": "completion_pressure_over_reference_depth_screening_only",
    "min_test_year": 2010,
    "max_test_year": 2026,
    "depth_priority": ["True_Vertical_Depth", "Formation_Depth"],
}


def _hide_last_column(frame, tmp_path):
    """Write ``frame`` and shrink <dimension> by one column, as a stale ref."""
    source = tmp_path / "incoming.xlsx"
    frame.to_excel(source, index=False)
    last = chr(ord("A") + len(frame.columns) - 1)
    stale = chr(ord(last) - 1)
    buffer = io.BytesIO()
    with ZipFile(source) as original, ZipFile(buffer, "w") as target:
        for name in original.namelist():
            data = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                old = f'ref="A1:{last}2"'.encode()
                assert old in data
                data = data.replace(old, f'ref="A1:{stale}2"'.encode())
            target.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("duplicate", "keep_formation_depth"),
    [(None, True), (7500, True), (None, False)],
    ids=["blank", "7500ft", "blank-no-fallback"],
)
def test_duplicate_depth_header_preserves_workbook(
    tmp_path, monkeypatch, duplicate, keep_formation_depth
):
    """A second True_Vertical_Depth header must not replace the workbook.

    Without the check the reader keeps the last copy: 1514.7 / 4500 = 0.33660
    (blank, Formation_Depth fallback), 1514.7 / 7500 = 0.20196, or no
    observation at all. The kept workbook gives 1514.7 / 5000 = 0.30294 psi/ft.
    """
    completion = pd.DataFrame(
        {
            "API_Number": ["3500323456"],
            "Completion_No": ["01"],
            "Test_Date": ["2020-01-01"],
            "Shut_In_Pressure": [1500],
            "Flow_Tubing_Pressure": [1000],
            "True_Vertical_Depth": [5000],
            "Formation_Depth": [4500],
        }
    )
    if not keep_formation_depth:
        completion = completion.drop(columns="Formation_Depth")
    destination = tmp_path / "completions.xlsx"
    completion.to_excel(destination, index=False)
    original = destination.read_bytes()
    incoming = completion.copy()
    incoming.insert(
        len(incoming.columns),
        "True_Vertical_Depth",
        duplicate,
        allow_duplicates=True,
    )
    payload = _hide_last_column(incoming, tmp_path)
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    with pytest.raises(OSError, match="True_Vertical_Depth"):
        download_source("https://example.test/completions.xlsx", destination)
    assert destination.read_bytes() == original
    observations = build_pressure_observations(
        read_completion_workbook(destination), _DEPTH_SETTINGS
    )
    assert observations["gradient_psi_ft"].tolist() == [pytest.approx(0.30294)]
    # The reader refuses the same file if it arrives by another route.
    (tmp_path / "copy.xlsx").write_bytes(payload)
    with pytest.raises(ValueError, match="True_Vertical_Depth"):
        read_completion_workbook(tmp_path / "copy.xlsx")


def test_optional_depth_columns_stay_optional(existing, monkeypatch, tmp_path):
    """No depth column at all is still a valid workbook; it yields no gradient."""
    frame = read_completion_workbook(existing).drop(columns="True_Vertical_Depth")
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False)
    payload = buffer.getvalue()
    _serve(monkeypatch, payload, headers={"Content-Length": str(len(payload))})
    download_source("https://example.test/completions.xlsx", existing)
    assert existing.read_bytes() == payload
    rows = read_completion_workbook(existing)
    assert "True_Vertical_Depth" not in rows
    assert build_pressure_observations(rows, _DEPTH_SETTINGS).empty
