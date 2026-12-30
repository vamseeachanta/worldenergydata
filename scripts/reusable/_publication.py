"""Publish the validated local files of a batch or CSV refresh under its lock."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4


def require(condition, message):
    if not condition:
        raise ValueError(message)


def publish(
    staged: dict[Path, tuple[Path, bytes | None]],
    *,
    unchanged: Mapping[Path, bytes] = MappingProxyType({}),
) -> None:
    """Accept a dict of destination Paths to (staged Path, prior bytes or None).

    Only an absent target has no prior bytes. The optional unchanged mapping
    gives other required Paths and their exact bytes. Callers validate file
    contents and hold the writer lock. Claim absent targets first.
    """
    require(isinstance(staged, dict), "expected staged files")
    for path, pair in staged.items():
        require(
            isinstance(path, Path)
            and isinstance(pair, tuple)
            and len(pair) == 2
            and isinstance(pair[0], Path)
            and pair[0] != path
            and (pair[1] is None or isinstance(pair[1], bytes)),
            "expected a staged path and original bytes or None",
        )
    require(isinstance(unchanged, Mapping), "expected unchanged files")
    for path, expected in unchanged.items():
        require(
            isinstance(path, Path)
            and path not in staged
            and isinstance(expected, bytes),
            "expected an unchanged path and bytes",
        )
        require(
            not path.is_symlink() and path.read_bytes() == expected,
            f"{path.name} changed during staging; retry",
        )
    displaced = {}
    linked = {}
    try:
        for path, (temp, original) in sorted(
            staged.items(), key=lambda item: item[1][1] is not None
        ):
            expected = temp.read_bytes()
            if original is not None:
                aside = path.with_name(f"{path.name}.displaced-{uuid4().hex}")
                # Reserve a unique name and verify link support before moving
                # the only copy. The placeholder links to our own staged file.
                os.link(temp, aside)
                try:
                    os.replace(path, aside)
                except OSError:
                    if aside.samefile(temp):
                        aside.unlink()
                    raise
                displaced[path] = aside
                if aside.read_bytes() != original:
                    raise ValueError(f"{path.name} changed during publication; retry")
            path.hardlink_to(temp)
            linked[path] = expected
        for path, aside in displaced.items():
            if aside.read_bytes() != staged[path][1]:
                raise ValueError(f"{path.name} changed during publication; retry")
        for path, expected in {**linked, **unchanged}.items():
            # An in-place edit changes the staging link too. Compare with the
            # bytes captured before the destination became visible.
            if path.is_symlink() or path.read_bytes() != expected:
                raise ValueError(f"{path.name} changed during publication; retry")
    except BaseException as error:
        kept = []
        for path, expected in linked.items():
            temp, _ = staged[path]
            try:
                if (
                    path.is_symlink()
                    or not path.samefile(temp)
                    or path.read_bytes() != expected
                ):
                    continue
                # Rename, never unlink. Even a save racing this check survives.
                rollback = path.with_name(f"{path.name}.rollback-{uuid4().hex}")
                path.rename(rollback)
                print(f"Rolled back file kept as {rollback}", file=sys.stderr)
            except FileNotFoundError:
                continue
            except OSError as failure:
                kept.append(f"could not roll back {path} ({failure})")
        for path, aside in displaced.items():
            try:
                os.link(aside, path)
            except OSError as failure:
                kept.append(f"earlier save kept as {aside} ({failure})")
            else:
                # A replacement of the restored path can leave this as the
                # only name for a save through an open handle.
                print(f"Previous file kept as {aside}", file=sys.stderr)
        if kept:
            raise ValueError(f"{error}; {'; '.join(kept)}") from error
        raise
    for aside in displaced.values():
        print(f"Previous file kept as {aside}", file=sys.stderr)
