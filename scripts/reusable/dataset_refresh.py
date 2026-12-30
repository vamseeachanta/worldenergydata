#!/usr/bin/env python3
"""Refresh a public UTF-8 CSV using one YAML contract.

List the exact ordered columns and unique key_columns. Set expected_rows
to a positive integer or [minimum, maximum]. Give each measured column a
unit in units and inclusive decimal bounds in ranges. If the CSV publishes
units in separate fields, map measures to those fields in unit_columns.
Otherwise units are declarations. Values are never converted or filled.

The snapshot holds the original CSV text and its receipt. Standard output
reports the receipt and row counts relative to the last accepted snapshot.
Keys and values compare as CSV fields, ignoring row order and line endings.
A write moves the existing snapshot aside and links the new one in. If the
snapshot changes or reappears meanwhile, the save is kept and the run fails.
Writes need hard-link support.

Example:
  python scripts/reusable/dataset_refresh.py scripts/reusable/examples/wti-monthly.yaml --dry
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import sys
import urllib.request
from contextlib import ExitStack
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import yaml

MAX_BYTES = 64 * 1024 * 1024
REQUIRED = {
    "source",
    "allowed_host",
    "columns",
    "key_columns",
    "units",
    "expected_rows",
    "ranges",
}


class ContractLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise ValueError("duplicate YAML field")
        return mapping


def number(value, label):
    text = str(value)
    if not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text
    ):
        raise ValueError(f"{label}: expected a finite decimal")
    return Decimal(text)


# Preserve decimal bounds exactly, including at a check's endpoints.
ContractLoader.add_constructor(
    "tag:yaml.org,2002:float", lambda loader, node: number(node.value, "bound")
)


def integer(loader, node):
    if not re.fullmatch(r"[+-]?(?:0|[1-9][0-9]*)", node.value):
        raise ValueError("use unambiguous base-10 integers")
    return int(node.value)


ContractLoader.add_constructor("tag:yaml.org,2002:int", integer)


def check_source(url, host):
    if (
        not isinstance(host, str)
        or not re.fullmatch(
            r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
        )
        or host.endswith((".local", ".localhost", ".internal"))
    ):
        raise ValueError("allowed_host must be a public DNS name")
    if not isinstance(url, str) or re.search(r"[\s\\#\x00-\x1f\x7f]", url):
        raise ValueError("invalid source URL")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != host:
        raise ValueError(
            "source must use HTTPS on exactly allowed_host without credentials or port"
        )


class PublicConnection(HTTPSConnection):
    def connect(self):
        if self._tunnel_host:
            # An HTTPS proxy is responsible for destination DNS and egress policy.
            return super().connect()
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for *_, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if not ip.is_global or ip.is_multicast:
                raise ValueError("source resolved to a non-public address")
        # Connect to a checked address without resolving the name a second time.
        address = addresses[0][-1]
        sock = socket.create_connection(address[:2], self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(PublicConnection, request)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("source redirected; review its address")


def download(url: str, host: str, *, timeout: int = 20) -> bytes:
    """Bound the download and reject redirects before contacting their targets."""
    check_source(url, host)
    request = urllib.request.Request(
        url, headers={"User-Agent": "worldenergydata-refresh/1.0"}
    )
    with urllib.request.build_opener(NoRedirect, PublicHTTPSHandler).open(
        request, timeout=timeout
    ) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("expected a complete response at the original source")
        content = response.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise ValueError("download exceeds the size limit")
        length = response.headers.get("Content-Length")
        if length is not None and int(length) != len(content):
            raise ValueError("incomplete download")
    return content


def receipt(content: bytes, retrieved_utc: str) -> dict:
    return {
        "retrieved_utc": retrieved_utc,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
    }


def names(items):
    return (
        isinstance(items, list)
        and items
        and all(isinstance(item, str) and item.strip() for item in items)
        and len(items) == len(set(items))
    )


def bounds(pair, field):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError(f"{field}: expected [minimum, maximum]")
    low, high = (number(v, field) for v in pair)
    if low > high:
        raise ValueError(f"{field}: reversed range")
    return low, high


def contract(path):
    if not path.is_file():
        raise ValueError(f"missing or non-regular config: {path}")
    spec = yaml.load(path.read_text(encoding="utf-8"), Loader=ContractLoader)
    if not isinstance(spec, dict) or set(spec) - {"unit_columns"} != REQUIRED:
        raise ValueError(
            f"expected YAML fields {sorted(REQUIRED)} and optional unit_columns"
        )
    check_source(spec["source"], spec["allowed_host"])
    columns, keys = spec["columns"], spec["key_columns"]
    if not names(columns) or not names(keys) or not set(keys) <= set(columns):
        raise ValueError("columns and key_columns must list unique, known names")
    rows = spec["expected_rows"]
    if type(rows) is int:
        rows = [rows, rows]
    bounds(rows, "expected_rows")
    if any(type(n) is not int or n < 1 for n in rows):
        raise ValueError("expected_rows must use positive integers")
    spec["expected_rows"] = rows
    units, ranges = spec["units"], spec["ranges"]
    fields = spec.setdefault("unit_columns", {})
    if not all(isinstance(m, dict) for m in (units, ranges, fields)) or not units:
        raise ValueError("expected nonempty units and ranges mappings")
    if (
        set(units) != set(ranges)
        or not set(units) <= set(columns)
        or not set(fields) <= set(units)
    ):
        raise ValueError("units and ranges must cover the same known measures")
    for name, unit in units.items():
        if not isinstance(unit, str) or not unit.strip():
            raise ValueError(f"{name}: missing unit")
        if name in fields and fields[name] not in columns:
            raise ValueError(f"{name}: unknown unit column")
        ranges[name] = bounds(ranges[name], name)
    return spec


def table(text, spec, *, previous=False):
    reader = csv.reader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    columns = spec["columns"]
    if "\0" in text or next(reader, None) != columns:
        raise ValueError(f"expected CSV header {columns}")
    rows = {}
    minimum, maximum = spec["expected_rows"]
    for line, row in enumerate(reader, 2):
        if len(row) != len(columns):
            raise ValueError(f"row {line}: unexpected width")
        values = dict(zip(columns, row))
        key = tuple(values[k] for k in spec["key_columns"])
        if not all(part.strip() for part in key) or key in rows:
            raise ValueError(f"row {line}: empty or duplicate key")
        rows[key] = row
        if previous:
            continue  # Previous releases can have different acceptance limits.
        if len(rows) > maximum:
            raise ValueError(f"too many rows (maximum {maximum})")
        for name, (low, high) in spec["ranges"].items():
            value = number(values[name], f"row {line} {name}")
            if not low <= value <= high:
                raise ValueError(f"row {line} {name}: outside range [{low}, {high}]")
        for name, column in spec["unit_columns"].items():
            if values[column] != spec["units"][name]:
                raise ValueError(f"row {line} {name}: unexpected unit in {column}")
    if not previous and len(rows) < minimum:
        raise ValueError(f"too few rows (minimum {minimum})")
    return rows


def snapshot_bytes(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("snapshot must be a regular file")
    if not path.parent.is_dir():
        raise ValueError("snapshot directory does not exist")
    return path.read_bytes() if path.exists() else None


def baseline(path, identity, spec):
    return parse_baseline(snapshot_bytes(path), identity, spec)


def parse_baseline(original, identity, spec):
    if original is None:
        return {}, {}
    saved = json.loads(original.decode("utf-8"))
    if not isinstance(saved, dict) or not isinstance(saved.get("csv"), str):
        raise ValueError("invalid snapshot")
    if any(saved.get(k) != v for k, v in identity.items()):
        raise ValueError(
            "snapshot source, key or units changed; review before starting a new snapshot"
        )
    if hashlib.sha256(saved["csv"].encode()).hexdigest() != saved.get("sha256"):
        raise ValueError("snapshot hash mismatch")
    return table(saved.pop("csv"), spec, previous=True), saved


def refresh(config: Path, output: Path, dry: bool, show_keys: bool = False):
    spec = contract(config)
    identity = {k: spec[k] for k in ("source", "key_columns", "units", "unit_columns")}
    original = snapshot_bytes(output)
    old, previous = parse_baseline(original, identity, spec)
    content = download(spec["source"], spec["allowed_host"])
    today = datetime.now(timezone.utc).date().isoformat()
    text = content.decode("utf-8")
    rows = table(text, spec)
    record = {**identity, **receipt(content, today), "rows": len(rows)}
    keys = {
        "added": rows.keys() - old.keys(),
        "removed": old.keys() - rows.keys(),
        "changed": {k for k in rows.keys() & old.keys() if rows[k] != old[k]},
    }
    report = {**record, "previous_sha256": previous.get("sha256")}
    report["diff"] = {action: len(group) for action, group in keys.items()}
    if show_keys:
        report["keys"] = {action: sorted(group) for action, group in keys.items()}
    with ExitStack() as cleanup:
        staged = None
        if not dry and record != previous:
            directory = cleanup.enter_context(TemporaryDirectory(dir=output.parent))
            staged = Path(directory) / "snapshot.json"
            staged.write_text(
                json.dumps({**record, "csv": text}, sort_keys=True), encoding="utf-8"
            )
            # Serialize commits per destination, leaving downloads independent.
            lock = output.with_name(f".{output.name}.lock")
            lock.mkdir()
            cleanup.callback(lock.rmdir)
        if snapshot_bytes(output) != original:
            raise ValueError("snapshot changed during refresh; retry")
        if staged is not None:
            publish(staged, output, original)
    return report


def publish(staged, output, original):
    """Link the staged snapshot in, never overwriting an independent save.

    An existing snapshot is first moved aside. A save made before the move
    shows in the displaced copy and one made after it occupies the output,
    which the exclusive link refuses. Either way the save is restored or kept.
    """
    aside = None
    try:
        if original is not None:
            aside = Path(staged.parent, "displaced.json")
            os.replace(output, aside)
            if aside.read_bytes() != original:
                raise ValueError("snapshot changed during refresh; retry")
        output.hardlink_to(staged)  # Never replace a concurrent creation.
        if aside is not None and aside.read_bytes() != original:
            raise ValueError("snapshot changed during refresh; retry")
    except BaseException:
        if output.exists() and output.samefile(staged):
            output.unlink()
        if aside is not None and aside.exists():
            try:
                os.link(aside, output)
            except FileExistsError:
                if aside.read_bytes() != original:
                    kept = output.with_name(f"{output.name}.displaced-{os.getpid()}")
                    os.link(aside, kept)
                    raise ValueError(
                        f"snapshot changed during refresh; earlier save kept as {kept}"
                    ) from None
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path, help="YAML contract")
    parser.add_argument(
        "--output",
        type=Path,
        help="snapshot path (default: CONFIG.snapshot.json beside YAML)",
    )
    parser.add_argument(
        "--dry", action="store_true", help="fetch, validate and compare without writing"
    )
    parser.add_argument(
        "--show-keys",
        action="store_true",
        help="include sorted key tuples for each difference",
    )
    args = parser.parse_args(argv)
    try:
        output = args.output or args.config.with_suffix(".snapshot.json")
        print(
            json.dumps(
                refresh(args.config, output, args.dry, args.show_keys), sort_keys=True
            )
        )
    except (
        OSError,
        HTTPException,
        ValueError,
        InvalidOperation,
        csv.Error,
        yaml.YAMLError,
    ) as error:
        print(f"dataset_refresh: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
