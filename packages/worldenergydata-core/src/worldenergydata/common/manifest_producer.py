"""Bind a deterministic manifest to the Git blobs of its frozen producer."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from worldenergydata.common.input_snapshot import FrozenInputs


def _git(root: Path, message: str, *args: str) -> bytes:
    # A missing object must fail locally, including in a partial clone.
    try:
        return subprocess.run(
            ["git", "--no-replace-objects", *args],
            cwd=root,
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(message) from error


def verified_producer(
    root: Path,
    commit: str,
    inputs: FrozenInputs,
    executable_paths: Iterable[str],
) -> dict[str, object]:
    """Verify a pinned producer against local HEAD and the pre-render snapshot.

    Call at the start of rendering. Include the builder and all its executable
    helpers as inputs keyed by repository-relative POSIX paths. The caller owns
    that enumeration and must supply a checkout of the trusted artifact head.
    Only the pinned commit and its code hashes enter the returned manifest record.
    """
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("producer commit must be a full 40-hex object ID")
    paths = sorted(set(executable_paths))
    if not paths:
        raise ValueError("producer requires at least one executable")
    kind = _git(root, "producer commit unavailable", "cat-file", "-t", commit)
    if kind.strip() != b"commit":
        raise ValueError("producer commit must name a commit object")
    _git(
        root,
        "producer commit must be an ancestor of HEAD",
        "merge-base",
        "--is-ancestor",
        commit,
        "HEAD",
    )
    hashes = {}
    for name in paths:
        path = PurePosixPath(name)
        if (
            not path.parts
            or path.is_absolute()
            or ".." in path.parts
            or path.as_posix() != name
            or name not in inputs.bytes
        ):
            raise ValueError(
                f"expected a frozen repository-relative executable: {name}"
            )
        blob = _git(
            root,
            f"missing producer blob: {name}",
            "cat-file",
            "blob",
            f"{commit}:{name}",
        )
        if blob != inputs.bytes[name]:
            raise ValueError(f"producer blob differs from frozen input: {name}")
        hashes[name] = inputs.sha256[name]
    return {"commit": commit, "executable_sha256": hashes}
