"""Verify small evidence extracts and build a normalized diligence input from them.

Contract basis: #916 Final Plan (16 Nov 2026), evidence-binding slice. Each
normalized observation is copied from an identified record in a source extract
whose bytes match the declared SHA-256; caller text cannot supply the value.
A digest match establishes byte integrity only. It does not certify extraction
accuracy, source rights or complete coverage, which remain reviewed declarations.

No engineering equation, conversion factor or acceptance limit is applied. The
size limits below are operational bounds on what this offline step will read,
not engineering criteria.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath

from worldenergydata.common.input_snapshot import freeze_inputs
from worldenergydata.underwriting.diligence import _unique_json_members, build_pack

BUNDLE_SCHEMA = "worldenergydata.underwriting.evidence-bundle/1"
EXTRACT_SCHEMA = "worldenergydata.underwriting.evidence-extract/1"
NORMALIZED_NAME = "input.json"
RECEIPT_NAME = "receipt.json"
# Operational read limits (plan step 3): at most 10 extract files, 1 MB each,
# 5 MB in total including the bundle file. 1 MB is taken as 10**6 bytes.
MAX_ARTIFACTS = 10
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 5_000_000
MATERIALIZED = {"downloaded", "derived"}
PACK_FIELDS = {"asset", "as_of", "revision", "revision_note", "gaps", "references"}
SOURCE_FIELDS = {
    "id",
    "kind",
    "status",
    "publication",
    "citation",
    "url",
    "retrieved_at",
    "sha256",
    "license",
    "coverage",
    "caveats",
}
RECORD_FIELDS = {"record_id", "subject", "label", "value", "unit", "observed_on"}
RESTATED_FIELDS = {"subject", "label", "value", "unit", "observed_on"}
# Frozen-input identities: the bundle file and each source extract live in
# separate namespaces, so no source ID can replace the bundle entry.
BUNDLE_KEY = "bundle-file"


def _key(source_id: str) -> str:
    return f"source:{source_id}"


class EvidenceBundleError(ValueError):
    """A bundle or extract that cannot produce a verified normalized input."""


def _require(record: object, required: set, optional: set, what: str) -> dict:
    if not isinstance(record, dict):
        raise EvidenceBundleError(f"{what} must be a JSON object")
    missing = required - record.keys()
    unknown = record.keys() - required - optional
    if missing or unknown:
        raise EvidenceBundleError(
            f"{what}: missing {sorted(missing)}, unknown {sorted(unknown)}"
        )
    return record


def _id(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceBundleError(f"{what} must be nonempty text")
    return value


def _loads(raw: bytes, what: str) -> object:
    try:
        return json.loads(raw, object_pairs_hook=_unique_json_members)
    except ValueError as error:  # includes JSONDecodeError and duplicate members
        raise EvidenceBundleError(f"{what}: {error}") from error


def _artifact_path(value: object, root: Path, source_id: str) -> tuple[str, Path]:
    """Return the relative POSIX name and resolved file inside the evidence root."""
    name = _id(value, f"source {source_id} artifact")
    pure = PurePosixPath(name)
    if (
        "\\" in name
        or pure.is_absolute()
        or any(part in {"", ".", ".."} for part in name.split("/"))
    ):
        raise EvidenceBundleError(f"source {source_id}: unsafe artifact path")
    resolved = (root / pure).resolve()
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise EvidenceBundleError(
            f"source {source_id}: artifact is not a file inside the evidence root"
        )
    return name, resolved


def _same(left: object, right: object) -> bool:
    """Strict equality: 12 and 12.0 or True and 1 are different restatements."""
    return type(left) is type(right) and left == right


def _records(raw: bytes, source_id: str) -> dict[str, dict]:
    extract = _require(
        _loads(raw, f"source {source_id} extract"),
        {"schema", "records"},
        set(),
        f"source {source_id} extract",
    )
    if extract["schema"] != EXTRACT_SCHEMA:
        raise EvidenceBundleError(f"source {source_id}: unsupported extract schema")
    if not isinstance(extract["records"], list):
        raise EvidenceBundleError(f"source {source_id}: records must be a list")
    records = {}
    for record in extract["records"]:
        _require(record, RECORD_FIELDS, set(), f"source {source_id} record")
        record_id = _id(record["record_id"], f"source {source_id} record_id")
        if record_id in records:
            raise EvidenceBundleError(
                f"source {source_id}: duplicate record_id {record_id}"
            )
        records[record_id] = record
    return records


def _check_sizes(paths: dict[str, Path]) -> None:
    sizes = {identity: path.stat().st_size for identity, path in paths.items()}
    if len(paths) - 1 > MAX_ARTIFACTS:
        raise EvidenceBundleError(f"more than {MAX_ARTIFACTS} extract files")
    oversized = sorted(k for k, size in sizes.items() if size > MAX_FILE_BYTES)
    if oversized:
        raise EvidenceBundleError(f"file over {MAX_FILE_BYTES} bytes: {oversized[0]}")
    if sum(sizes.values()) > MAX_TOTAL_BYTES:
        raise EvidenceBundleError(f"inputs exceed {MAX_TOTAL_BYTES} bytes in total")


def _json_bytes(record: dict) -> bytes:
    return (
        json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode("utf-8")


def _normalize(bundle: dict, frozen, artifacts: dict[str, str]) -> tuple[dict, list]:
    """Derive the normalized input and per-source receipt rows from frozen bytes."""
    records_by_source = {
        source_id: _records(frozen.bytes[_key(source_id)], source_id)
        for source_id in artifacts
    }
    used = dict.fromkeys(artifacts, 0)
    mapped_records: set[tuple[str, str]] = set()
    sources_by_id = {s["id"]: s for s in bundle["sources"]}
    observations = []
    for mapping in bundle["observations"]:
        _require(
            mapping,
            {"section", "source_id", "record_id"},
            RESTATED_FIELDS,
            "observation mapping",
        )
        source_id = _id(mapping["source_id"], "observation source_id")
        record_id = _id(mapping["record_id"], "observation record_id")
        if source_id not in sources_by_id:
            raise EvidenceBundleError(f"observation names unknown source {source_id}")
        if source_id not in records_by_source:
            raise EvidenceBundleError(
                f"source {source_id} has no verified extract to supply observations"
            )
        record = records_by_source[source_id].get(record_id)
        if record is None:
            raise EvidenceBundleError(f"source {source_id} has no record {record_id}")
        # An alias or copied extract must not turn one observation into two.
        identity = (frozen.sha256[_key(source_id)], record_id)
        if identity in mapped_records:
            raise EvidenceBundleError(
                f"record {record_id} of source {source_id} is mapped twice"
            )
        mapped_records.add(identity)
        used[source_id] += 1
        for field in RESTATED_FIELDS & mapping.keys():
            if not _same(mapping[field], record[field]):
                raise EvidenceBundleError(
                    f"record {record_id} of source {source_id}: restated {field} "
                    "differs from the extract"
                )
        observations.append(
            {
                "section": mapping["section"],
                "subject": record["subject"],
                "label": record["label"],
                "value": record["value"],
                "unit": record["unit"],
                "source_id": source_id,
                "locator": f"{artifacts[source_id]}#record={record_id}",
                "observed_on": record["observed_on"],
            }
        )
    payload = {key: bundle["pack"][key] for key in bundle["pack"]}
    payload["sources"] = [
        {key: source[key] for key in source if key != "artifact"}
        for source in bundle["sources"]
    ]
    payload["observations"] = observations
    receipt_sources = []
    for source in bundle["sources"]:
        source_id = source["id"]
        if source_id in artifacts:
            receipt_sources.append(
                {
                    "id": source_id,
                    "artifact": artifacts[source_id],
                    "sha256": frozen.sha256[_key(source_id)],
                    "bytes": frozen.size[_key(source_id)],
                    "verified": True,
                    "records_in_extract": len(records_by_source[source_id]),
                    "records_used": used[source_id],
                }
            )
        else:
            receipt_sources.append(
                {
                    "id": source_id,
                    "artifact": None,
                    "sha256": source["sha256"],
                    "bytes": None,
                    "verified": False,
                    "records_in_extract": 0,
                    "records_used": 0,
                }
            )
    return payload, receipt_sources


def build_from_bundle(
    bundle_path: Path, output_dir: Path, evidence_root: Path | None = None
) -> dict:
    """Verify extract bytes, derive observations and write input plus receipt.

    The evidence root defaults to the bundle's directory; every artifact must
    resolve inside it. Inputs are enumerated once, frozen and rehashed after the
    normalized input is built; files are written only after that closing check.
    Existing output is refused. Returns the receipt.
    """
    bundle_path = Path(bundle_path)
    root = Path(evidence_root or bundle_path.parent).resolve()
    if not root.is_dir():
        raise EvidenceBundleError("evidence root is not a directory")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise EvidenceBundleError("output directory already exists")
    if bundle_path.stat().st_size > MAX_FILE_BYTES:
        raise EvidenceBundleError(f"bundle over {MAX_FILE_BYTES} bytes")

    # Enumeration read: only to learn the artifact list. Every semantic read
    # below uses the frozen bytes, including a re-parse of the bundle itself.
    declared = _bundle(_loads(bundle_path.read_bytes(), "bundle"))
    paths: dict[str, Path] = {BUNDLE_KEY: bundle_path}
    artifacts: dict[str, str] = {}
    pins: dict[str, str] = {}
    for source in declared["sources"]:
        if "artifact" not in source:
            continue
        name, path = _artifact_path(source["artifact"], root, source["id"])
        artifacts[source["id"]] = name
        paths[_key(source["id"])] = path
        pins[_key(source["id"])] = source["sha256"]
    _check_sizes(paths)

    with freeze_inputs(paths, expected_sha256=pins) as frozen:
        bundle = _bundle(_loads(frozen.bytes[BUNDLE_KEY], "bundle"))
        if bundle != declared:
            raise EvidenceBundleError("bundle changed after enumeration")
        payload, receipt_sources = _normalize(bundle, frozen, artifacts)
        build_pack(payload)  # existing semantic validation; raises on any defect
        normalized = _json_bytes(payload)
        receipt = {
            "schema": "worldenergydata.underwriting.evidence-receipt/1",
            "bundle_sha256": frozen.sha256[BUNDLE_KEY],
            "bundle_bytes": frozen.size[BUNDLE_KEY],
            "normalized_input": NORMALIZED_NAME,
            "normalized_input_sha256": hashlib.sha256(normalized).hexdigest(),
            "normalized_input_bytes": len(normalized),
            "observation_count": len(payload["observations"]),
            "sources": receipt_sources,
            "scope": (
                "Byte integrity of the listed extracts and record-level derivation "
                "of each observation only. Extraction accuracy, source rights, "
                "publication clearance and coverage are not certified."
            ),
        }
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / NORMALIZED_NAME).write_bytes(normalized)
    (output_dir / RECEIPT_NAME).write_bytes(_json_bytes(receipt))
    return receipt


def _bundle(bundle: object) -> dict:
    """Check the bundle's shape; semantic checks are left to build_pack."""
    _require(bundle, {"schema", "pack", "sources", "observations"}, set(), "bundle")
    if bundle["schema"] != BUNDLE_SCHEMA:
        raise EvidenceBundleError("unsupported bundle schema")
    _require(bundle["pack"], PACK_FIELDS, {"previous_revisions"}, "bundle pack")
    if not isinstance(bundle["sources"], list) or not isinstance(
        bundle["observations"], list
    ):
        raise EvidenceBundleError("sources and observations must be lists")
    seen = set()
    for source in bundle["sources"]:
        _require(source, SOURCE_FIELDS, {"artifact"}, "bundle source")
        source_id = _id(source["id"], "source id")
        if source_id in seen:
            raise EvidenceBundleError(f"duplicate source id {source_id}")
        seen.add(source_id)
        materialized = source["status"] in MATERIALIZED
        if materialized != ("artifact" in source):
            raise EvidenceBundleError(
                f"source {source_id}: downloaded or derived sources need an "
                "artifact; other statuses must not declare one"
            )
    return bundle


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bundle", type=Path, help="Evidence bundle JSON")
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument(
        "--evidence-root",
        type=Path,
        default=None,
        help="Directory holding the extracts (default: the bundle's directory)",
    )
    args = parser.parse_args(argv)
    receipt = build_from_bundle(args.bundle, args.output, args.evidence_root)
    print(
        f"{receipt['observation_count']} observations verified; "
        f"normalized input sha256 {receipt['normalized_input_sha256']}"
    )


if __name__ == "__main__":
    main()
