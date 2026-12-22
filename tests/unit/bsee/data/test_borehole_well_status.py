"""bsee_well_status: single-well lookup, MCP wrapper and bundled snapshot (issue 2380)."""

import hashlib
import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest

from worldenergydata.bsee.borehole_status import (
    WELL_STATUS_INPUT_SCHEMA,
    load_boreholes,
    load_well_status_snapshot,
    load_well_status_snapshot_dir,
    mcp_tool,
    well_status,
    write_well_status_snapshot,
)

ROOT = Path(__file__).resolve().parents[4]
SAMPLE = ROOT / "tests/fixtures/bsee/borehole_status/5010_sample.txt"
MASKED = ROOT / "tests/fixtures/bsee/borehole_status/5010_masked.txt"
CASES = ROOT / "tests/fixtures/mcp/bsee_well_status.json"


def rows():
    return load_boreholes(io.StringIO(SAMPLE.read_text()))


def cases():
    return json.loads(CASES.read_text(encoding="utf-8"))


def test_fixture_row_round_trips_through_the_tool():
    bores = well_status("608124005900", rows())
    assert len(bores) == 1
    bore = bores[0]
    # Values straight from the first row of 5010_sample.txt.
    assert bore["api12"] == "608124005900"
    assert bore["status_code"] == "COM"
    assert bore["status_meaning"] == "Borehole completed"
    assert bore["spud_date"] == "2013-02-24"
    assert bore["total_depth_date"] == "2026-02-07"
    assert bore["status_date"] == "2026-05-15"
    assert bore["water_depth_ft"] == 5189
    assert bore["measured_depth_ft"] == 23217
    assert bore["true_vertical_depth_ft"] == 21452
    assert bore["bottom_lease"] == "G16942"
    assert (bore["surface_area"], bore["surface_block"]) == ("WR", "0029")
    assert bore["surface_latitude"] == pytest.approx(26.932543)
    assert bore["surface_longitude"] == pytest.approx(-90.520195)
    assert bore["masked_in_source"] == []


def test_ten_digit_api_returns_every_bore_under_it():
    bores = well_status("6081240059", rows())
    assert [b["api12"] for b in bores] == ["608124005900"]
    assert well_status("6081240020", rows())[0]["status_code"] == "ST"


def test_source_masks_become_null_and_are_listed():
    masked = load_boreholes(io.StringIO(MASKED.read_text()))
    bore = well_status("177034089400", masked)[0]
    assert bore["masked_in_source"] == ["BH Total MD", "True Vertical Depth"]
    assert bore["measured_depth_ft"] is None
    assert bore["true_vertical_depth_ft"] is None
    assert bore["spud_date"] is None
    assert bore["water_depth_ft"] == 52


@pytest.mark.parametrize(
    "api", ["60812400590", "6081240059001", "60812400590A", 608124005900, ""]
)
def test_malformed_api_is_refused(api):
    result = mcp_tool({"api": api}, rows=rows(), source={})
    assert result["error"]["field"] == "api"
    assert "bores" not in result
    with pytest.raises(ValueError):
        well_status(api, rows())


def test_missing_and_unknown_fields_are_refused_by_name():
    assert mcp_tool({}, rows=rows(), source={})["error"]["field"] == "api"
    extra = mcp_tool({"api": "608124005900", "depth": 1}, rows=rows(), source={})
    assert extra["error"]["field"] == "depth"
    assert mcp_tool([], rows=rows(), source={})["error"]["field"] == "payload"


def test_unknown_api_is_not_found_not_empty_success():
    result = mcp_tool({"api": "608124999999"}, rows=rows(), source={"x": 1})
    assert result["found"] is False
    assert result["bores"] == []
    assert "not found" in result["message"]
    assert result["source"] == {"x": 1}


def test_validator_agrees_with_json_schema():
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(WELL_STATUS_INPUT_SCHEMA)
    for payload in (
        {"api": "608124005900"},
        {"api": "6081240059"},
        {"api": "60812400590"},
        {"api": 1},
        {},
        {"api": "608124005900", "x": 1},
    ):
        problem = mcp_tool(payload, rows=rows(), source={}).get("error")
        assert validator.is_valid(payload) == (problem is None), payload


def test_parity_cases_match_the_tool():
    fixture = cases()
    for case in fixture["cases"]:
        result = mcp_tool(case["input"], rows=rows(), source=fixture["source"])
        assert result == case["expected"], case["name"]


def test_snapshot_round_trip(tmp_path):
    stream = io.StringIO()
    assert write_well_status_snapshot(rows(), stream) == 5
    stream.seek(0)
    again = load_well_status_snapshot(stream)
    for api in ("608124005900", "012032016500"):
        assert well_status(api, again) == well_status(api, rows())


