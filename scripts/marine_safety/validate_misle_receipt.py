#!/usr/bin/env python
"""Validate a received USCG MISLE CSV extract offline and read it back (#153).

The command imports one explicitly named CSV into a NEW SQLite database with
the existing ``MISLEImporter``, reads the stored incidents back and writes a
JSON summary: input SHA-256, the declared source, input rows, accepted case
numbers, skipped and duplicate counts, and the first and last incident date.

It makes no network call and never changes the input. It first copies the
input once into a private snapshot, hashing it as it copies and checking every
block: a NUL byte or non-UTF-8 bytes anywhere, or a ZIP signature at offset 0, are
refused (exit 2). Every later check, the row count, the delimiter, the import
and the reported SHA-256 use that one snapshot. If the input on disk differs
from it at the end, the receipt fails. It rejects anything whose header has no
recognised case-number and incident-date column before creating output. A
header that gives both columns with comma and with tab is ambiguous and is
refused unless ``--delimiter`` names one. The whole file is parsed first
with the importer's own strict reader (``MISLEImporter.read_header`` and
``iter_rows``): a repeated mapped heading, malformed quoting (including a bare
quote inside an unquoted field) or a row whose field count differs from the
header's is refused (exit 2) with no output.

Each output is written in full through the descriptor that created it and
only then published under its name by an operation that never replaces an
existing file. On Linux the file is created unnamed (``O_TMPFILE``) and that
descriptor itself is linked to the destination, so no other process can
reach or substitute it. Elsewhere it is staged in a private (0700) directory
beside the destination and published by name (``os.link``; ``os.rename`` on
Windows); that mode trusts every process of the same account, which could
substitute the staging file at the last moment (see ``PrivateFile``). An
existing file, or one another process creates meanwhile, is refused and left
untouched (exit 2). The summary may not be the database's SQLite journal,
WAL or shared-memory name, and the database is refused while any of those
files exists, because SQLite may delete or replay them. A failed run never
removes a staging file by name; the kept staging folder is reported.
Output bytes are written in binary mode, so Windows adds no carriage returns.
On POSIX, outputs are created with mode 0600, so they are at most 0600 (owner
only). On Windows that mode bit does not restrict other users: both files
get the access list of the folder they are created in, so the command warns
there, and real receipts need a private output directory.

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
        [--expected-rows N] [--delimiter comma|tab]
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

ACCEPTED_SUFFIXES = {".csv", ".tsv", ".txt"}
WINDOWS = os.name == "nt"
DELIMITER_NAMES = {"comma": ",", "tab": "\t"}
BOUND_PUBLISH = hasattr(os, "O_TMPFILE") and os.path.isdir("/proc/self/fd")
WINDOWS_NOTE = (
    "note: on Windows the outputs get the access list of the staging folder "
    "they are created in (made inside the output folder) and are not "
    "owner-only; use a private output directory for real receipts"
)


class ReceiptError(ValueError):
    """The receipt or the requested destinations cannot be used."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_input(path: Path, folder: Path) -> tuple[Path, str]:
    """Copy the input once into ``folder``; return the copy and its SHA-256.

    Every later check and the import read this copy, so the hash, row count
    and delimiter in the summary all describe the bytes that were imported.
    Each block is checked as it is copied, so a NUL byte (RFC 4180 excludes
    it from CSV fields) or invalid UTF-8 anywhere in the file is refused
    before any output exists, not only in the first 4 KiB.
    """
    if not path.is_file():
        raise ReceiptError(f"input not found: {path}")
    if path.suffix.lower() not in ACCEPTED_SUFFIXES:
        raise ReceiptError(
            f"unsupported format {path.suffix or '(none)'}: export the MISLE "
            "tables to CSV first (Access and Excel files are not read)"
        )
    copy = folder / f"input{path.suffix.lower()}"
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")()
    offset, text = 0, False
    with path.open("rb") as src, copy.open("xb") as dst:
        for block in iter(lambda: src.read(1 << 20), b""):
            if offset == 0 and block.startswith(b"PK\x03\x04"):
                raise ReceiptError("input is binary (ZIP), not a delimited text file")
            nul = block.find(b"\x00")
            if nul >= 0:
                raise ReceiptError(
                    f"input is binary: NUL byte at offset {offset + nul}"
                )
            try:
                decoder.decode(block)
            except UnicodeDecodeError as exc:
                raise ReceiptError(
                    f"input is not UTF-8 text (byte offset about {offset + exc.start})"
                ) from None
            text = text or bool(block.strip())
            digest.update(block)
            dst.write(block)
            offset += len(block)
    try:
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise ReceiptError("input is not UTF-8 text (truncated at the end)") from None
    if not text:
        raise ReceiptError("input is empty")
    return copy, digest.hexdigest()


