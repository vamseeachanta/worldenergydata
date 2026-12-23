#!/usr/bin/env python3
"""Check scripts/ci/quarantine.txt: every test that is red on main names its fix.

The flow (docs/ci/2026-12-22-null-checks.md, "Quarantine"):

1. A test fails on main. Open an issue for its fix and add the test's node id
   to quarantine.txt with ``# issue #N`` (on the line or as its group heading).
2. Pull requests skip it: the PR gate (domain-matrix.yml) and
   scripts/test_changed.sh pass it to pytest as ``--deselect``.
3. The nightly Main full run still runs it, as xfail(strict=False)
   (tests/conftest.py), so the failure stays visible and a fix shows as XPASS.
4. The fix PR removes the line and closes the issue. If a line outlives its
   closed issue, ``--closed`` (run by the nightly) fails and says which.

Usage:
  python3 scripts/ci/check_quarantine.py              # format: issue and file per entry
  python3 scripts/ci/check_quarantine.py --closed     # also: no entry's issue is closed
Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FILE = ROOT / "scripts" / "ci" / "quarantine.txt"
ISSUE = re.compile(r"\bissue\s+#(\d+)\b", re.I)


@dataclass(frozen=True)
class Entry:
    line: int
    node_id: str
    issue: int | None


def parse(path: Path) -> list[Entry]:
    """Read entries as tests/conftest.py does; the issue may sit in the group heading."""
    entries: list[Entry] = []
    heading = ""
    in_comment_block = False
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            in_comment_block = False
            continue
        if line.startswith("#"):
            if not in_comment_block:
                heading = line
                in_comment_block = True
            continue
        in_comment_block = False
        node_id, _, comment = line.partition("#")
        match = ISSUE.search("#" + comment) or ISSUE.search(heading)
        entries.append(Entry(number, node_id.strip(), int(match[1]) if match else None))
    return entries


def problems(entries: list[Entry], root: Path = ROOT) -> list[str]:
    """Return one message per malformed entry."""
    found = []
    seen: set[str] = set()
    for entry in entries:
        where = f"quarantine.txt:{entry.line}: {entry.node_id}"
        path, sep, _test = entry.node_id.partition("::")
        if not entry.node_id.startswith("tests/") or not sep:
            found.append(f"{where}: use the tests/-prefixed node id (path::test)")
        elif not (root / path).is_file():
            found.append(f"{where}: {path} does not exist")
        if entry.issue is None:
            found.append(f"{where}: add '# issue #N' naming the issue of its fix")
        canonical = entry.node_id.removeprefix("tests/")
        if canonical in seen:
            found.append(f"{where}: listed twice")
        seen.add(canonical)
    return found


def issue_state(repo: str, number: int, token: str | None) -> str:
    request = Request(
        f"https://api.github.com/repos/{repo}/issues/{number}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "ci-quarantine",
        },
    )
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https host
        return json.load(response)["state"]


def closed(entries: list[Entry], repo: str, token: str | None) -> list[str]:
    """Entries whose fix issue is closed: the fix merged, so the line must go."""
    found = []
    for issue in sorted({e.issue for e in entries if e.issue is not None}):
        if issue_state(repo, issue, token) == "closed":
            nodes = ", ".join(e.node_id for e in entries if e.issue == issue)
            found.append(
                f"issue #{issue} is closed but still quarantines {nodes}: "
                "remove the line(s) so pull requests run the test again"
            )
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--closed", action="store_true", help="fail on closed issues")
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", "vamseeachanta/worldenergydata"),
    )
    args = parser.parse_args(argv)
    entries = parse(args.file) if args.file.is_file() else []
    found = problems(entries)
    if args.closed and entries:
        try:
            found += closed(entries, args.repo, os.environ.get("GH_TOKEN"))
        except (URLError, OSError, KeyError, ValueError) as error:
            # A lookup outage must not turn the nightly red; say so instead.
            print(f"::warning::quarantine issue lookup failed: {error}")
    for message in found:
        print(f"::error::{message}")
    print(
        f"quarantine: {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, "
        f"{len(found)} problem(s)"
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
