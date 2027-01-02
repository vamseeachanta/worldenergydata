# ABOUTME: Demand signal for HSE incident grounding — logs requests, ranks coverage gaps.
# ABOUTME: Misses (unknown / thin failure modes) name the next coverage to build (#491).

"""Grounding demand signal.

What turns the grounded-analysis stream (epic #486) from a static library into a
flywheel: log which failure modes get *requested*, then roll the log up into a
ranked list of coverage gaps. A request for a mode we don't have — or one whose
corpus is too thin to fill 2-latest + 2-severe — is the gold: it names the next
``FAILURE_MODES`` entry to add (feeding the coverage child #488).

Demand-signal pattern: read the signal, rank into priority tiers, emit markdown.

Flow::

    from worldenergydata.hse.grounding_demand import ground_and_log, rollup, load_demand

    ground_and_log("subsea_landslide")     # unknown -> logged as a GAP, re-raises
    ground_and_log("mooring_fatigue")        # covered -> logged as a HIT
    print(render_rollup_md(rollup(load_demand())))

CLI::

    python -m worldenergydata.hse.grounding_demand --rollup [--cli-only] [--out FILE]
    python -m worldenergydata.hse.grounding_demand --record <failure_mode>

Use ``--cli-only`` to rank explicit grounding CLI mode keys separately from
card builds, default invocations, manual records and older untagged rows.
Keys start with a lowercase letter and use lowercase letters, digits and
single internal underscores. Skip missing-value and boolean tokens.
This identifies the request path. Automated CLI calls can still be counted.

The log is JSONL (one request per line) so it is append-only and trivially
mergeable. ``MIN_COVERAGE`` is the corpus size needed to fill a card (2+2).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

import numpy as np

from worldenergydata.common.validation import EnumRule, PatternRule, RangeRule
from worldenergydata.hse.grounding import FAILURE_MODES, UNAVAILABLE_COUNT, ground

# Need >= 4 matched incidents to fill 2-latest + 2-highest-severity.
MIN_COVERAGE = 4
_SOURCE = EnumRule("source", {"library", "default", "grounding_cli"})
_MODE = PatternRule(
    "failure_mode", r"(?!(?:nan|none|true|false|null)\Z)[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z"
)
_COUNT = RangeRule("n_incidents", min_value=0)

# Phase 2 batch-3 carve (#529): now 2 levels deeper under
# packages/worldenergydata-bsee/; repo root is parents[5] (was [3]).
DEFAULT_LOG = (
    Path(__file__).resolve().parents[5] / "data/modules/hse/grounding_demand.jsonl"
)


def _today() -> str:
    return dt.date.today().isoformat()


def record_demand(
    failure_mode: str,
    *,
    covered: bool,
    n_incidents: int,
    reason: str = "",
    when: Optional[str] = None,
    log_path: str | Path = DEFAULT_LOG,
    source: str = "library",
) -> dict[str, Any]:
    """Log a text mode, bool outcome, nonnegative integer count and text reason.

    Mode and optional reason are lowercase keys. Unknown-mode errors retain
    the rejected text for the unfiltered log. Source is library, default or
    grounding_cli. Use a YYYY-MM-DD date or omit it for today. Pass a
    file path for the JSONL log.
    """
    if not isinstance(source, str) or not _SOURCE.validate(source).is_valid:
        raise ValueError("invalid demand source")
    if not isinstance(failure_mode, str) or not isinstance(reason, str):
        raise ValueError("failure_mode and reason must be strings")
    if reason != "unknown_mode" and not _MODE.validate(failure_mode).is_valid:
        raise ValueError("invalid failure_mode")
    if reason and not _MODE.validate(reason).is_valid:
        raise ValueError("invalid reason")
    if not isinstance(log_path, (str, Path)) or not str(log_path).strip():
        raise ValueError("log_path must be a nonempty file path")
    if not isinstance(covered, bool):
        raise ValueError("covered must be a boolean")
    if (
        not isinstance(n_incidents, (int, np.integer))
        or isinstance(n_incidents, (bool, np.timedelta64))
        or not _COUNT.validate(n_incidents).is_valid
    ):
        raise ValueError("n_incidents must be a nonnegative integer")
    if when is not None and (
        not isinstance(when, str) or dt.date.fromisoformat(when).isoformat() != when
    ):
        raise ValueError("when must be YYYY-MM-DD")
    rec = {
        "when": when or _today(),
        "source": source,
        "failure_mode": failure_mode,
        "covered": covered,
        "n_incidents": int(n_incidents),
        "reason": reason,
    }
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    return rec


def _matched_count(grounding) -> int:
    return sum(v for v in grounding.source_counts.values() if isinstance(v, int))


def ground_and_log(
    failure_mode: str,
    *,
    when: Optional[str] = None,
    log_path: str | Path = DEFAULT_LOG,
    source: str = "library",
    bsee_path: str | Path | None = None,
    warn_on_log_error: bool = False,
):
    """Run :func:`ground` and record the demand. Returns the Grounding.

    Accepts the same mode, source, date and log path as ``record_demand``,
    an optional BSEE path and a boolean warning flag.
    Records a GAP and re-raises ``KeyError`` for an unknown mode; records a GAP
    (``reason='thin_corpus'``) when a known mode matches < ``MIN_COVERAGE``; else
    records a HIT. Only the grounding CLI opts into warnings for write errors.
    """

    if not isinstance(failure_mode, str) or not isinstance(warn_on_log_error, bool):
        raise ValueError("expected a text mode and boolean warn_on_log_error")
    if bsee_path is not None:
        if not isinstance(bsee_path, (str, Path)) or not str(bsee_path).strip():
            raise ValueError("bsee_path must be a nonempty path")
        bsee_path = Path(bsee_path)

    def record(covered: bool, n_incidents: int, reason: str) -> None:
        try:
            record_demand(
                failure_mode,
                covered=covered,
                source=source,
                n_incidents=n_incidents,
                reason=reason,
                when=when,
                log_path=log_path,
            )
        except OSError as exc:
            if not warn_on_log_error:
                raise
            print(f"Warning: cannot write demand log: {exc}", file=sys.stderr)

    if failure_mode not in FAILURE_MODES:
        record(False, 0, "unknown_mode")
        raise KeyError(
            f"unknown failure_mode {failure_mode!r}; known: {sorted(FAILURE_MODES)}"
        )
    g = ground(failure_mode, bsee_path=bsee_path)
    n = _matched_count(g)
    covered = n >= MIN_COVERAGE
    unavailable = any(v == UNAVAILABLE_COUNT for v in g.source_counts.values())
    if covered:
        reason = ""
    elif unavailable:
        # The corpus was not read; zero matches are not a thin corpus.
        reason = "corpus_unavailable"
    else:
        reason = "thin_corpus"
    record(covered, n, reason)
    return g


def load_demand(log_path: str | Path = DEFAULT_LOG) -> list[dict[str, Any]]:
    p = Path(log_path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def rollup(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate demand per failure mode and rank coverage gaps first.

    A mode is a GAP if it is unknown (not in ``FAILURE_MODES``) or its corpus is
    thin (every request saw < ``MIN_COVERAGE`` incidents). Gaps rank by request
    count (most-requested gap = build next).
    """
    agg: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"requests": 0, "max_incidents": 0, "reasons": set()}
    )
    for r in records:
        a = agg[r["failure_mode"]]
        a["requests"] += 1
        n_incidents = int(r.get("n_incidents", 0))
        if n_incidents < 0:
            # A negative count is not a corpus size; it read as a thin corpus.
            raise ValueError(f"n_incidents must not be negative, got {n_incidents}")
        a["max_incidents"] = max(a["max_incidents"], n_incidents)
        if r.get("reason"):
            a["reasons"].add(r["reason"])

    gaps, covered = [], []
    for mode, a in agg.items():
        known = mode in FAILURE_MODES
        is_gap = (not known) or a["max_incidents"] < MIN_COVERAGE
        # Every request found the corpus missing: the count was never observed.
        unread = known and is_gap and a["reasons"] == {"corpus_unavailable"}
        status = (
            "unknown"
            if not known
            else "corpus unavailable"
            if unread
            else "thin"
            if is_gap
            else "covered"
        )
        entry = {
            "failure_mode": mode,
            "requests": a["requests"],
            "max_incidents": None if unread else a["max_incidents"],
            "status": status,
            "reasons": sorted(a["reasons"]),
        }
        (gaps if is_gap else covered).append(entry)

    gaps.sort(key=lambda e: (e["requests"], -ord(e["status"][0])), reverse=True)
    covered.sort(key=lambda e: e["requests"], reverse=True)
    return {
        "total_requests": sum(a["requests"] for a in agg.values()),
        "gaps": gaps,
        "covered": covered,
    }


