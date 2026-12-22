#!/usr/bin/env python
"""Validate a received USCG MISLE CSV extract offline and read it back (#153).

The command imports one explicitly named CSV into a NEW SQLite database with
the existing ``MISLEImporter``, reads the stored incidents back and writes a
JSON summary: input SHA-256, the declared source, input rows, accepted case
numbers, skipped and duplicate counts, and the first and last incident date.

It makes no network call. It never changes the input, and rejects anything
that is not a UTF-8 CSV/TSV text file whose header has a recognised case-number
and incident-date column before creating output. The delimiter is chosen from
that header with ``MISLEImporter.detect_delimiter``, the importer's own rule.

Both outputs are reserved with an exclusive create before the import starts
and written only through those reservations: an existing file, or one another
process creates or swaps in meanwhile, is refused and left untouched (exit 2).

Coverage is reported as ``unknown`` unless the caller states the expected row
count; no count is assumed. Exit status is 0 only when the importer reports no
errors, every row is accounted for as accepted, duplicate or skipped, and the
case-number/date pairs read back from the written database file equal the
pairs the importer accepted, captured before insertion (and the expected
count, when given). Otherwise the summary is still written with
``"status": "fail"`` and the command exits 1.

Usage::

    python scripts/marine_safety/validate_misle_receipt.py \\
        --input misle_extract.csv --source "USCG MISLE extract, received <date>" \\
        --database out/misle.db --summary out/misle_summary.json \\
        [--expected-rows N]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sqlite3
import sys
import tempfile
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
    """Refuse outputs that exist, equal the input or equal each other."""
    for dest in (database, summary):
        if dest.exists():
            raise ReceiptError(f"refusing to overwrite existing file: {dest}")
        if dest.resolve() == source.resolve():
            raise ReceiptError("an output path equals the input path")
    if database.resolve() == summary.resolve():
        raise ReceiptError("database and summary must be different files")


class Reservation:
    """An output file created exclusively by this run and written via its fd.

    The path is never reopened for writing. Before writing, the path must
    still name the reserved file and that file must still be empty; otherwise
    another process has created, swapped or written it, and it is refused.
    """

    def __init__(self, path: Path):
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            raise ReceiptError(f"refusing to overwrite existing file: {path}") from None
        self.path = path
        info = os.fstat(self.fd)
        self.ident = (info.st_dev, info.st_ino)
        self.written = False

    def still_ours(self) -> bool:
        try:
            info = os.stat(self.path)
        except FileNotFoundError:
            return False
        return (info.st_dev, info.st_ino) == self.ident

    def _check_untouched(self) -> None:
        if not self.still_ours() or os.fstat(self.fd).st_size != 0:
            raise ReceiptError(
                f"{self.path} was created or changed by another process after "
                "this run reserved it; nothing was written to it"
            )

    def write_bytes_from(self, handle) -> None:
        self._check_untouched()
        for block in iter(lambda: handle.read(1 << 20), b""):
            view = memoryview(block)
            while view:
                view = view[os.write(self.fd, view) :]
        os.fsync(self.fd)
        self.written = True

    def close(self) -> None:
        """Close; an unwritten reservation that is still ours and empty is removed."""
        if self.fd < 0:
            return
        try:
            if not self.written and self.still_ours() and os.fstat(self.fd).st_size == 0:
                self.path.unlink()
        finally:
            os.close(self.fd)
            self.fd = -1


def reserve_destinations(database: Path, summary: Path) -> tuple[Reservation, Reservation]:
    for dest in (database, summary):
        dest.parent.mkdir(parents=True, exist_ok=True)
    db = Reservation(database)
    try:
        return db, Reservation(summary)
    except BaseException:
        db.close()
        raise


def detect_delimiter(path: Path) -> str:
    """The importer's delimiter for this file, or ReceiptError if no header fits."""
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        header = handle.readline()
    delimiter = MISLEImporter.detect_delimiter(header)
    if delimiter is None:
        raise ReceiptError(
            "header has no recognised case-number column "
            f"({', '.join(sorted(MISLEImporter.ID_COLUMNS))}) and incident-date "
            f"column ({', '.join(sorted(MISLEImporter.DATE_COLUMNS))}) "
            "separated by comma or tab"
        )
    return delimiter


def _count_rows(path: Path, delimiter: str) -> int:
    import csv

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return sum(1 for _ in csv.DictReader(handle, delimiter=delimiter))


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _read_back(database: Path) -> tuple[list[tuple[str, str | None]], int]:
    """USCG (case number, date) pairs and the total incident count from the file."""
    uri = f"{database.resolve().as_uri()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        pairs = db.execute(
            "SELECT source_incident_id, incident_date FROM incidents "
            "WHERE source_agency = 'USCG'"
        ).fetchall()
        total = db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
    return sorted((str(i), _iso(d)) for i, d in pairs), total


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
    delimiter = detect_delimiter(input_path)
    check_destinations(database, summary_path, input_path)
    db_slot, summary_slot = reserve_destinations(database, summary_path)
    try:
        summary = _import_and_check(
            input_path, source, database, db_slot, delimiter, expected_rows
        )
        payload = json.dumps(summary, indent=2, sort_keys=True) + "\n"
        summary_slot.write_bytes_from(io.BytesIO(payload.encode("utf-8")))
        return summary
    finally:
        db_slot.close()
        summary_slot.close()