SQLITE_COMPANIONS = ("-journal", "-wal", "-shm")


def _norm(path: Path) -> str:
    """One spelling per destination: resolved, and case-folded where the OS folds."""
    return os.path.normcase(str(path.resolve()))


def sqlite_companions(database: Path) -> list[Path]:
    """The files SQLite keeps beside ``database`` (named relative to it)."""
    base = str(database.resolve())
    return [Path(base + suffix) for suffix in SQLITE_COMPANIONS]


def check_companions(database: Path) -> None:
    """Refuse a database whose journal, WAL or shared-memory file exists.

    SQLite treats such a file as belonging to the database: its first
    connection may replay or delete it, so a new database must not inherit one.
    """
    for companion in sqlite_companions(database):
        if os.path.lexists(companion):
            raise ReceiptError(
                f"refusing to create {database}: SQLite would treat the existing "
                f"{companion} as part of it; it was left untouched"
            )


def check_destinations(database: Path, summary: Path, source: Path) -> None:
    """Refuse outputs that exist, equal the input, each other or SQLite's files."""
    for dest in (database, summary):
        if os.path.lexists(dest):
            raise ReceiptError(f"refusing to overwrite existing file: {dest}")
        if _norm(dest) == _norm(source):
            raise ReceiptError("an output path equals the input path")
    if _norm(database) == _norm(summary):
        raise ReceiptError("database and summary must be different files")
    if _norm(summary) in {_norm(c) for c in sqlite_companions(database)}:
        raise ReceiptError(
            f"the summary {summary} is a name SQLite uses for the database's "
            "journal, WAL or shared memory, and it could delete it"
        )
    check_companions(database)


def _identity(path: Path) -> tuple[int, int]:
    info = os.stat(path)
    return info.st_dev, info.st_ino