def render_rollup_md(roll: dict[str, Any]) -> str:
    L = ["# HSE grounding — demand signal", ""]
    L.append(
        "> Generated by `worldenergydata.hse.grounding_demand` (#491). "
        "Ranks requested failure modes; **gaps are the next coverage to build** (#488)."
    )
    L.append("")
    L.append(
        f"**{roll['total_requests']} requests** · "
        f"{len(roll['gaps'])} coverage gap(s) · {len(roll['covered'])} covered."
    )
    L.append("")
    if roll["gaps"]:
        L.append("## Coverage gaps — build next (most-requested first)")
        L.append("")
        L.append("| Failure mode | Requests | Status | Max incidents |")
        L.append("|---|---:|---|---:|")
        for e in roll["gaps"]:
            L.append(
                f"| `{e['failure_mode']}` | {e['requests']} | {e['status']} "
                f"| {'not available' if e['max_incidents'] is None else e['max_incidents']} |"
            )
        L.append("")
    if roll["covered"]:
        L.append("## Covered (served a full 2+2 card)")
        L.append("")
        for e in roll["covered"]:
            L.append(f"- `{e['failure_mode']}` — {e['requests']} request(s)")
    return "\n".join(L)


def _main(argv: Optional[list[str]] = None) -> int:
    """Read CLI strings from argv or the process command line."""
    ap = argparse.ArgumentParser(description="HSE grounding demand signal")
    ap.add_argument(
        "--cli-only",
        action="store_true",
        help="rank explicit grounding CLI mode keys only",
    )
    ap.add_argument("--log", default=str(DEFAULT_LOG))
    ap.add_argument(
        "--rollup", action="store_true", help="emit the ranked rollup (markdown)"
    )
    ap.add_argument(
        "--record", metavar="MODE", help="run + log a grounding request for MODE"
    )
    ap.add_argument("--out", help="write rollup markdown to FILE instead of stdout")
    if argv is not None and (
        not isinstance(argv, list) or not all(isinstance(arg, str) for arg in argv)
    ):
        ap.error("expected a list of command-line strings")
    a = ap.parse_args(argv)

    if a.cli_only and a.record is not None:
        ap.error("--cli-only cannot be combined with --record")
    if a.record is not None:
        if not _MODE.validate(a.record).is_valid:
            ap.error("--record requires a lowercase failure mode key")
        try:
            g = ground_and_log(a.record, log_path=a.log)
            print(f"logged HIT: {a.record} ({_matched_count(g)} incidents)")
        except KeyError:
            print(f"logged GAP: {a.record} (unknown mode)")
        return 0

    records = load_demand(a.log)
    if a.cli_only:
        selected = []
        for row in records:
            if not isinstance(row, dict) or row.get("source") != "grounding_cli":
                continue
            mode = row.get("failure_mode")
            if not isinstance(mode, str) or not _MODE.validate(mode).is_valid:
                continue
            count = row.get("n_incidents")
            if type(count) is not int or not _COUNT.validate(count).is_valid:
                ap.error("expected a nonnegative integer n_incidents for CLI demand")
            reason = row.get("reason", "")
            if not isinstance(reason, str) or (
                reason and not _MODE.validate(reason).is_valid
            ):
                ap.error("invalid CLI demand reason")
            selected.append(row)
        records = selected
    md = render_rollup_md(rollup(records))
    if a.cli_only:
        md += "\n\nScope: explicit grounding CLI mode keys only.\n"
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(md, encoding="utf-8")
        print(f"wrote {a.out}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
