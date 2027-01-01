#!/usr/bin/env python3
"""Render config/source_freshness_register.yml as docs/data-freshness-register.md.

Usage:
    python scripts/audit/render_freshness_register.py          # write the doc
    python scripts/audit/render_freshness_register.py --check  # exit 1 if stale

No network access: the register is compiled by hand from repo files.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTER_PATH = REPO_ROOT / "config" / "source_freshness_register.yml"
DOC_PATH = REPO_ROOT / "docs" / "data-freshness-register.md"
# Written by scripts/audit/source_state.py, which measures the data folder.
STATE_PATH = REPO_ROOT / "docs" / "data-sources" / "source-state.json"

# Length of one publishing cycle, in days, for each repo_cadence keyword.
CADENCE_DAYS = {
    "daily": 1,
    "weekly": 7,
    "monthly": 31,
    "quarterly": 92,
    "annual": 366,
}


def load_register(path: Path = REGISTER_PATH) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def cadence_days(repo_cadence: str) -> int | None:
    """Return the cycle length for a cadence string, using its first word."""
    first = str(repo_cadence).split()[0].lower() if repo_cadence else ""
    return CADENCE_DAYS.get(first)


def staleness(source: dict, as_of: date) -> tuple[str, int | None]:
    """Classify one source as stale, current, no-data or no-cadence.

    Stale means the newest data is older than two cycles: one whole cycle
    has been missed beyond the one normally in flight.
    """
    newest = source.get("newest_data")
    if not newest:
        return "no data in repo", None
    age = (as_of - date.fromisoformat(str(newest))).days
    cycle = cadence_days(source.get("repo_cadence", ""))
    if cycle is None:
        return "cadence unknown", age
    return ("stale" if age > 2 * cycle else "current"), age


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def load_state(path: Path = STATE_PATH) -> dict | None:
    if not path.exists():
        return None
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def render_state(state: dict) -> list[str]:
    """Render a source_state inventory with an optional text measurement note."""
    counts = state.get("counts", {})
    lines = [
        "",
        f"## State on disk ({state['measured_on']})",
        "",
        "The inventory in `docs/data-sources/source-state.json` reports "
        + ", ".join(f"{counts.get(s, 0)} {s}" for s in state["states"])
        + ".",
        "",
        *([state["measurement_note"], ""] if state.get("measurement_note") else []),
        "| Source | State | Records | Date | Folder |",
        "|---|---|---:|---|---|",
    ]
    for row in state["sources"]:
        records = row.get("records")
        lines.append(
            "| "
            + " | ".join(
                [
                    _cell(row["name"]),
                    row["state"],
                    "" if records is None else f"{records:,}",
                    row.get("date") or "",
                    _cell(row.get("folder") or ""),
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## Continual improvement",
        "",
        "Track the verification date of each external inventory alongside its source.",
    ]
    return lines


def render(register: dict, state: dict | None = None) -> str:
    state = load_state() if state is None else state
    as_of = date.fromisoformat(str(register["as_of"]))
    sources = register["sources"]
    lines = [
        "# Data source freshness register",
        "",
        f"As of {as_of.isoformat()}. Generated from "
        "`config/source_freshness_register.yml` by "
        "`scripts/audit/render_freshness_register.py`; edit the YAML, then "
        "re-run the script. `tests/unit/audit/test_source_url_format.py` "
        "fails if this page and the YAML disagree.",
        "",
        "**Columns.** *Newest data in repo* is the newest business date of "
        "data committed to this repository (or recorded in "
        "`data/source-refresh-acceptance-contract.json`), not a download or "
        "scheduler timestamp. *Publisher cadence* comes from the publisher's "
        "page; *repo cadence* is what the repository's scheduler, contract or "
        "source catalog already records, and is not verified against the "
        "publisher.",
        "",
        f"> {_cell(register.get('publisher_pages_note', ''))}",
        "",
        "| Source | URL | What is fetched | Newest data in repo | Basis | "
        "Publisher cadence | Repo cadence | Loading module |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for src in sources:
        urls = "<br>".join(f"<{u}>" for u in src["urls"])
        lines.append(
            "| "
            + " | ".join(
                [
                    _cell(src["name"]),
                    urls,
                    _cell(src["fetched"]),
                    _cell(src.get("newest_data") or "none"),
                    _cell(src["newest_data_basis"]),
                    _cell(src["publisher_cadence"]),
                    _cell(src["repo_cadence"]),
                    "`" + _cell(src["module"]).replace("; ", "`<br>`") + "`",
                ]
            )
            + " |"
        )

    stale, empty, unknown = [], [], []
    for src in sources:
        status, age = staleness(src, as_of)
        if status == "stale":
            stale.append(
                f"- **{src['name']}**: newest {src['newest_data']} is {age} days "
                f"old against a {src['repo_cadence']} cadence."
            )
        elif status == "no data in repo":
            empty.append(src["name"])
        elif status == "cadence unknown":
            unknown.append(f"{src['name']} ({src['newest_data']})")

    lines += [
        "",
        "## More than one cycle stale",
        "",
        "Rule: newest data older than two repo-cadence cycles on the as-of "
        "date (one whole cycle missed beyond the one normally in flight). "
        "Monthly series with a built-in publication lag, such as the EIA "
        "first purchase price, can trip this rule while still matching the "
        "publisher's latest release; check the publisher before acting.",
        "",
    ]
    lines += stale or ["- None."]
    lines += [
        "",
        "## No dated data in the repo",
        "",
        "These sources are fetched at run time or kept on external storage, "
        "so the repository holds no business date to judge: " + "; ".join(empty) + ".",
    ]
    if unknown:
        lines += [
            "",
            "Dated, but with no recorded cadence to judge against: "
            + "; ".join(unknown)
            + ".",
        ]
    if state:
        lines += render_state(state)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail if the doc is out of date"
    )
    args = parser.parse_args(argv)
    text = render(load_register())
    if args.check:
        current = DOC_PATH.read_text(encoding="utf-8") if DOC_PATH.exists() else ""
        if current != text:
            print(
                f"{DOC_PATH.relative_to(REPO_ROOT)} is out of date; re-run without --check"
            )
            return 1
        return 0
    DOC_PATH.write_text(text, encoding="utf-8")
    print(f"wrote {DOC_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