class PrivateFile:
    """A complete output written privately, then published once.

    Every write goes through the descriptor that created the file. Publishing
    gives it the destination name with an operation that never replaces an
    existing file, so nothing appears at the destination until the content is
    complete, and whatever another process put there first is left untouched.

    Linux (bound mode): the file is created with ``O_TMPFILE`` in the
    destination folder (mode 0600). It has no name until ``publish`` links
    the descriptor itself (``linkat`` through ``/proc/self/fd``) to the
    destination. No other process can reach or substitute the file, and on
    failure closing the descriptor frees it; nothing is ever removed by name.

    Elsewhere (named mode: Windows, macOS, or a filesystem without
    ``O_TMPFILE``): the file is created with ``O_CREAT | O_EXCL`` (and
    ``O_BINARY``) in a fresh 0700 ``mkdtemp`` directory beside the destination
    and published by name (``os.link``; ``os.rename`` on Windows, after
    closing, since Windows cannot rename an open file). This mode trusts
    every process that can write in the staging directory, that is, processes
    of the same account: one of them can substitute the staging file between
    the identity check and the link or rename. The run then fails (exit 2)
    and the substitute stays at the destination; it is not deleted. When a
    run fails, the staging directory is kept and reported, never emptied by
    name. Only after a successful ``os.link`` is the staging name removed;
    that removal is by name too, so it relies on the same trust. On Windows the
    rename itself moves the name, and only the empty directory is removed.
    """

    def __init__(self, dest: Path):
        self.dest = dest
        self.published = False
        self.folder: Path | None = None
        self.path: Path | None = None
        self.fd: int | None = None
        if BOUND_PUBLISH:
            try:
                self.fd = os.open(dest.parent, os.O_TMPFILE | os.O_RDWR, 0o600)
            except OSError:  # this filesystem has no O_TMPFILE: use a name
                self.fd = None
        if self.fd is None:
            self.folder = Path(
                tempfile.mkdtemp(
                    prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent
                )
            )
            self.path = self.folder / dest.name
            flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            try:
                self.fd = os.open(self.path, flags, 0o600)
            except BaseException:
                os.rmdir(self.folder)
                raise
        info = os.fstat(self.fd)
        self.ident = (info.st_dev, info.st_ino)

    def _staged_is_ours(self) -> bool:
        if self.path is None:
            return True  # bound mode: the file has no name to substitute
        try:
            return _identity(self.path) == self.ident
        except FileNotFoundError:
            return False

    def write_bytes(self, data: bytes) -> None:
        """Write ``data`` through the creating descriptor (not by name)."""
        assert self.fd is not None, "already closed"
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.ftruncate(self.fd, 0)
        view = memoryview(data)
        while view:
            view = view[os.write(self.fd, view) :]
        os.fsync(self.fd)

    def publish(self) -> None:
        """Give the staged file its destination name, or ReceiptError."""
        if not self._staged_is_ours():
            raise ReceiptError(
                f"staging file {self.path} was replaced by another process; "
                f"nothing was published at {self.dest}"
            )
        try:
            if self.path is None:
                proc = os.open("/proc/self/fd", os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.link(
                        str(self.fd),
                        os.path.abspath(self.dest),
                        src_dir_fd=proc,
                        follow_symlinks=True,
                    )
                finally:
                    os.close(proc)
            elif os.name == "nt":
                self._close()  # Windows cannot rename a file that is open
                os.rename(self.path, self.dest)
            else:
                os.link(self.path, self.dest)
        except FileExistsError:
            raise ReceiptError(
                f"{self.dest} was created by another process during this run; "
                "it was left untouched"
            ) from None
        self.published = True
        if not self.still_published():
            raise ReceiptError(
                f"{self.dest} is not the file this run wrote (replaced by another "
                "process); it was left untouched"
            )
        self.discard()

    def still_published(self) -> bool:
        try:
            return self.published and _identity(self.dest) == self.ident
        except FileNotFoundError:
            return False

    def _close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def discard(self) -> str | None:
        """Close the descriptor and clean up; return a kept staging folder.

        Bound mode has nothing to remove. In named mode the staging name is
        removed only after this file was published intact; otherwise the
        staging folder is kept as it is and its path returned for the report.
        """
        self._close()
        if self.folder is None or not self.folder.exists():
            return None
        if self.still_published() and self._staged_is_ours() and self.path.exists():
            self.path.unlink()  # trusts same-account processes (see class note)
        try:
            os.rmdir(self.folder)
        except OSError:  # not empty: kept, never emptied by name
            return str(self.folder)
        return None


def stage_destinations(
    database: Path, summary: Path
) -> tuple[PrivateFile, PrivateFile]:
    for dest in (database, summary):
        dest.parent.mkdir(parents=True, exist_ok=True)
    db = PrivateFile(database)
    try:
        return db, PrivateFile(summary)
    except BaseException:
        db.discard()
        raise


def read_table(path: Path, delimiter: str | None = None) -> tuple[str, int]:
    """The importer's delimiter and data-row count, or ReceiptError.

    The whole file is parsed with the importer's own strict reader before any
    output exists: the header is the full first CSV record (a quoted newline
    stays inside its heading), a repeated mapped heading, malformed quoting or
    a row whose field count differs from the header's is refused. A header
    that both comma and tab split into a case number and a date is refused
    unless ``delimiter`` names one.
    """
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    try:
        found, _ = MISLEImporter.read_header(path, delimiter)
    except ValueError as exc:
        raise ReceiptError(
            f"input refused: {exc} with --delimiter comma or --delimiter tab"
        ) from None
    if found is None:
        raise ReceiptError(
            "header has no recognised case-number column "
            f"({', '.join(sorted(MISLEImporter.ID_COLUMNS))}) and incident-date "
            f"column ({', '.join(sorted(MISLEImporter.DATE_COLUMNS))}) "
            "separated by " + ("comma or tab" if delimiter is None else repr(delimiter))
        )
    try:
        rows = sum(1 for _ in MISLEImporter.iter_rows(path, found))
    except ValueError as exc:
        raise ReceiptError(f"input refused: {exc}") from None
    return found, rows


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _read_back(database: Path) -> tuple[list[tuple[str, str | None]], int]:
    """USCG (case number, date) pairs and the total incident count from the file."""
    uri = f"{database.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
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
    delimiter: str | None = None,
) -> dict[str, Any]:
    """Import, read back and write the summary. Returns the summary dict.

    ``delimiter`` ("comma", "tab", or None to detect) is needed only for a
    header that both split into a case-number and a date column.
    """
    if not source or not source.strip():
        raise ReceiptError("--source must name where the file came from")
    if expected_rows is not None and expected_rows < 0:
        raise ReceiptError("--expected-rows must be zero or more")
    if delimiter is not None and delimiter not in DELIMITER_NAMES:
        raise ReceiptError("--delimiter must be comma or tab")
    if not hasattr(sqlite3.Connection, "serialize"):
        raise ReceiptError("Python 3.11 or later is needed (sqlite3 serialize)")
    chosen = DELIMITER_NAMES.get(delimiter) if delimiter else None
    with tempfile.TemporaryDirectory(prefix="misle-receipt-") as folder:
        snapshot, digest = snapshot_input(input_path, Path(folder))
        delimiter, input_rows = read_table(snapshot, chosen)
        check_destinations(database, summary_path, input_path)
        return _validate_snapshot(
            input_path,
            snapshot,
            digest,
            source,
            database,
            summary_path,
            delimiter,
            input_rows,
            expected_rows,
        )


