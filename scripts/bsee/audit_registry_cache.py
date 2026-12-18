#!/usr/bin/env python3
"""Check the local BSEE cache against the dataset registry without changing it.

Usage:
    uv run python scripts/bsee/audit_registry_cache.py --cache-root data/modules/bsee/bin
    uv run python scripts/bsee/audit_registry_cache.py --cache-root DIR --digests FILE

Writes JSON to stdout. Exit status: 0 when every registered file matches a
supplied digest, 1 when any file does not, 2 when an input cannot be used.
Nothing is downloaded, repaired or unpickled. See docs/data/bsee-registry-cache-audit.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

LFS_SIGNATURE = b"version https://git-lfs"
CHUNK_BYTES = 1024 * 1024
STATES = (
    "MATCH",
    "MISMATCH",
    "UNVERIFIED",
    "MISSING",
    "EMPTY",
    "LFS_POINTER",
    "UNREADABLE",
    "UNSTABLE",
)
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _relative(name: str) -> str:
    """Accept a plain relative path; refuse anything that can leave the root."""
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or path.is_absolute()
        or PureWindowsPath(name).drive
        or ".." in path.parts
        or str(path) != name
    ):
        raise ValueError(f"not a plain relative path: {name!r}")
    return name


def registry_paths(specs: Iterable[Any]) -> list[str]:
    """Return every expected file once, sorted; a repeated path is an error."""
    paths = [
        _relative(f"{spec.bin_dir}/{name}")
        for spec in specs
        for name in spec.expected_bins
    ]
    repeated = sorted(path for path, count in Counter(paths).items() if count > 1)
    if repeated:
        raise ValueError(f"registry lists a file more than once: {repeated}")
    return sorted(paths)


def load_digests(path: Path, expected: Iterable[str]) -> dict[str, str]:
    """Read {"relative/path": "sha256"}; refuse repeated, unknown or bad entries."""

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        repeated = [key for key, n in Counter(k for k, _ in items).items() if n > 1]
        if repeated:
            raise ValueError(f"digest file repeats {sorted(repeated)}")
        return dict(items)

    digests = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)
    if not isinstance(digests, dict) or not digests:
        raise ValueError("digest file must be a nonempty JSON object")
    unknown = sorted(set(digests) - set(expected))
    if unknown:
        raise ValueError(f"digest file names unregistered files: {unknown}")
    for name, digest in digests.items():
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError(f"digest for {name!r} is not a lowercase SHA-256")
    return digests


def inspect_file(root: Path, name: str, trusted: str | None) -> dict[str, Any]:
    """Classify one file from its bytes alone."""
    result: dict[str, Any] = {"path": name, "state": "MISSING"}
    target = root / name
    try:
        if not target.resolve().is_relative_to(root):
            return result | {"state": "UNREADABLE", "reason": "link leaves the root"}
        if not target.exists():
            return result
        before = target.stat()
        sha, head, size = hashlib.sha256(), b"", 0
        with target.open("rb") as stream:
            while chunk := stream.read(CHUNK_BYTES):
                head = head or chunk[: len(LFS_SIGNATURE)]
                size += len(chunk)
                sha.update(chunk)
        after = target.stat()
    except OSError as error:
        return result | {"state": "UNREADABLE", "reason": type(error).__name__}
    result |= {"size_bytes": size, "sha256": sha.hexdigest()}
    changed = (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)
    if changed or size != after.st_size:
        state = "UNSTABLE"
    elif not size:
        state = "EMPTY"
    elif head == LFS_SIGNATURE:
        state = "LFS_POINTER"
    elif trusted is None:
        state = "UNVERIFIED"
    else:
        state = "MATCH" if result["sha256"] == trusted else "MISMATCH"
    return result | {"state": state}


def audit(
    specs: Iterable[Any], cache_root: Path, digests_path: Path | None = None
) -> dict[str, Any]:
    """Inspect every registered file and count the states."""
    specs = list(specs)
    paths = registry_paths(specs)
    if not paths:
        raise ValueError("the selection lists no files")
    root = cache_root.resolve()
    if not root.is_dir():
        raise ValueError("cache root is not a folder")
    digests = load_digests(digests_path, paths) if digests_path else {}
    files = [inspect_file(root, name, digests.get(name)) for name in paths]
    counts = Counter(item["state"] for item in files)
    return {
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "registry_sha256": hashlib.sha256("\n".join(paths).encode()).hexdigest(),
        "dataset_count": len(specs),
        "file_count": len(files),
        "digest_count": len(digests),
        "states": {state: counts[state] for state in STATES},
        "all_files_match": counts["MATCH"] == len(files),
        "meaning": (
            "MATCH means the bytes equal the supplied digest. It does not show that "
            "the data is current, complete or correct."
        ),
        "files": files,
    }


def _registry(directory: str | None) -> list[Any]:
    from worldenergydata.bsee.data.refresh.url_registry import (
        get_all_specs,
        get_specs_for_dir,
    )

    specs = list(get_specs_for_dir(directory) if directory else get_all_specs())
    if not specs:
        raise ValueError(f"no datasets are registered for {directory!r}")
    return specs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the local BSEE cache against the registry; change nothing."
    )
    parser.add_argument("--cache-root", type=Path, required=True)
    parser.add_argument(
        "--digests", type=Path, help="JSON object of relative path to trusted SHA-256"
    )
    parser.add_argument("--dir", help="check only this registry folder, such as war")
    args = parser.parse_args(argv)
    try:
        report = audit(_registry(args.dir), args.cache_root, args.digests)
    except (OSError, ValueError) as error:
        print(f"Cache audit stopped: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["all_files_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