def _import_and_check(
    input_path: Path,
    source: str,
    database: Path,
    db_slot: Reservation,
    delimiter: str,
    expected_rows: int | None,
) -> dict[str, Any]:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from worldenergydata.marine_safety.database.models import Base
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    class RecordingImporter(MISLEImporter):
        """Keeps the accepted (case number, date) pairs as they go to the database."""

        def __init__(self, *args: Any, **kwargs: Any):
            super().__init__(*args, **kwargs)
            self.accepted_pairs: list[tuple[str, str | None]] = []
            self.duplicate_ids: list[str] = []

        def is_duplicate_parsed(self, parsed_record: dict[str, Any]) -> bool:
            repeat = super().is_duplicate_parsed(parsed_record)
            if repeat:
                self.duplicate_ids.append(str(parsed_record["source_incident_id"]))
            return repeat

        def _commit_batch(self, batch: list[Any]) -> None:
            pairs = [(str(m.source_incident_id), _iso(m.incident_date)) for m in batch]
            super()._commit_batch(batch)
            self.accepted_pairs.extend(pairs)

    before = sha256_file(input_path)
    summary: dict[str, Any] = {
        "input": input_path.name,
        "input_sha256": before,
        "source": source.strip(),
        "delimiter": "tab" if delimiter == "\t" else "comma",
        "input_rows": _count_rows(input_path, delimiter),
        "expected_rows": expected_rows,
        "status": "fail",
        "problems": [],
    }
    problems = summary["problems"]

    # Import into memory, back it up to a private temporary file, then copy
    # that file into the reserved database through its descriptor.
    engine = create_engine("sqlite://", poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            importer = RecordingImporter(input_path, session)
            try:
                stats = importer.import_data()
            except Exception as exc:  # importer failure is a failed receipt
                stats = importer.get_stats()
                problems.append(f"import failed: {exc}")
            summary["importer"] = dict(stats)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{database.name}.", suffix=".tmp", dir=database.parent
        )
        os.close(fd)
        temp = Path(temp_name)
        try:
            source_db = engine.raw_connection()
            try:
                target = sqlite3.connect(temp)
                try:
                    source_db.driver_connection.backup(target)
                finally:
                    target.close()
            finally:
                source_db.close()
            with temp.open("rb") as handle:
                db_slot.write_bytes_from(handle)
        finally:
            temp.unlink(missing_ok=True)
    finally:
        engine.dispose()

    if not db_slot.still_ours():
        raise ReceiptError(f"{database} was replaced by another process after writing")
    stored_pairs, stored_total = _read_back(database)
    if not db_slot.still_ours():
        raise ReceiptError(f"{database} was replaced by another process during readback")
    accepted_pairs = sorted(importer.accepted_pairs)
    ids = [i for i, _ in stored_pairs]
    dates = sorted(d for _, d in stored_pairs if d is not None)

    stats = summary["importer"]
    imported = stats.get("imported", 0)
    summary["stored_records"] = stored_total
    summary["accepted_ids"] = ids
    summary["distinct_ids"] = len(set(ids))
    summary["duplicate_ids"] = sorted(importer.duplicate_ids)
    summary["first_incident_date"] = dates[0] if dates else None
    summary["last_incident_date"] = dates[-1] if dates else None

    if stats.get("errors", 0) or stats.get("failed_batches", 0):
        problems.append(
            f"importer reported {stats.get('errors', 0)} errors in "
            f"{stats.get('failed_batches', 0)} failed batches"
        )
    if len(accepted_pairs) != imported:
        problems.append(f"captured {len(accepted_pairs)} accepted, importer says {imported}")
    if stored_total != len(stored_pairs):
        problems.append(f"{stored_total - len(stored_pairs)} stored incidents are not USCG")
    if stored_pairs != accepted_pairs:
        missing = sorted(set(accepted_pairs) - set(stored_pairs))
        extra = sorted(set(stored_pairs) - set(accepted_pairs))
        problems.append(
            f"database readback differs from accepted records: missing {missing[:5]}, "
            f"unexpected {extra[:5]}"
        )
    if len(set(ids)) != len(ids):
        problems.append("duplicate case numbers stored")
    read = stats.get("total_records", 0)
    if read != summary["input_rows"]:
        problems.append(f"importer read {read} rows, file has {summary['input_rows']}")
    accounted = (
        imported
        + stats.get("duplicates", 0)
        + stats.get("skipped", 0)
        + stats.get("errors", 0)
    )
    if accounted != read:
        problems.append(
            f"{read} rows read but {accounted} accounted for as imported, "
            "duplicate, skipped or error"
        )
    if expected_rows is None:
        summary["coverage"] = "unknown"
    elif summary["input_rows"] == expected_rows:
        summary["coverage"] = "complete"
    else:
        summary["coverage"] = "incomplete"
        problems.append(f"file has {summary['input_rows']} rows, expected {expected_rows}")
    if sha256_file(input_path) != before:
        problems.append("input changed during validation")
    if not problems:
        summary["status"] = "pass"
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
