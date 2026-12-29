"""Check overdue public sources in order of use. Run with --dry to preview."""

from __future__ import annotations

import argparse
import csv
import errno
import hashlib
import io
import json
import re
import shutil
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.audit.data_freshness_scorecard import (
    _output_directories,
    column_signature,
    default_data_root,
    read_scorecard,
)
from scripts.source_tables import ADAPTERS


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


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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
    if new <= 0 or new * 100 < old * 95:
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


def install(source, dest):
    """Prefer a rename. On separate mounts copy validated bytes and read back."""
    try:
        source.replace(dest)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.copyfile(source, dest)
        if digest(dest) != digest(source):
            raise OSError("incomplete cross-volume copy")


def publish(files, work):
    """Keep rollback copies in the caller's temporary folder through publication."""
    replaced = []
    try:
        for source, dest in files:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                raise ValueError("symlink destination")
            backup = None
            if dest.exists():
                backup = work / f"previous-{len(replaced)}"
                shutil.copy2(dest, backup)
            replaced.append((dest, backup))
            install(source, dest)
    except (OSError, ValueError):
        for dest, backup in reversed(replaced):
            if backup is None:
                dest.unlink(missing_ok=True)
            else:
                install(backup, dest)
        raise


def refresh(name, row, root, output, now, known):
    live = root / output
    if not live.resolve().is_relative_to(root.resolve()):
        raise ValueError("source folder outside data root")
    with TemporaryDirectory(prefix="public-refresh-") as temp:
        work = Path(temp)
        stage = work / "data"
        stage.mkdir()
        fetch = Downloads(root, work)
        tables = ADAPTERS[name](stage, fetch)
        before = row["record_count"]
        manifest = live / "manifest.json"
        baseline = live
        if (
            not manifest.exists()
            and name in ("cost", "wind", "oil_price")
            and not live.exists()
        ):
            baseline = ROOT / "data/modules" / name
        total, inventory, first = validate(stage, baseline, tables, before, known)
        changed = []
        files = []
        for path in sorted(stage.rglob("*")):
            if not path.is_file():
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
                refresh_interval_days=row["refresh_interval_days"],
                tables=inventory,
                requests=fetch.receipts,
            ),
        )
        files.extend(
            [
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
    now = now or datetime.now(timezone.utc)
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
                detail = exc.strerror if isinstance(exc, OSError) else str(exc)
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
