"""Evidence-bundle contract tests; every record is an invented input, not field evidence.

Independent expectation: the committed synthetic extract holds four records
(one location, two wells, one production row) and the bundle maps all four, so
the normalized input carries four observations whose subject, label, value,
unit and date equal the extract records field by field. The 12 bbl value is
copied unchanged; no conversion or acceptance limit is applied.
"""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from worldenergydata.common.input_snapshot import InputIntegrityError
from worldenergydata.underwriting import evidence_bundle as eb
from worldenergydata.underwriting.diligence import build_pack, write_pack

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "examples/underwriting/evidence-bundle"


def _write(path: Path, record: object) -> bytes:
    raw = (json.dumps(record, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


@pytest.fixture
def case(tmp_path):
    """Copy the example into a scratch root; return (bundle dict, extract dict, root)."""
    bundle = json.loads((EXAMPLE / "bundle.json").read_text())
    extract = json.loads((EXAMPLE / "extracts/synthetic.json").read_text())
    return bundle, extract, tmp_path / "evidence"


def _run(bundle, extract, root, out_name="out", pin=True):
    raw = _write(root / "extracts/synthetic.json", extract)
    if pin:
        bundle["sources"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
    _write(root / "bundle.json", bundle)
    out = root.parent / out_name
    return eb.build_from_bundle(root / "bundle.json", out), out


def test_committed_example_observations_equal_extract_records(tmp_path):
    receipt = eb.build_from_bundle(EXAMPLE / "bundle.json", tmp_path / "out")
    normalized = json.loads((tmp_path / "out/input.json").read_text())
    records = json.loads((EXAMPLE / "extracts/synthetic.json").read_text())["records"]
    assert receipt["observation_count"] == 4 == len(records)
    for row, record in zip(normalized["observations"], records, strict=True):
        for field in ("subject", "label", "value", "unit", "observed_on"):
            assert row[field] == record[field]
        assert row["locator"] == f"extracts/synthetic.json#record={record['record_id']}"
    assert normalized["observations"][3]["value"] == 12
    assert normalized["observations"][3]["unit"] == "bbl"
    extract_sha = hashlib.sha256(
        (EXAMPLE / "extracts/synthetic.json").read_bytes()
    ).hexdigest()
    assert receipt["sources"][0]["sha256"] == extract_sha
    assert receipt["sources"][0]["verified"] is True
    assert receipt["sources"][0]["records_used"] == 4
    raw = (tmp_path / "out/input.json").read_bytes()
    assert receipt["normalized_input_sha256"] == hashlib.sha256(raw).hexdigest()


def test_receipt_has_no_local_paths_and_states_scope(tmp_path):
    eb.build_from_bundle(EXAMPLE / "bundle.json", tmp_path / "out")
    text = (tmp_path / "out/receipt.json").read_text()
    assert str(tmp_path) not in text and str(ROOT) not in text
    assert "not certified" in text


def test_normalized_input_renders_with_existing_pack(tmp_path):
    eb.build_from_bundle(EXAMPLE / "bundle.json", tmp_path / "out")
    write_pack(tmp_path / "out/input.json", tmp_path / "pack")
    summary = json.loads((tmp_path / "pack/summary.json").read_text())
    assert summary["observation_count"] == 4
    assert summary["sections"]["pressure"]["status"] == "NOT_EVALUATED"
    assert (
        summary["input_sha256"]
        == hashlib.sha256((tmp_path / "out/input.json").read_bytes()).hexdigest()
    )


def test_changed_extract_bytes_produce_no_output(case):
    bundle, extract, root = case
    extract["records"][3]["value"] = 13
    with pytest.raises(InputIntegrityError) as caught:
        _run(bundle, extract, root, pin=False)
    assert caught.value.reason == "pin-mismatch"
    assert not (root.parent / "out").exists()


def test_caller_cannot_restate_a_different_value(case):
    bundle, extract, root = case
    bundle["observations"][3]["value"] = 120
    with pytest.raises(eb.EvidenceBundleError, match="restated value"):
        _run(bundle, extract, root)
    assert not (root.parent / "out").exists()


@pytest.mark.parametrize(
    "field,value",
    [("unit", "m3"), ("observed_on", "2026-09-29"), ("value", 12.0)],
)
def test_mismatched_unit_date_or_value_type_is_refused(case, field, value):
    bundle, extract, root = case
    bundle["observations"][3][field] = value
    with pytest.raises(eb.EvidenceBundleError, match=f"restated {field}"):
        _run(bundle, extract, root)


def test_caller_text_fields_cannot_be_injected(case):
    bundle, extract, root = case
    bundle["observations"][0]["locator"] = "made-up"
    with pytest.raises(eb.EvidenceBundleError, match="unknown"):
        _run(bundle, extract, root)


def test_unmatched_record_and_unknown_source(case):
    bundle, extract, root = case
    missing = copy.deepcopy(bundle)
    missing["observations"][0]["record_id"] = "no-such-row"
    with pytest.raises(eb.EvidenceBundleError, match="no record"):
        _run(missing, extract, root, out_name="a")
    unknown = copy.deepcopy(bundle)
    unknown["observations"][0]["source_id"] = "nobody"
    with pytest.raises(eb.EvidenceBundleError, match="unknown source"):
        _run(unknown, extract, root, out_name="b")


def test_duplicate_record_ids_and_double_mapping(case):
    bundle, extract, root = case
    dup = copy.deepcopy(extract)
    dup["records"].append(dict(dup["records"][0]))
    with pytest.raises(eb.EvidenceBundleError, match="duplicate record_id"):
        _run(copy.deepcopy(bundle), dup, root, out_name="a")
    twice = copy.deepcopy(bundle)
    twice["observations"].append(dict(twice["observations"][0], section="wells"))
    with pytest.raises(eb.EvidenceBundleError, match="mapped twice"):
        _run(twice, extract, root, out_name="b")


def test_duplicate_source_ids(case):
    bundle, extract, root = case
    bundle["sources"].append(dict(bundle["sources"][0]))
    with pytest.raises(eb.EvidenceBundleError, match="duplicate source id"):
        _run(bundle, extract, root)


def test_duplicate_json_members_are_refused(case, tmp_path):
    bundle, extract, root = case
    _run(copy.deepcopy(bundle), extract, root, out_name="ok")
    raw = (root / "extracts/synthetic.json").read_text()
    raw = raw.replace('"value": 12,', '"value": 12, "value": 99,', 1)
    (root / "extracts/synthetic.json").write_text(raw)
    bundle["sources"][0]["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    _write(root / "bundle.json", bundle)
    with pytest.raises(eb.EvidenceBundleError, match="Duplicate JSON member"):
        eb.build_from_bundle(root / "bundle.json", tmp_path / "dup")


@pytest.mark.parametrize(
    "artifact",
    ["../outside.json", "/etc/hosts", "extracts\\synthetic.json", "./x.json"],
)
def test_artifact_paths_cannot_escape_the_root(case, artifact):
    bundle, extract, root = case
    (root.parent / "outside.json").parent.mkdir(parents=True, exist_ok=True)
    (root.parent / "outside.json").write_text("{}")
    bundle["sources"][0]["artifact"] = artifact
    with pytest.raises(eb.EvidenceBundleError, match="artifact"):
        _run(bundle, extract, root)


def test_symlink_out_of_root_is_refused(case):
    bundle, extract, root = case
    outside = root.parent / "outside.json"
    _write(outside, extract)
    (root / "extracts").mkdir(parents=True)
    (root / "extracts/link.json").symlink_to(outside)
    bundle["sources"][0]["artifact"] = "extracts/link.json"
    with pytest.raises(eb.EvidenceBundleError, match="inside the evidence root"):
        _run(bundle, extract, root)


@pytest.mark.parametrize("which", ["bundle", "extract"])
def test_unsupported_schemas(case, which):
    bundle, extract, root = case
    target = bundle if which == "bundle" else extract
    target["schema"] = target["schema"].replace("/1", "/2")
    with pytest.raises(eb.EvidenceBundleError, match="unsupported"):
        _run(bundle, extract, root)


def test_provenance_only_source_needs_no_artifact_but_cannot_supply_rows(case):
    bundle, extract, root = case
    listed = {k: v for k, v in bundle["sources"][0].items() if k != "artifact"}
    listed.update(id="planned", status="missing", sha256="0" * 64)
    bundle["sources"].append(listed)
    receipt, _ = _run(copy.deepcopy(bundle), extract, root, out_name="a")
    assert receipt["sources"][1] == {
        "id": "planned",
        "artifact": None,
        "sha256": "0" * 64,
        "bytes": None,
        "verified": False,
        "records_in_extract": 0,
        "records_used": 0,
    }
    bundle["observations"][0]["source_id"] = "planned"
    with pytest.raises(eb.EvidenceBundleError, match="no verified extract"):
        _run(bundle, extract, root, out_name="b")


def test_materialized_source_requires_artifact(case):
    bundle, extract, root = case
    del bundle["sources"][0]["artifact"]
    with pytest.raises(eb.EvidenceBundleError, match="need an artifact"):
        _run(bundle, extract, root)


def test_existing_pack_rules_still_apply(case):
    bundle, extract, root = case
    bundle["sources"][0]["publication"] = "public-approved"
    with pytest.raises(ValueError, match="publication"):
        _run(bundle, extract, root)


def test_existing_output_is_refused(case):
    bundle, extract, root = case
    (root.parent / "out").mkdir(parents=True)
    with pytest.raises(eb.EvidenceBundleError, match="already exists"):
        _run(bundle, extract, root)


def test_size_limits(case, monkeypatch):
    bundle, extract, root = case
    monkeypatch.setattr(eb, "MAX_FILE_BYTES", 500)
    with pytest.raises(eb.EvidenceBundleError, match="over 500 bytes"):
        _run(copy.deepcopy(bundle), extract, root, out_name="a")
    monkeypatch.setattr(eb, "MAX_FILE_BYTES", 10**6)
    monkeypatch.setattr(eb, "MAX_TOTAL_BYTES", 1000)
    with pytest.raises(eb.EvidenceBundleError, match="in total"):
        _run(copy.deepcopy(bundle), extract, root, out_name="b")
    monkeypatch.setattr(eb, "MAX_TOTAL_BYTES", 5 * 10**6)
    monkeypatch.setattr(eb, "MAX_ARTIFACTS", 0)
    with pytest.raises(eb.EvidenceBundleError, match="more than 0"):
        _run(bundle, extract, root, out_name="c")


def test_cli(tmp_path, capsys):
    eb.main([str(EXAMPLE / "bundle.json"), str(tmp_path / "out")])
    assert "4 observations verified" in capsys.readouterr().out
    assert build_pack(json.loads((tmp_path / "out/input.json").read_text()))


@pytest.mark.parametrize("source_id", ["bundle", "bundle-file", "source:example"])
def test_source_id_cannot_replace_the_bundle_entry(case, source_id):
    bundle, extract, root = case
    bundle["sources"][0]["id"] = source_id
    for row in bundle["observations"]:
        row["source_id"] = source_id
    receipt, _ = _run(bundle, extract, root)
    assert receipt["observation_count"] == 4
    assert receipt["sources"][0]["id"] == source_id
    assert (
        receipt["bundle_sha256"]
        == hashlib.sha256((root / "bundle.json").read_bytes()).hexdigest()
    )


def test_source_alias_cannot_count_the_same_extract_record_twice(case):
    bundle, extract, root = case
    raw = _write(root / "extracts/synthetic.json", extract)
    bundle["sources"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
    bundle["sources"].append(dict(bundle["sources"][0], id="alias"))
    bundle["observations"].append(dict(bundle["observations"][0], source_id="alias"))
    with pytest.raises(eb.EvidenceBundleError, match="mapped twice"):
        _run(bundle, extract, root)
    assert not (root.parent / "out").exists()
