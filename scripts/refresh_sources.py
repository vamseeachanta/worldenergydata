"""Check overdue public sources in order of use. Run with --dry to preview."""

from __future__ import annotations

import argparse
import csv
import errno
import hashlib
import io
import json
import os
import re
import shutil
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import requests

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.audit.data_freshness_scorecard import (
    UKCS_TABLE,
    _load_json,
    _output_directories,
    _parse_datetime,
    column_signature,
    default_data_root,
    read_scorecard,
)
from scripts.source_tables import ADAPTERS
from worldenergydata.scheduler.output import validate_output_dir


def usage(project: Path) -> Counter:
    """Count distinct Python callers outside each domain, excluding this command."""
    counts = Counter()
    imports = re.compile(r"^\s*(?:from|import)\s+worldenergydata\.(\w+)", re.M)
    for tree in ("src", "packages", "scripts"):
        for path in (project / tree).rglob("*.py"):
            if path.is_symlink() or path.name in (
                "source_tables.py",
                "refresh_sources.py",
            ):
                continue
            for name in set(
                imports.findall(path.read_text(encoding="utf-8", errors="replace"))
            ):
                if name not in path.relative_to(project).parts:
                    counts[
                        {"eia": "eia_us", "spain": "spain_cores"}.get(name, name)
                    ] += 1
    return counts


def digest(path: Path) -> str:
    """Hash a readable file Path, including files larger than memory."""
    validate_output_dir(path)
    if not isinstance(path, Path):
        raise TypeError("expected a file Path")
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


class Downloads:
    """Only publish conditional request state together with accepted tables."""

    def __init__(self, root, stage):
        self.root = root / ".http"
        self.stage = stage / ".http"
        self.receipts = {}
        self.transferred = 0

    def __call__(self, url, params=None):
        address = requests.Request("GET", url, params=params).prepare().url
        key = hashlib.sha256(address.encode()).hexdigest()
        held = self.root / key
        receipt = self.root / (key + ".json")
        previous = {}
        if receipt.is_file() and held.is_file():
            saved = json.loads(receipt.read_text())
            if saved["sha256"] == digest(held):
                previous = saved
        headers = {}
        if previous.get("etag"):
            headers["If-None-Match"] = previous["etag"]
        if previous.get("modified"):
            headers["If-Modified-Since"] = previous["modified"]
        response = requests.get(address, headers=headers, timeout=(15, 180))
        if response.status_code == 304 and headers:
            self.receipts[address] = previous
            return held.read_bytes()
        if response.status_code != 200:
            raise ValueError(f"HTTP {response.status_code}")
        body = response.content
        self.transferred += len(body)
        checksum = hashlib.sha256(body).hexdigest()
        info = dict(
            sha256=checksum,
            etag=response.headers.get("ETag"),
            modified=response.headers.get("Last-Modified"),
        )
        self.receipts[address] = info
        if info != previous:
            self.stage.mkdir(exist_ok=True)
            if checksum != previous.get("sha256"):
                (self.stage / key).write_bytes(body)
            write_json(self.stage / receipt.name, info)
        return body


def csv_shape(stream):
    rows = csv.reader(stream, strict=True)
    columns = next(rows, [])
    if not columns or not all(columns) or len(set(columns)) != len(columns):
        raise ValueError("invalid header")
    count = 0
    for row in rows:
        if len(row) != len(columns):
            raise ValueError("malformed row")
        count += 1
    return count, columns


def shape(path):
    """Read back the actual staged files, including the CSV inside USWTDB."""
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        file = pq.ParquetFile(path)
        return file.metadata.num_rows, file.schema_arrow.names
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            (member,) = [m for m in archive.namelist() if m.lower().endswith(".csv")]
            with archive.open(member) as data:
                return csv_shape(
                    io.TextIOWrapper(data, encoding="utf-8-sig", newline="")
                )
    encoding = "latin1" if path.suffix == ".txt" else "utf-8-sig"
    with path.open(encoding=encoding, newline="") as data:
        return csv_shape(data)


