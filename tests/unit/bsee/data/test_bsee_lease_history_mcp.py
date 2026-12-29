"""bsee_lease_history MCP tool: wrapper, refusals, parity cases, snapshot (issue 2379)."""

import hashlib
import json
import os
import zipfile
from pathlib import Path

import pytest

from worldenergydata.bsee.boem_lease_history import (
    LEASE_HISTORY_INPUT_SCHEMA,
    MEMBER_COLUMNS,
    SNAPSHOT_SIDECAR,
    BoemLeaseSource,
    lease_history,
    load_lease_history_snapshot,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "tests/fixtures/bsee/boem_raw"
CASES = ROOT / "tests/fixtures/mcp/bsee_lease_history.json"
PROVENANCE = {"retrieved_utc": "2026-11-14"}


@pytest.fixture(scope="module")
def source():
    return BoemLeaseSource(FIXTURES)


def _call(payload, source):
    return mcp_tool(payload, source=source, provenance=PROVENANCE)


def _expected_rows(frame):
    out = []
    for record in frame.astype(object).to_dict("records"):
        row = {}
        for key, value in record.items():
            if value is None or value is __import__("pandas").NA:
                row[key] = None
            elif hasattr(value, "isoformat"):
                row[key] = value.isoformat()
            elif hasattr(value, "item"):
                row[key] = value.item()
            else:
                row[key] = value
        out.append(row)
    return out


def test_lease_query_returns_the_function_rows(source):
    result = _call({"lease": "OCS-G 28148"}, source)
    assert result["rows"] == _expected_rows(lease_history("G28148", source=source))
    assert result["leases"] == ["G28148"]
    assert result["source"] == PROVENANCE
    assert result["version"] == "1.1.0"


def test_block_query_returns_the_function_rows(source):
    result = _call({"area": "mc", "block": 252}, source)
    assert result["rows"] == _expected_rows(lease_history("MC", 252, source=source))
    assert result["query"] == {"area": "MC", "block": 252}
    assert len(result["leases"]) > 1
    dated = [r["event_date"] for r in result["rows"] if r["event_date"]]
    assert dated == sorted(dated)


def test_unknown_block_and_lease_are_refused_with_a_message(source):
    block = _call({"area": "MC", "block": 9999}, source)
    assert block["error"] == {"field": "block", "message": "No lease found on MC 9999"}
    lease = _call({"lease": "G99999"}, source)
    assert lease["error"]["field"] == "lease"
    assert "G99999" in lease["error"]["message"]


def test_as_of_without_the_dated_member_gives_no_holder(source):
    """This cut has no lease_owner_remarks member, so no date can be answered.

    Holders on a date are tested in test_boem_lease_holders.py.
    """
    result = _call({"lease": "G28148", "as_of": "2022-01-01"}, source)
    (answer,) = result["holders_by_lease"]
    assert answer["status"] == "not_determinable"
    assert result["holders_as_of"] == []
    assert "mv_serreg_lease_owner_remarks" in result["holders_message"]
    assert all(r["event_date"] <= "2022-01-01" for r in result["rows"])
    owners = [r for r in result["rows"] if r["event"] == "owner"]
    assert owners[0]["assignee"] == "Hunt Oil Company"


@pytest.mark.parametrize(
    "payload,field",
    [
        ({}, "area"),
        ({"area": "MC"}, "block"),
        ({"block": 252}, "area"),
        ({"lease": "G28148", "area": "MC"}, "lease"),
        ({"lease": "G28148", "block": 3}, "lease"),
        ({"lease": "G-28148-X"}, "lease"),
        ({"lease": 28148}, "lease"),
        ({"area": "MCX", "block": 252}, "area"),
        ({"area": "MC", "block": 0}, "block"),
        ({"area": "MC", "block": 10000}, "block"),
        ({"area": "MC", "block": "252"}, "block"),
        ({"area": "MC", "block": True}, "block"),
        ({"area": "MC", "block": 252.5}, "block"),
        ({"lease": "G28148", "as_of": "2022-02-30"}, "as_of"),
        ({"lease": "G28148", "as_of": "01/02/2022"}, "as_of"),
        ({"lease": "G28148", "owner": "x"}, "owner"),
    ],
)
def test_bad_input_is_refused_by_field_never_clipped(source, payload, field):
    result = _call(payload, source)
    assert result["error"]["field"] == field, result
    assert "rows" not in result


def test_non_object_payload_is_refused(source):
    assert _call(["G28148"], source)["error"]["field"] == "payload"


def test_validator_agrees_with_json_schema(source):
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(LEASE_HISTORY_INPUT_SCHEMA)
    payloads = [
        {"lease": "G28148"},
        {"lease": "OCS-G 28148", "as_of": "2020-01-01"},
        {"area": "WR", "block": 53},
        {},
        {"area": "MC"},
        {"lease": "G28148", "area": "MC"},
        {"lease": "G28148", "area": "MC", "block": 252},
        {"area": "MC", "block": 0},
        {"area": "MC", "block": "252"},
        {"lease": 1},
        {"x": 1, "lease": "G28148"},
    ]
    for payload in payloads:
        error = _call(payload, source).get("error")
        refused_by_schema = error is not None and "No " not in error["message"]
        assert validator.is_valid(payload) != refused_by_schema, payload


def test_parity_cases_match_the_tool(source):
    fixture = json.loads(CASES.read_text(encoding="utf-8"))
    for case in fixture["cases"]:
        result = mcp_tool(case["input"], source=source, provenance=fixture["source"])
        assert json.loads(json.dumps(result)) == case["expected"], case["name"]


def _run_folder(tmp_path):
    """A retrieval run built from the fixture members, as fetch writes it."""
    run = tmp_path / "run"
    run.mkdir()
    archives = {}
    for member in MEMBER_COLUMNS:
        archive, name = member.split("/", 1)
        raw_path = FIXTURES / member
        if not raw_path.exists():
            continue
        raw = raw_path.read_bytes()
        with zipfile.ZipFile(run / f"{archive}.zip", "a") as bundle:
            bundle.writestr(name, raw)
        archives.setdefault(archive, {"members": {}})["members"][member] = {
            "zip_entry": name,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    for archive, entry in archives.items():
        body = (run / f"{archive}.zip").read_bytes()
        entry.update(
            file=f"{archive}.zip",
            source_url=f"https://www.data.boem.gov/{archive}.zip",
            sha256=hashlib.sha256(body).hexdigest(),
            size_bytes=len(body),
        )
    (run / "manifest.json").write_text(
        json.dumps(
            {
                "retrieved_utc": "2026-11-14T03:45:04Z",
                "terms_urls": ["https://www.data.boem.gov/terms"],
                "archives": archives,
            }
        )
    )
    return run


def _build_module():
    import importlib.util

    path = ROOT / "scripts/bsee/build_lease_history_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_lease_history_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_round_trip_and_digest_check(tmp_path, monkeypatch):
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    out = tmp_path / "snap"
    sidecar = module.build(_run_folder(tmp_path), out)
    assert set(sidecar["members"]) == present
    assert sidecar["source"]["retrieved_utc"] == "2026-11-14T03:45:04Z"
    snap_source, provenance = load_lease_history_snapshot(out)
    assert provenance == sidecar["source"]
    assert (
        mcp_tool({"area": "WR", "block": 53}, source=snap_source, provenance={})["rows"]
        == _call({"area": "WR", "block": 53}, BoemLeaseSource(FIXTURES))["rows"]
    )
    member = sorted(present)[0]
    (out / member).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="digest"):
        load_lease_history_snapshot(out)


def test_snapshot_refuses_archive_that_differs_from_manifest(tmp_path, monkeypatch):
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    manifest = json.loads((run / "manifest.json").read_text())
    first = next(iter(manifest["archives"].values()))
    first["sha256"] = "0" * 64
    (run / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="digest"):
        module.build(run, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()


def test_all_archive_pins_checked_before_first_extraction(tmp_path, monkeypatch):
    module = _build_module()
    present = sorted(m for m in MEMBER_COLUMNS if (FIXTURES / m).exists())
    monkeypatch.setattr(module, "MEMBER_COLUMNS", dict.fromkeys(present))
    run = _run_folder(tmp_path)
    last = present[-1].split("/", 1)[0]
    archive = run / f"{last}.zip"
    raw = archive.read_bytes()
    archive.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))

    def unexpected_open(*args, **kwargs):
        pytest.fail("opened a ZIP before checking every archive fingerprint")

    monkeypatch.setattr(module.zipfile, "ZipFile", unexpected_open)
    with pytest.raises(ValueError, match="digest"):
        module.build(run, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()


def test_frozen_manifest_cannot_redirect_an_archive(tmp_path, monkeypatch):
    module = _build_module()
    present = [m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()]
    monkeypatch.setattr(module, "MEMBER_COLUMNS", dict.fromkeys(present))
    run = _run_folder(tmp_path)
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    entry = next(iter(manifest["archives"].values()))
    (run / "other.zip").write_bytes((run / entry["file"]).read_bytes())
    entry["file"] = "other.zip"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="unexpected archive file"):
        module.build(run, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()


def test_manifest_mutation_after_last_member_blocks_publication(tmp_path, monkeypatch):
    from worldenergydata.common.artifact_snapshot import StagedOutputs
    from worldenergydata.common.input_snapshot import InputIntegrityError

    module = _build_module()
    present = [m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()]
    monkeypatch.setattr(module, "MEMBER_COLUMNS", dict.fromkeys(present))
    run = _run_folder(tmp_path)
    manifest = run / "manifest.json"
    out = tmp_path / "snap"
    out.mkdir()
    (out / SNAPSHOT_SIDECAR).write_bytes(b"previous")
    write = StagedOutputs.write

    def change_after_render(stage, identity, data):
        path = write(stage, identity, data)
        if identity == present[-1]:
            manifest.write_bytes(manifest.read_bytes() + b"\n")
        return path

    monkeypatch.setattr(StagedOutputs, "write", change_after_render)
    with pytest.raises(InputIntegrityError) as caught:
        module.build(run, out)
    assert caught.value.reason == "changed"
    assert caught.value.identity == "manifest.json"
    assert list(out.iterdir()) == [out / SNAPSHOT_SIDECAR]
    assert (out / SNAPSHOT_SIDECAR).read_bytes() == b"previous"


def test_snapshot_refuses_archive_changed_during_build(tmp_path, monkeypatch):
    """#1048: an archive rewritten mid-build fails and old outputs stay."""
    from worldenergydata.common.input_snapshot import InputIntegrityError

    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    out = tmp_path / "snap"
    module.build(run, out)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    real = module.read_member
    calls = []

    def mutate_then_read(member, raw):
        if not calls:  # rewrite the archive whose digest was just checked
            archive = member.split("/", 1)[0]
            with zipfile.ZipFile(run / f"{archive}.zip", "a") as bundle:
                bundle.writestr("extra.txt", b"changed")
        calls.append(member)
        return real(member, raw)

    monkeypatch.setattr(module, "read_member", mutate_then_read)
    with pytest.raises(InputIntegrityError) as caught:
        module.build(run, out)
    assert caught.value.reason == "changed"
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before


def test_snapshot_sidecar_records_the_bytes_it_parsed(tmp_path, monkeypatch):
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    out = tmp_path / "snap"
    sidecar = module.build(run, out)
    assert json.loads((out / SNAPSHOT_SIDECAR).read_text()) == sidecar
    for name, entry in sidecar["source"]["archives"].items():
        body = (run / f"{name}.zip").read_bytes()
        assert entry["sha256"] == hashlib.sha256(body).hexdigest()
    for member, entry in sidecar["members"].items():
        assert (
            hashlib.sha256((out / member).read_bytes()).hexdigest() == entry["sha256"]
        )


@pytest.mark.parametrize("linesep", ["\n", "\r\n"])
def test_snapshot_sidecar_bytes_match_the_previous_text_write(
    tmp_path, monkeypatch, linesep
):
    """#2621 review: the sidecar keeps the platform newline ``write_text`` gave.

    Before #2621 the sidecar was written with ``Path.write_text``, which turns
    each newline into ``os.linesep`` (CRLF on Windows). The reference below is
    that call with the newline made explicit, so both platforms run here.
    """
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    out = tmp_path / "snap"
    monkeypatch.setattr(os, "linesep", linesep)
    sidecar = module.build(run, out)
    reference = tmp_path / "reference.json"
    reference.write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline=linesep,
    )
    assert (out / SNAPSHOT_SIDECAR).read_bytes() == reference.read_bytes()


def test_snapshot_refuses_archive_size_that_differs_from_manifest(
    tmp_path, monkeypatch
):
    """#2621 review: the recorded archive size is measured, not trusted."""
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    manifest = json.loads((run / "manifest.json").read_text())
    next(iter(manifest["archives"].values()))["size_bytes"] = 0
    (run / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="size"):
        module.build(run, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()


def test_snapshot_sidecar_archive_size_is_the_archive_length(tmp_path, monkeypatch):
    present = {m for m in MEMBER_COLUMNS if (FIXTURES / m).exists()}
    module = _build_module()
    monkeypatch.setattr(module, "MEMBER_COLUMNS", {m: None for m in present})
    run = _run_folder(tmp_path)
    sidecar = module.build(run, tmp_path / "snap")
    for name, entry in sidecar["source"]["archives"].items():
        assert entry["size_bytes"] == len((run / f"{name}.zip").read_bytes())
