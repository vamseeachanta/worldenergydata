"""Rebuild of current/wells/well_data.csv from BSEE's borehole file (synthetic input)."""

from __future__ import annotations

import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "rebuild_well_data", ROOT / "scripts/bsee/rebuild_well_data.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

HEADER = module.REQUIRED + ["EXTRA"]


def make_zip(rows: list[list[str]], header: list[str] = HEADER) -> bytes:
    lines = [",".join(f'"{c}"' for c in header)]
    lines += [",".join(f'"{c}"' for c in row) for row in rows]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr(module.MEMBER, "\n".join(lines) + "\n")
    return stream.getvalue()


def row(well: str) -> list[str]:
    return [well] + [f"v{i}" for i in range(len(HEADER) - 1)]


def test_rebuild_keeps_every_row_and_column():
    data, count, header = module.rebuild(make_zip([row("1001"), row("1002")]))
    frame = pd.read_csv(io.BytesIO(data), dtype=str)
    assert count == 2 and header == HEADER
    assert list(frame.columns) == HEADER
    assert frame["API_WELL_NUMBER"].tolist() == ["1001", "1002"]


def test_rebuild_refuses_repeated_well_number():
    with pytest.raises(ValueError, match="twice"):
        module.rebuild(make_zip([row("1001"), row("1001")]))


def test_rebuild_refuses_empty_well_number():
    with pytest.raises(ValueError, match="no well number"):
        module.rebuild(make_zip([row("1001"), row("")]))


def test_rebuild_refuses_missing_column_and_empty_file():
    with pytest.raises(ValueError, match="lacks columns"):
        module.rebuild(make_zip([["1"]], header=["API_WELL_NUMBER"]))
    with pytest.raises(ValueError, match="no rows"):
        module.rebuild(make_zip([]))


def test_main_writes_table_and_manifest(tmp_path: Path):
    source = tmp_path / "b.zip"
    source.write_bytes(make_zip([row("1001")]))
    assert module.main(["--zip", str(source), "--out", str(tmp_path / "out")]) == 0
    manifest = json.loads((tmp_path / "out/well_data.manifest.json").read_text())
    assert manifest["rows"] == 1
    assert manifest["source_url"].startswith("https://www.data.bsee.gov/")
    assert len(manifest["table_sha256"]) == 64


def test_committed_table_matches_its_manifest():
    import hashlib

    wells = ROOT / "data/modules/bsee/current/wells"
    manifest = json.loads((wells / "well_data.manifest.json").read_text())
    table = (wells / "well_data.csv").read_bytes()
    assert hashlib.sha256(table).hexdigest() == manifest["table_sha256"]
    frame = pd.read_csv(wells / "well_data.csv", usecols=["API_WELL_NUMBER"])
    assert len(frame) == manifest["rows"]
    assert frame["API_WELL_NUMBER"].is_unique