def check_count(name, old, new):
    """Check a nonblank table name and two nonnegative integer scalars."""
    from worldenergydata.bsee.analysis.annual_duration_summary import _integer, _label

    _label(name, "table")
    old = _integer(old, "old")
    new = _integer(new, "new")
    if old < 0 or new <= 0 or new * 100 < old * 95:
        raise ValueError(f"{name} rejected {old} -> {new} rows")


def table_key(name):
    """Match like tables across dated UKCS and ANP output names."""
    name = re.sub(r"^ukcs_production_\d{4}_monthly[.]parquet$", "ukcs_monthly", name)
    return re.sub(r"^anp_production_\d{4}_\d{2}[.]parquet$", "anp_monthly", name)


def validate(stage, live, tables, before, known):
    if not tables or len(tables) != len(set(tables)):
        raise ValueError("missing or duplicate tables")
    known = {table_key(name): value for name, value in known.items()}
    missing = set(known) - {table_key(name) for name in tables}
    if missing:
        raise ValueError(f"missing tables {sorted(missing)}")
    inventory = {}
    new_schemas = []
    for name in tables:
        count, columns = shape(stage / name)
        held = live / name
        key = table_key(name)
        if key in known and column_signature(columns) != known[key]:
            raise ValueError(f"{name} columns changed")
        old_count = 0
        if held.is_file():
            old_count, old_columns = shape(held)
            if columns != old_columns:
                raise ValueError(f"{name} columns changed")
        elif key not in known:
            new_schemas.append(name)
        check_count(name, old_count, count)
        inventory[name] = dict(rows=count, columns=columns)
    total = sum(t["rows"] for t in inventory.values())
    check_count("source", before, total)
    return total, inventory, new_schemas


def install(source: Path, dest: Path) -> None:
    """Replace a file Path from a staged file Path, even across volumes."""
    for path in (source, dest):
        validate_output_dir(path)
        if not isinstance(path, Path):
            raise TypeError("expected a file Path")
    try:
        source.replace(dest)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        # Never open the live file for writing. Verify the copy on its
        # destination volume before the single rename that commits it.
        candidate = dest.with_name(f".{uuid4().hex}.new")
        try:
            shutil.copyfile(source, candidate)
            if digest(candidate) != digest(source):
                raise OSError("incomplete cross-volume copy")
            os.replace(candidate, dest)
        except OSError:
            candidate.unlink(missing_ok=True)
            raise


def publish(files, work: Path) -> None:
    """Install a nonempty list or tuple of (source, destination) Path pairs.

    Sources live under the staging directory Path. Save originals beside
    their destinations before replacing anything that may need restoring.
    """
    validate_output_dir(work)
    if not isinstance(work, Path) or not work.is_dir():
        raise ValueError("expected a staging directory Path")
    if not isinstance(files, (list, tuple)) or not files:
        raise ValueError("expected staged files")
    for source, dest in files:
        for path in (source, dest):
            validate_output_dir(path)
            if not isinstance(path, Path):
                raise TypeError("expected file Paths")
        if not source.resolve().is_relative_to(work.resolve()):
            raise ValueError("source outside staging directory")

    replaced = []
    disposable = set()
    try:
        for source, dest in files:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                raise ValueError("symlink destination")
            backup = None
            if dest.exists():
                backup = dest.with_name(f"{dest.name}.{uuid4().hex}.recovery")
                disposable.add(backup)
                try:
                    os.link(dest, backup)
                except OSError:
                    shutil.copy2(dest, backup)
            install(source, dest)
            replaced.append((dest, backup))
    except BaseException as error:
        # Unwind on interruption too. Keep every installed file's original
        # until its own restore succeeds, even if rollback is interrupted.
        disposable.difference_update(backup for _, backup in replaced)
        pending = []
        for dest, backup in reversed(replaced):
            try:
                if backup is None:
                    dest.unlink(missing_ok=True)
                else:
                    install(backup, dest)
                    disposable.add(backup)
            except Exception as rollback_error:
                if backup is None:
                    pending.append(f"remove {dest} ({rollback_error})")
                else:
                    pending.append(f"restore {dest.name} from {backup}")
        if pending:
            raise OSError(
                f"{error}. Rollback incomplete. " + ", ".join(pending)
            ) from error
        raise
    finally:
        for backup in disposable:
            try:
                backup.unlink(missing_ok=True)
            except OSError as error:
                print(f"Unused backup {backup}: {error}", file=sys.stderr)


