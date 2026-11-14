"""Regressions for the second-provider review at e077e96f."""

import io
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from scripts.ingest import bsee_binary_formats as formats
from scripts.ingest.bsee_binary_ingest import ingest
from scripts.ingest.bsee_ingest_manifest import preserve_ingest_entries
from tests.bsee_ingest_support import workspace, write_zip

__all__ = ["workspace"]


def test_catalog_loads_by_file_location_in_fresh_interpreter(tmp_path):
    (tmp_path / "data/modules").mkdir(parents=True)
    script = Path(__file__).resolve().parents[1] / "scripts/generate_catalog.py"
    probe = """
import importlib.util
import sys
from pathlib import Path

before = list(sys.path)
spec = importlib.util.spec_from_file_location("catalog_generator", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
catalog = module.generate_catalog(Path(sys.argv[2]), dry_run=True)
assert catalog["total_datasets"] == 0
assert sys.path == before
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", probe, str(script), str(tmp_path)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("separator", ["/", "\\"])
def test_manifest_replaces_scanned_export_across_path_separators(workspace, separator):
    source, project, current = workspace
    write_zip(source, "bin/war/raw.zip", {"table.txt": "ID\n01\n"})
    record = ingest(source, project, current, ["war"], date(2026, 11, 13))[0]
    other = {"path": f"data{separator}modules{separator}bsee{separator}other.csv"}
    schema = {
        "datasets": [
            {
                "path": record["path"].replace("/", separator),
                "size_bytes": record["size_bytes"],
            },
            other,
        ]
    }
    for _ in range(2):
        preserve_ingest_entries(schema, project / "data/modules/bsee", project)
        assert len(schema["datasets"]) == 2
        assert schema["datasets"][0] == other
        actual = schema["datasets"][1]
        assert actual["path"] == record["path"]
        assert actual["source_sha256"] == record["source_sha256"]
        assert actual["availability"] == "present"
        assert (
            sum(r.get("size_bytes", 0) for r in schema["datasets"])
            == record["size_bytes"]
        )


@pytest.mark.parametrize("body", [b"\xc3", b"\xef\xbb\xbf\xc3"])
def test_truncated_utf8_only_source_reports_decode_error(body):
    with pytest.raises(UnicodeDecodeError):
        list(formats.text_chunks(io.BytesIO(body), "table", 1, "utf-8"))


def test_manifest_stores_portable_measurements_while_catalog_counts_local_bytes(
    workspace,
):
    source, project, current = workspace
    write_zip(source, "bin/war/raw.zip", {"table.txt": "ID\n01\n"})
    record = ingest(source, project, current, ["war"], date(2026, 11, 13))[0]
    manifest = project / "data/modules/bsee/war/ingest_manifest.json"
    measured = json.loads(manifest.read_text())["datasets"][0]
    assert measured["availability"] == "missing"
    assert measured["size_bytes"] == 0
    assert measured["measured_size_bytes"] == record["size_bytes"] > 0
    assert measured["source_sha256"] == record["source_sha256"]
    assert measured["sha256"] == record["sha256"]
    assert record["availability"] == "present"
    schema = {"datasets": []}
    before = manifest.read_bytes()
    preserve_ingest_entries(schema, project / "data/modules/bsee", project)
    assert schema["datasets"][0]["size_bytes"] == record["size_bytes"]
    assert schema["datasets"][0]["availability"] == "present"
    (project / record["path"]).unlink()
    preserve_ingest_entries(schema, project / "data/modules/bsee", project)
    assert schema["datasets"][0]["size_bytes"] == 0
    assert schema["datasets"][0]["availability"] == "missing"
    assert manifest.read_bytes() == before
