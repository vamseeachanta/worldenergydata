"""Offline evidence check for #1341. No worktree policy exemptions are granted."""

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .verify_repo_structure import (
    RepoStructureContract,
    _relative_path_valid,
    _substantive_string,
    validate_paths,
)


@dataclass(frozen=True)
class Approval:
    """One path pair from a trusted review of the specified revisions."""

    base: str
    head: str
    source: str
    destination: str
    sha256: str
    review: str
    reviewer: str


def _git(root: Path, *args: str) -> bytes:
    try:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "--literal-pathspecs", *args],
            cwd=root,
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError("Cannot read pinned Git evidence") from exc


def _file(root: Path, revision: str, expected: str, absent: str) -> bytes:
    listing = _git(
        root, "ls-tree", "-z", "--full-tree", revision, "--", expected, absent
    )
    records = listing.rstrip(b"\0").split(b"\0")
    if len(records) != 1 or not records[0]:
        raise ValueError("Expected exactly one side of the rename")
    info, path = records[0].split(b"\t", 1)
    mode, kind, oid = info.split()
    if path != expected.encode() or mode != b"100644" or kind != b"blob":
        raise ValueError("Expected a regular report at the reviewed path")
    return _git(root, "cat-file", "blob", oid.decode("ascii"))


def verify_rename(
    root: Path,
    base: str,
    head: str,
    approval: Approval,
    contract: RepoStructureContract,
) -> None:
    """Check one reviewed move. The caller must authenticate the review separately."""
    if (base, head) != (approval.base, approval.head) or not all(
        isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{40}", pin)
        for pin in (base, head)
    ):
        raise ValueError("Expected exact base and head commit IDs")
    if not (
        _substantive_string(approval.reviewer)
        and isinstance(approval.review, str)
        and re.fullmatch(
            r"https://github\.com/vamseeachanta/worldenergydata/pull/"
            r"[1-9][0-9]*#pullrequestreview-[1-9][0-9]*",
            approval.review,
        )
    ):
        raise ValueError("Missing review provenance")
    old, new = approval.source, approval.destination
    if not all(
        _relative_path_valid(p) and p.startswith("reports/") for p in (old, new)
    ):
        raise ValueError("Expected relative report paths")
    if old == new or validate_paths([new], contract):
        raise ValueError("Expected a distinct classified destination")
    for pin in (base, head):
        if _git(root, "cat-file", "-t", pin) != b"commit\n":
            raise ValueError("Expected a commit")
    original = _file(root, base, old, new)
    moved = _file(root, head, new, old)
    if original != moved or hashlib.sha256(original).hexdigest() != approval.sha256:
        raise ValueError("Report contents or approved digest differ")
