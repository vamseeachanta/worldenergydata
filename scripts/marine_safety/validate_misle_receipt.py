#!/usr/bin/env python
"""Validate a received USCG MISLE CSV extract offline and read it back (#153).

The command imports one explicitly named CSV into a NEW SQLite database with
the existing ``MISLEImporter``, reads the stored incidents back and writes a
JSON summary: input SHA-256, the declared source, input rows, accepted case
numbers, skipped and duplicate counts, and the first and last incident date.

It makes no network call. It refuses an existing database or summary file,
never changes the input, and rejects anything that is not a UTF-8 CSV/TSV text
file before creating output. Coverage is reported as ``unknown`` unless the
caller states the expected row count; no count is assumed.

Exit status is 0 only when the database readback equals the importer's
accepted records (and the expected count, when given). Otherwise the summary
is still written with ``"status": "fail"`` and the command exits 1.

Usage::

    python scripts/marine_safety/validate_misle_receipt.py \\
        --input misle_extract.csv --source "USCG MISLE extract, received <date>" \\
        --database out/misle.db --summary out/misle_summary.json \\
        [--expected-rows N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

ACCEPTED_SUFFIXES = {".csv", ".tsv", ".txt"}


class ReceiptError(ValueError):
    """The receipt or the requested destinations cannot be used."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_input(path: Path) -> None:
    """Reject a missing, binary or non-delimited input before any output exists."""
    if not path.is_file():
        raise ReceiptError(f"input not found: {path}")
    if path.suffix.lower() not in ACCEPTED_SUFFIXES:
        raise ReceiptError(
            f"unsupported format {path.suffix or '(none)'}: export the MISLE "
            "tables to CSV first (Access and Excel files are not read)"
        )
    head = path.read_bytes()[:4096]
    if not head.strip():
        raise ReceiptError("input is empty")
    if b"\x00" in head or head.startswith(b"PK\x03\x04"):
        raise ReceiptError("input is binary, not a delimited text file")
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A multi-byte character cut at the 4 KiB boundary is not an error.
        if exc.start < len(head) - 3:
            raise ReceiptError("input is not UTF-8 text") from exc


def check_destinations(database: Path, summary: Path, source: Path) -> None:
    for dest in (database, summary):
        if dest.exists():
            raise ReceiptError(f"refusing to overwrite existing file: {dest}")
        if dest.resolve() == source.resolve():
            raise ReceiptError("an output path equals the input path")
    if database.resolve() == summary.resolve():
        raise ReceiptError("database and summary must be different files")


def _count_rows(path: Path) -> int:
    import csv

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        delimiter = "," if "," in sample else "\t"
        return sum(1 for _ in csv.DictReader(handle, delimiter=delimiter))


def validate_receipt(
    input_path: Path,
    source: str,
    database: Path,
    summary_path: Path,
    expected_rows: int | None = None,
) -> dict[str, Any]:
    """Import, read back and write the summary. Returns the summary dict."""
    if not source or not source.strip():
        raise ReceiptError("--source must name where the file came from")
    if expected_rows is not None and expected_rows < 0:
        raise ReceiptError("--expected-rows must be zero or more")
    check_input(input_path)
    check_destinations(database, summary_path, input_path)

    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from worldenergydata.marine_safety.database.models import Base, Incident
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    before = sha256_file(input_path)
    summary: dict[str, Any] = {
        "input": input_path.name,
        "input_sha256": before,
        "source": source.strip(),
        "input_rows": _count_rows(input_path),
        "expected_rows": expected_rows,
        "status": "fail",
        "problems": [],
    }

    # Import into memory, then write the file once with SQLite's backup API:
    # one write instead of a synced commit per table and batch.
    engine = create_engine("sqlite://", poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            importer = MISLEImporter(input_path, session)
            try:
                stats = importer.import_data()
            except Exception as exc:  # importer failure is a failed receipt
                stats = importer.get_stats()
                summary["problems"].append(f"import failed: {exc}")
            summary["importer"] = dict(stats)

            rows = session.execute(
                select(Incident.source_incident_id, Incident.incident_date).where(
                    Incident.source_agency == "USCG"
                )
            ).all()
            ids = sorted(str(r[0]) for r in rows)
            dates = sorted(r[1] for r in rows if r[1] is not None)
            stored = session.execute(select(func.count()).select_from(Incident))
            summary["stored_records"] = stored.scalar_one()
        database.parent.mkdir(parents=True, exist_ok=True)
        source_db = engine.raw_connection()
        try:
            target = sqlite3.connect(database)
            try:
                source_db.driver_connection.backup(target)
            finally:
                target.close()
        finally:
            source_db.close()
    finally:
        engine.dispose()

    summary["accepted_ids"] = ids
    summary["distinct_ids"] = len(set(ids))
    summary["first_incident_date"] = dates[0].isoformat() if dates else None
    summary["last_incident_date"] = dates[-1].isoformat() if dates else None

    imported = summary["importer"].get("imported", 0)
    if summary["stored_records"] != imported or len(ids) != imported:
        summary["problems"].append(
            f"readback {summary['stored_records']} != imported {imported}"
        )
    if len(set(ids)) != len(ids):
        summary["problems"].append("duplicate case numbers stored")
    read = summary["importer"].get("total_records", 0)
    if read != summary["input_rows"]:
        summary["problems"].append(
            f"importer read {read} rows, file has {summary['input_rows']}"
        )
    if expected_rows is None:
        summary["coverage"] = "unknown"
    elif summary["input_rows"] == expected_rows:
        summary["coverage"] = "complete"
    else:
        summary["coverage"] = "incomplete"
        summary["problems"].append(
            f"file has {summary['input_rows']} rows, expected {expected_rows}"
        )
    if sha256_file(input_path) != before:
        summary["problems"].append("input changed during validation")
    if not summary["problems"]:
        summary["status"] = "pass"

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with summary_path.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--source", required=True, help="where the file came from")
    parser.add_argument("--database", type=Path, required=True, help="new SQLite file")
    parser.add_argument("--summary", type=Path, required=True, help="new JSON file")
    parser.add_argument("--expected-rows", type=int, default=None)
    args = parser.parse_args(argv)
    try:
        summary = validate_receipt(
            args.input, args.source, args.database, args.summary, args.expected_rows
        )
    except ReceiptError as exc:
        print(f"validate_misle_receipt: {exc}", file=sys.stderr)
        return 2
    print(
        f"{summary['status']}: {summary['importer'].get('imported', 0)} imported, "
        f"{summary['importer'].get('duplicates', 0)} duplicates, "
        f"{summary['importer'].get('skipped', 0)} skipped of "
        f"{summary['input_rows']} rows; coverage {summary['coverage']}"
    )
    for problem in summary["problems"]:
        print(f"  problem: {problem}", file=sys.stderr)
    return 0 if summary["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
