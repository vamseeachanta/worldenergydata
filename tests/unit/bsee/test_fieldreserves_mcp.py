"""bsee_field_reserves: field lookup, MCP wrapper, parity cases, snapshot (issue 2381)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from tests.unit.bsee.fieldreserves_helpers import history_archive
from worldenergydata.bsee.fieldreserves_loader import (
    FIELD_RESERVES_INPUT_SCHEMA,
    field_reserves,
    load_field_reserves_snapshot,
    load_history,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "tests/fixtures/mcp/bsee_field_reserves.json"
RETRIEVED = "2026-10-11T00:00:00Z"


@pytest.fixture(scope="module")
def history():
    return load_history(history_archive(), retrieved_utc=RETRIEVED)


def _call(payload, history):
    return mcp_tool(payload, history=history, source={"s": 1})


def test_code_and_name_give_the_same_result(history):
    by_code = _call({"field": "ZZ001"}, history)
    by_name = _call({"field": " zz 001 "}, history)
    assert {k: v for k, v in by_code.items() if k != "query"} == {
        k: v for k, v in by_name.items() if k != "query"
    }


def test_latest_estimate_and_history(history):
    # Values from tests/fixtures/bsee/fieldreserves/synthetic_history.csv.
    result = _call({"field": "ZZ001"}, history)
    assert result["field_code"] == "ZZ001"
    assert result["discovery_year"] == 2020
    assert result["as_of_year"] == 2023
    assert result["field_class"] == "PDP"
    assert result["original_oil_mmbbl"] == pytest.approx(120 / 1e6)
    assert result["original_gas_bcf"] == pytest.approx(560 / 1e6)
    assert result["remaining_oil_mmbbl"] == pytest.approx(100 / 1e6)
    assert result["remaining_gas_bcf"] == pytest.approx(448 / 1e6)
    assert [h["year"] for h in result["history"]] == [2022, 2023]
    assert result["history"][0]["remaining_gas_mcf"] == 504
    assert result["source"] == {"s": 1}
    assert result["version"] == "1.0.0"


def test_ambiguous_name_lists_the_candidates(history):
    result = _call({"field": "zz00"}, history)
    assert result["error"]["field"] == "field"
    assert result["error"]["candidates"] == ["ZZ001", "ZZ002"]
    assert result["error"]["candidate_count"] == 2
    assert "found" not in result and "history" not in result


def test_unknown_field_is_refused_not_empty(history):
    result = _call({"field": "QQ123"}, history)
    assert result["error"]["candidates"] == []
    assert "No field QQ123" in result["error"]["message"]
    assert field_reserves("QQ123", history)["found"] is False


@pytest.mark.parametrize(
    "payload,field",
    [
        ({}, "field"),
        ({"field": ""}, "field"),
        ({"field": 807}, "field"),
        ({"field": "MC80700"}, "field"),
        ({"field": "807"}, "field"),
        ({"field": "MC807", "year": 2024}, "year"),
    ],
)
def test_bad_input_is_refused_by_field(history, payload, field):
    assert _call(payload, history)["error"]["field"] == field


def test_non_object_payload_is_refused(history):
    assert _call("MC807", history)["error"]["field"] == "payload"


def test_validator_agrees_with_json_schema(history):
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(FIELD_RESERVES_INPUT_SCHEMA)
    for payload in (
        {"field": "ZZ001"},
        {"field": "zz 001"},
        {"field": "BA001A"},
        {"field": "ZZ"},
        {"field": "807"},
        {"field": 1},
        {},
        {"field": "ZZ001", "x": 1},
    ):
        error = _call(payload, history).get("error")
        schema_refusal = error is not None and "candidates" not in error
        assert validator.is_valid(payload) != schema_refusal, payload


def test_parity_cases_match_the_tool(history):
    fixture = json.loads(CASES.read_text(encoding="utf-8"))
    for case in fixture["cases"]:
        result = mcp_tool(case["input"], history=history, source=fixture["source"])
        assert json.loads(json.dumps(result)) == case["expected"], case["name"]


def _build_module():
    path = ROOT / "scripts/bsee/build_field_reserves_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_field_reserves", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifest(tmp_path, body):
    path = tmp_path / "manifest.json"
    path.write_text(
        json.dumps(
            {
                "terms_quote": "This data is not for navigational use.",
                "terms_url": "https://www.data.boem.gov/terms",
                "records": [
                    {
                        "sha256": hashlib.sha256(body).hexdigest(),
                        "source_url": "https://www.data.boem.gov/Hist.zip",
                        "retrieved_utc": RETRIEVED,
                    }
                ],
            }
        )
    )
    return path


def test_snapshot_round_trip_and_digest_check(tmp_path, history):
    body = history_archive()
    archive = tmp_path / "Hist.zip"
    archive.write_bytes(body)
    out = tmp_path / "snap"
    sidecar = _build_module().build(archive, _manifest(tmp_path, body), out)
    assert sidecar["rows"] == 3 and sidecar["fields"] == 2
    snapshot, source = load_field_reserves_snapshot(out)
    assert source["retrieved_utc"] == RETRIEVED
    for code in ("ZZ001", "ZZ002"):
        assert field_reserves(code, snapshot) == field_reserves(code, history)
    (out / "field_reserves_history.csv").write_text("tampered")
    with pytest.raises(ValueError, match="digest"):
        load_field_reserves_snapshot(out)


def test_snapshot_refuses_unrecorded_archive(tmp_path):
    archive = tmp_path / "Hist.zip"
    archive.write_bytes(history_archive())
    with pytest.raises(ValueError, match="not in"):
        _build_module().build(archive, _manifest(tmp_path, b"other"), tmp_path / "o")


def _previous_outputs(out):
    names = ("field_reserves_history.csv", "field_reserves_history.json")
    out.mkdir()
    for name in names:
        (out / name).write_bytes(b"previous " + name.encode() + b"\n")
    return {name: (out / name).read_bytes() for name in names}


def test_snapshot_refuses_archive_changed_mid_build(tmp_path, monkeypatch):
    """Issue 1048: a source change between render and publication fails the build."""
    from worldenergydata.common.input_snapshot import InputIntegrityError

    body = history_archive()
    archive = tmp_path / "Hist.zip"
    archive.write_bytes(body)
    manifest = _manifest(tmp_path, body)
    out = tmp_path / "snap"
    before = _previous_outputs(out)
    module = _build_module()
    real_write = module.write_field_reserves_snapshot

    def write_then_mutate(history):
        raw = real_write(history)
        manifest.write_text(manifest.read_text() + " ")
        return raw

    monkeypatch.setattr(module, "write_field_reserves_snapshot", write_then_mutate)
    with pytest.raises(InputIntegrityError) as error:
        module.build(archive, manifest, out)
    assert (error.value.reason, error.value.identity) == ("changed", "manifest")
    assert {name: (out / name).read_bytes() for name in before} == before


def test_snapshot_checks_the_manifest_before_parsing(tmp_path, monkeypatch):
    """Issue 1048: an unrecorded archive is refused before parsing; outputs kept."""
    archive = tmp_path / "Hist.zip"
    archive.write_bytes(history_archive())
    out = tmp_path / "snap"
    before = _previous_outputs(out)
    module = _build_module()

    def must_not_parse(*_, **__):
        raise AssertionError("archive parsed before its digest was checked")

    monkeypatch.setattr(module, "load_history", must_not_parse)
    with pytest.raises(ValueError, match="not in manifest.json"):
        module.build(archive, _manifest(tmp_path, b"other"), out)
    assert {name: (out / name).read_bytes() for name in before} == before


def test_snapshot_publishes_the_digests_of_the_parsed_bytes(tmp_path):
    body = history_archive()
    archive = tmp_path / "Hist.zip"
    archive.write_bytes(body)
    out = tmp_path / "snap"
    sidecar = _build_module().build(archive, _manifest(tmp_path, body), out)
    raw = (out / "field_reserves_history.csv").read_bytes()
    assert sidecar["csv_sha256"] == hashlib.sha256(raw).hexdigest()
    assert sidecar["source"]["archive_sha256"] == hashlib.sha256(body).hexdigest()
    saved = (out / "field_reserves_history.json").read_text(encoding="utf-8")
    assert json.loads(saved) == json.loads(json.dumps(sidecar))
