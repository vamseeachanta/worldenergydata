#!/usr/bin/env python3
"""Fetch/export a sands Atlas edition or derive 2023 roster candidates.

Attribution uses the 2023 edition; run other editions with --manifest-only.
"""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

from worldenergydata.bsee.atlas import (
    attribute_fields,
    load_atlas,
    public_xref_evidence,
)
from worldenergydata.bsee.atlas_fetch import EDITIONS, fetch_atlas
from worldenergydata.common.fields_registry import load_fields
from worldenergydata.field_development.data_availability import require_available_source

ROSTER_PATH = Path(__file__).resolve().parents[2] / "reports/field-atlas/_roster.json"


def verify_retained_files(directory: Path, manifest: dict) -> None:
    records = manifest.get("files", [])
    names = [record.get("file") for record in records]
    if any(
        not isinstance(name, str)
        or not name
        or "/" in name
        or "\\" in name
        or name in (".", "..")
        for name in names
    ):
        raise ValueError("manifest files must be safe basenames")
    if len(set(names)) != len(names):
        raise ValueError("manifest contains duplicate file records")
    edition = manifest.get("edition", 2023)
    consumed = {f"{edition}{table}.csv" for table in ("sands", "plays", "chronozones")}
    if not consumed.issubset(names):
        raise ValueError("manifest must pin every consumed table")
    for record in records:
        path = directory / record["file"]
        if (
            path.stat().st_size != record["size_bytes"]
            or hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]
        ):
            raise ValueError("retained source digest/size differs from manifest")


def manifest_differences(committed: dict, run: dict) -> list[str]:
    """Compare observed source identity and content, ignoring retrieval times."""
    differences = []
    expected = {record["file"]: record for record in committed.get("files", [])}
    actual = {record["file"]: record for record in run.get("files", [])}
    if set(expected) != set(actual):
        differences.append(
            f"file set: missing={sorted(set(expected) - set(actual))}; "
            f"added={sorted(set(actual) - set(expected))}"
        )
    for name in sorted(set(expected) & set(actual)):
        for key in ("source_url", "sha256", "size_bytes"):
            if expected[name].get(key) != actual[name].get(key):
                differences.append(
                    f"{name} {key}: committed={expected[name].get(key)!r}; "
                    f"run={actual[name].get(key)!r}"
                )
    if committed.get("row_counts") != run.get("row_counts"):
        differences.append(
            f"row_counts: committed={committed.get('row_counts')!r}; "
            f"run={run.get('row_counts')!r}"
        )
    return differences


def check_or_update_manifest(path: Path, manifest: dict, update: bool) -> None:
    """Only an explicit update will replace the committed provenance."""
    if update:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        return
    if not path.exists():
        print("manifest difference: committed manifest is missing")
        raise SystemExit(1)
    differences = manifest_differences(
        json.loads(path.read_text(encoding="utf-8")), manifest
    )
    for difference in differences:
        print(f"manifest difference: {difference}")
    if differences:
        raise SystemExit(1)
    print("manifest stable fields match")


def parse_args(root: Path) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=os.environ.get("BSEE_ATLAS_DATA_DIR"))
    parser.add_argument(
        "--reuse", action="store_true", help="offline: use retained CSV exports"
    )
    parser.add_argument("--mdb-export", default="mdb-export")
    parser.add_argument("--edition", type=int, choices=EDITIONS, default=2023)
    parser.add_argument(
        "--roster",
        type=Path,
        default=ROSTER_PATH,
        help="independently sourced roster; the bundled roster is withheld",
    )
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="fetch or verify the public Atlas manifest without attribution",
    )
    parser.add_argument(
        "--update-manifest",
        action="store_true",
        help="explicitly replace the committed manifest with this run's manifest",
    )
    parser.add_argument(
        "--output", type=Path, help="default: data/modules/bsee/atlas/<edition>"
    )
    args = parser.parse_args()
    if args.edition != 2023 and not args.manifest_only:
        parser.error("attribution supports the 2023 edition; add --manifest-only")
    if args.output is None:
        args.output = root / "data/modules/bsee/atlas" / str(args.edition)
    if not args.data_dir:
        parser.error(
            "set BSEE_ATLAS_DATA_DIR or --data-dir to an external data directory"
        )
    directory = Path(args.data_dir).resolve()
    if directory.is_relative_to(root):
        parser.error("raw data directory must be outside the repository")
    return args


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    args = parse_args(root)
    roster_path = None if args.manifest_only else require_available_source(args.roster)
    directory = Path(args.data_dir).resolve()
    schema = root / "data/modules/bsee/atlas" / str(args.edition) / "schema.json"
    manifest = (
        json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if args.reuse
        else fetch_atlas(directory, schema, args.mdb_export, args.edition)
    )
    if manifest.get("edition", 2023) != args.edition:
        raise ValueError("retained manifest is for another Atlas edition")
    verify_retained_files(directory, manifest)
    check_or_update_manifest(
        args.output / "manifest.json", manifest, args.update_manifest
    )
    if args.manifest_only:
        return
    registry_path = root / "config/fields.yml"
    registry = load_fields(registry_path)
    xref_path = directory / "2023xref_oper-comp.csv"
    codes, public_rows = {}, []
    if xref_path.exists():
        if "2023xref_oper-comp.csv" not in {r["file"] for r in manifest["files"]}:
            raise ValueError("manifest must pin consumed public identity table")
        with xref_path.open(newline="", encoding="utf-8-sig") as stream:
            codes, public_rows = public_xref_evidence(
                list(csv.DictReader(stream)), registry
            )
    results = attribute_fields(
        load_atlas(directory, schema),
        json.loads(roster_path.read_text(encoding="utf-8")),
        registry,
        codes,
        public_rows,
    )
    output = attribution_output(root, roster_path, registry_path, schema, results)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "field_attribution.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({"null_play_fields": len(results), "counts": output["counts"]}))


def attribution_output(
    root: Path,
    roster_path: Path,
    registry_path: Path,
    schema: Path,
    results: list[dict],
) -> dict:
    input_sha256 = {}
    for role, path in (
        ("roster", roster_path),
        ("registry", registry_path),
        ("schema", schema),
    ):
        key = path.relative_to(root).as_posix() if path.is_relative_to(root) else role
        if key in input_sha256:
            raise ValueError("duplicate provenance key")
        input_sha256[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    output = {
        "edition": 2023,
        "manifest": "manifest.json",
        "criteria_version": 2,
        "input_sha256": input_sha256,
        "counts": {
            status: sum(r["status"] == status for r in results)
            for status in ("attributed", "ambiguous", "unmatched")
        },
        "fields": results,
    }
    return output


if __name__ == "__main__":
    main()