def refresh(name, row, root, output, now, known):
    """Refresh a registered source at an aware instant under a data root Path.

    Supply a relative output path, a dictionary of nonblank table names to
    nonblank signatures and the live scorecard row with a nonnegative count
    and positive interval in days (Python or NumPy integers). UKCS uses
    dated production filenames or an ISO last_refresh for its held year.
    """
    from worldenergydata.bsee.analysis.annual_duration_summary import _integer, _label

    if _label(name, "source") not in ADAPTERS:
        raise ValueError("unknown refresh source")
    if not isinstance(row, dict) or not isinstance(known, dict):
        raise TypeError("expected a scorecard row and table signatures")
    known_years = set()
    for filename, signature in known.items():
        _label(filename, "table")
        _label(signature, "signature")
        if name == "ukcs":
            match = UKCS_TABLE.fullmatch(filename)
            if not match:
                raise ValueError("invalid UKCS production filename")
            known_years.add(int(match[1]))
    before = _integer(row.get("record_count"), "record_count")
    interval = _integer(row.get("refresh_interval_days"), "refresh_interval_days")
    if before < 0 or interval <= 0:
        raise ValueError("invalid source count or interval")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("expected a timezone-aware check time")
    now = now.astimezone(timezone.utc)
    validate_output_dir(output)
    relative = Path(output)
    if (
        not isinstance(root, Path)
        or relative.anchor
        or not relative.parts
        or ".." in relative.parts
    ):
        raise ValueError("expected a root Path and relative output path")
    live = root / relative
    if not live.resolve().is_relative_to(root.resolve()):
        raise ValueError("source folder outside data root")
    with TemporaryDirectory(prefix="public-refresh-") as temp:
        work = Path(temp)
        stage = work / "data"
        stage.mkdir()
        fetch = Downloads(root, work)
        if name == "wind":
            tables = ADAPTERS[name](stage, fetch, live=live)
        elif name == "ukcs":
            # The saved card predates dated UKCS signatures. Once available
            # the filename identifies the year even on a January check.
            if not known_years:
                last = _parse_datetime(row.get("last_refresh"))
                if last is None:
                    raise ValueError("missing UKCS production year")
                known_years.add(last.year)
            held_year = max(known_years)
            tables = []
            years = {now.year, now.year - 1, held_year}
            for year in sorted(years, reverse=True):
                tables.extend(ADAPTERS[name](stage, fetch, year=year))
            if not tables and held_year < now.year:
                return dict(
                    status="waiting",
                    after=before,
                    changed=[],
                    downloaded_bytes=fetch.transferred,
                )
            # Count only like years. A new release cannot compensate for a
            # short held year, nor can an older release replace a newer one.
            required = {
                f"ukcs_production_{year}_monthly.parquet"
                for year in years & known_years
            }
            if missing := required.difference(tables):
                raise ValueError(f"missing UKCS production tables {sorted(missing)}")
        else:
            tables = ADAPTERS[name](stage, fetch)
        manifest = live / "manifest.json"
        baseline = live
        if (
            not manifest.exists()
            and name in ("cost", "wind", "oil_price")
            and not live.exists()
        ):
            baseline = ROOT / "data/modules" / name
        total, inventory, first = validate(stage, baseline, tables, before, known)
        if name == "ukcs":
            held_name = max(required)
            check_count(held_name, before, inventory[held_name]["rows"])
            total = inventory[max(inventory)]["rows"]
        # A scheduler can replace both the manifest and the live tables.
        # Growth in one table must not hide a loss in another.
        accepted = live / "_accepted.json"
        previous = _load_json(accepted).get("tables", {})
        for filename in inventory.keys() & previous.keys():
            check_count(
                filename, previous[filename]["rows"], inventory[filename]["rows"]
            )
        changed = []
        files = []
        for path in sorted(stage.rglob("*")):
            if not path.is_file():
                continue
            # NSTA writes a cache CSV even for a year with no release.
            if (
                name == "ukcs"
                and path.suffix == ".csv"
                and not path.with_suffix(".parquet").is_file()
            ):
                continue
            relative = path.relative_to(stage)
            dest = live / relative
            if not dest.resolve().is_relative_to(live.resolve()):
                raise ValueError("table outside source directory")
            if dest.is_file():
                if digest(dest) == digest(path):
                    continue
                if name == "metocean" and path.suffix == ".parquet":
                    import pyarrow.parquet as pq

                    held = pq.read_table(dest).drop(["fetch_time"])
                    if held.equals(pq.read_table(path).drop(["fetch_time"])):
                        continue
            if relative.as_posix() in inventory:
                changed.append(relative.as_posix())
            files.append((path, dest))
        for path in fetch.stage.glob("*"):
            files.append((path, fetch.root / path.name))
        stamp = now.isoformat()
        write_json(
            work / "metadata", dict(module=name, last_refresh=stamp, record_count=total)
        )
        write_json(
            work / "manifest",
            dict(
                job_name=f"{name}_refresh",
                status="success",
                last_success_ts=stamp,
                records_updated=total,
                refresh_interval_days=interval,
                tables=inventory,
                requests=fetch.receipts,
            ),
        )
        shutil.copyfile(work / "manifest", work / "accepted")
        files.extend(
            [
                (work / "accepted", accepted),
                (work / "metadata", live / "_metadata.json"),
                (work / "manifest", manifest),
            ]
        )
        publish(files, work)
        return dict(
            status="updated" if changed else "unchanged",
            after=total,
            changed=changed,
            new_schemas=first,
            downloaded_bytes=fetch.transferred,
        )