def _validate_snapshot(
    input_path: Path,
    snapshot: Path,
    digest: str,
    source: str,
    database: Path,
    summary_path: Path,
    delimiter: str,
    input_rows: int,
    expected_rows: int | None,
) -> dict[str, Any]:
    db_file, summary_file = stage_destinations(database, summary_path)
    try:
        summary = _import_and_check(
            snapshot, digest, source, db_file, delimiter, input_rows, expected_rows
        )
        summary["input"] = input_path.name
        try:
            unchanged = sha256_file(input_path) == digest
        except OSError:  # removed or locked meanwhile
            unchanged = False
        if not unchanged:
            summary["problems"].append("input changed during validation")
            summary["status"] = "fail"
        payload = json.dumps(summary, indent=2, sort_keys=True) + "\n"
        summary_file.write_bytes(payload.encode("utf-8"))
        try:
            summary_file.publish()
        except ReceiptError as exc:
            raise ReceiptError(
                f"{exc}; the database {database} was already written in full"
            ) from None
        return summary
    except ReceiptError as exc:
        kept = [k for k in (db_file.discard(), summary_file.discard()) if k]
        if kept:
            raise ReceiptError(
                f"{exc}; staging kept for inspection, not deleted: {', '.join(kept)}"
            ) from None
        raise
    finally:
        db_file.discard()
        summary_file.discard()


def _import_and_check(
    input_path: Path,
    digest: str,
    source: str,
    db_file: PrivateFile,
    delimiter: str,
    input_rows: int,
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

    summary: dict[str, Any] = {
        "input": input_path.name,
        "input_sha256": digest,  # taken while copying the snapshot
        "source": source.strip(),
        "delimiter": "tab" if delimiter == "\t" else "comma",
        "input_rows": input_rows,
        "expected_rows": expected_rows,
        "status": "fail",
        "problems": [],
    }
    problems = summary["problems"]

    # Import into memory, back it up to the private file, close every handle,
    # publish it without replacing anything, then read the published file back.
    database = db_file.dest
    engine = create_engine("sqlite://", poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            importer = RecordingImporter(input_path, session, delimiter=delimiter)
            try:
                stats = importer.import_data()
            except Exception as exc:  # importer failure is a failed receipt
                stats = importer.get_stats()
                problems.append(f"import failed: {exc}")
            summary["importer"] = dict(stats)
        source_db = engine.raw_connection()
        try:
            # The whole database as bytes, written through the staging
            # descriptor; SQLite never opens the staging name.
            image = source_db.driver_connection.serialize()
        finally:
            source_db.close()
    finally:
        engine.dispose()
    db_file.write_bytes(image)
    check_companions(database)  # one may have appeared since the first check
    db_file.publish()

    stored_pairs, stored_total = _read_back(database)
    if not db_file.still_published():
        raise ReceiptError(
            f"{database} was replaced by another process during readback"
        )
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
        problems.append(
            f"captured {len(accepted_pairs)} accepted, importer says {imported}"
        )
    if stored_total != len(stored_pairs):
        problems.append(
            f"{stored_total - len(stored_pairs)} stored incidents are not USCG"
        )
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
        problems.append(
            f"file has {summary['input_rows']} rows, expected {expected_rows}"
        )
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
    parser.add_argument(
        "--delimiter",
        choices=sorted(DELIMITER_NAMES),
        default=None,
        help="needed only when the header is ambiguous",
    )
    args = parser.parse_args(argv)
    if WINDOWS:
        print(f"validate_misle_receipt: {WINDOWS_NOTE}", file=sys.stderr)
    try:
        summary = validate_receipt(
            args.input,
            args.source,
            args.database,
            args.summary,
            args.expected_rows,
            args.delimiter,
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