def _build_module():
    path = ROOT / "scripts/bsee/build_well_status_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_well_status_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_script_writes_csv_and_sidecar(tmp_path):
    archive = tmp_path / "5010delimit.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("5010.txt", SAMPLE.read_text())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = tmp_path / "source_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "file": "5010delimit.zip",
                        "sha256": digest,
                        "source_url": "https://www.data.bsee.gov/Well/Files/5010delimit.zip",
                        "retrieved_at_utc": "2026-12-18T20:00:52+00:00",
                        "terms": "Working database",
                        "terms_url": "https://www.data.bsee.gov/x",
                    }
                ]
            }
        )
    )
    out = tmp_path / "snap"
    sidecar = _build_module().build(archive, manifest, out)
    assert sidecar["rows"] == 5
    assert sidecar["source"]["archive_sha256"] == digest
    loaded, source = load_well_status_snapshot_dir(out)
    assert source["retrieved_utc"] == "2026-12-18T20:00:52+00:00"
    assert well_status("608124005900", loaded) == well_status("608124005900", rows())
    (out / "well_status.csv").write_text("tampered")
    with pytest.raises(ValueError, match="digest"):
        load_well_status_snapshot_dir(out)


def test_build_script_refuses_unrecorded_archive(tmp_path):
    archive = tmp_path / "5010delimit.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("5010.txt", SAMPLE.read_text())
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"files": []}))
    with pytest.raises(ValueError, match="not in"):
        _build_module().build(archive, manifest, tmp_path / "o")


def _recorded_archive(tmp_path):
    archive = tmp_path / "5010delimit.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("5010.txt", SAMPLE.read_text())
    manifest = tmp_path / "source_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "file": "5010delimit.zip",
                        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                        "source_url": "https://www.data.bsee.gov/Well/Files/5010delimit.zip",
                        "retrieved_at_utc": "2026-12-18T20:00:52+00:00",
                        "terms": "Working database",
                        "terms_url": "https://www.data.bsee.gov/x",
                    }
                ]
            }
        )
    )
    return archive, manifest


def _previous_outputs(out):
    out.mkdir()
    (out / "well_status.csv").write_bytes(b"previous csv\n")
    (out / "well_status.json").write_bytes(b"previous json\n")
    return {
        name: (out / name).read_bytes()
        for name in ("well_status.csv", "well_status.json")
    }


def test_build_script_refuses_archive_changed_mid_build(tmp_path, monkeypatch):
    """Issue 1048: a source change between render and publication fails the build."""
    from worldenergydata.common.input_snapshot import InputIntegrityError

    archive, manifest = _recorded_archive(tmp_path)
    out = tmp_path / "snap"
    before = _previous_outputs(out)
    module = _build_module()
    real_write = module.write_well_status_snapshot

    def write_then_mutate(rows, stream):
        count = real_write(rows, stream)
        archive.write_bytes(archive.read_bytes() + b"changed")
        return count

    monkeypatch.setattr(module, "write_well_status_snapshot", write_then_mutate)
    with pytest.raises(InputIntegrityError) as error:
        module.build(archive, manifest, out)
    assert (error.value.reason, error.value.identity) == ("changed", "archive")
    assert {name: (out / name).read_bytes() for name in before} == before


def test_build_script_checks_the_manifest_before_opening_the_archive(
    tmp_path, monkeypatch
):
    """Issue 1048: an unrecorded archive is refused before extraction; outputs kept."""
    archive, _ = _recorded_archive(tmp_path)
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"files": []}))
    out = tmp_path / "snap"
    before = _previous_outputs(out)
    module = _build_module()

    def must_not_open(_):
        raise AssertionError("archive opened before its digest was checked")

    monkeypatch.setattr(module, "load_archive", must_not_open)
    with pytest.raises(ValueError, match="5010delimit.zip sha256 .* is not in m.json"):
        module.build(archive, manifest, out)
    assert {name: (out / name).read_bytes() for name in before} == before


def test_build_script_publishes_the_digests_of_the_parsed_bytes(tmp_path):
    archive, manifest = _recorded_archive(tmp_path)
    out = tmp_path / "snap"
    sidecar = _build_module().build(archive, manifest, out)
    raw = (out / "well_status.csv").read_bytes()
    assert sidecar["csv_sha256"] == hashlib.sha256(raw).hexdigest()
    assert (
        sidecar["source"]["archive_sha256"]
        == hashlib.sha256(archive.read_bytes()).hexdigest()
    )
    assert json.loads((out / "well_status.json").read_text(encoding="utf-8")) == sidecar