def run(project, root, *, dry=False, now=None):
    """Check stale rows for project and data Paths at an optional aware instant."""
    if now is None:
        now = datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("expected a timezone-aware check time")
    now = now.astimezone(timezone.utc)
    card = read_scorecard(project, data_root=root, now=now)
    outputs = _output_directories(project)
    due = [
        name
        for name, row in card["modules"].items()
        if row.get("refresh_interval_days") and row["freshness_status"] == "stale"
    ]
    if not due:
        print("No sources due.")
        return 0
    counts = usage(project)
    failed = False
    for name in sorted(due, key=lambda n: (-counts[n], n)):
        row = card["modules"][name]
        if dry:
            print(
                name,
                f'last={row["last_refresh"]} interval={row["refresh_interval_days"]}d callers={counts[name]}',
            )
            continue
        root.mkdir(parents=True, exist_ok=True)
        result = dict(
            source=name, checked_at=now.isoformat(), before=row["record_count"]
        )
        with (root / "refresh.jsonl").open("a", encoding="utf-8") as log:
            try:
                result.update(
                    refresh(
                        name,
                        row,
                        root,
                        outputs.get(name, f"modules/{name}"),
                        now,
                        card.get("column_signatures", {}).get(name, {}),
                    )
                )
            except Exception as exc:
                failed = True
                detail = getattr(exc, "strerror", None) or str(exc)
                result.update(
                    status="failed",
                    after=row["record_count"],
                    error=f"{type(exc).__name__}: {detail}",
                )
            line = json.dumps(result)
            print(line, file=log)
            print(line, flush=True)
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry", action="store_true", help="list due sources without network or writes"
    )
    parser.add_argument("--data-root", type=Path, default=default_data_root(ROOT))
    args = parser.parse_args(argv)
    return run(ROOT, args.data_root, dry=args.dry)


if __name__ == "__main__":
    raise SystemExit(main())
