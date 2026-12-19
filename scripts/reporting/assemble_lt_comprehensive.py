#!/usr/bin/env python
# ABOUTME: Driver script that assembles the LT comprehensive report (#377)
# ABOUTME: Calls comprehensive_report.render_all() and writes MD + HTML + PDF
"""Assemble the Lower Tertiary comprehensive report (#377).

Usage:
    uv run python scripts/reporting/assemble_lt_comprehensive.py
    uv run python scripts/reporting/assemble_lt_comprehensive.py --output-dir reports/lower_tertiary

Defaults to writing under `reports/lower_tertiary/`. PDF rendering is optional
unless --require-pdf is selected. Available outputs:
- comprehensive_2026.md (canonical for-humans Markdown)
- comprehensive_2026.html (buyer-presentable)
- comprehensive_2026.pdf (Chrome-headless rendering)
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from worldenergydata.lower_tertiary.comprehensive_report import (
    assemble_comprehensive_report,
    render_all,
    write_manifest,
)


# Linux stamps files from a clock that ticks every 1 to 10 ms, so a file written
# just after the start can carry a slightly earlier time than time.time_ns().
FILE_CLOCK_LAG_NS = 100_000_000


def _pdf_delivery_error(paths: dict[str, Path], started_ns: int) -> str | None:
    """Check this invocation's PDF presence, freshness and file signature."""
    pdf = paths.get("pdf")
    if pdf is None:
        return "renderer did not report a PDF"
    try:
        if not pdf.is_file():
            return "reported PDF is not a file"
        if pdf.stat().st_mtime_ns < started_ns - FILE_CLOCK_LAG_NS:
            return "reported PDF predates this invocation"
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                return "reported output lacks a PDF signature"
    except OSError:
        return "reported PDF cannot be inspected"
    return None


def main() -> int:
    started_ns = time.time_ns()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/lower_tertiary"),
        help="Directory to write the report outputs (default: reports/lower_tertiary)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Enable info-level logging"
    )
    parser.add_argument(
        "--require-pdf",
        action="store_true",
        help="Fail unless this invocation delivers a fresh PDF with a PDF signature",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    result = assemble_comprehensive_report()
    paths = render_all(result, args.output_dir)
    pdf_error = _pdf_delivery_error(paths, started_ns) if args.require_pdf else None
    if pdf_error:
        paths = {name: path for name, path in paths.items() if name != "pdf"}
    manifest = write_manifest(result, paths, args.output_dir)
    print(f"Wrote manifest: {manifest}")
    for name, path in paths.items():
        print(f"Wrote {name}: {path}")
    print(f"Fields covered: {len(result.economics_run.results)}")
    print(f"Executive findings: {len(result.executive_summary)}")
    if pdf_error:
        print(f"Required PDF delivery failed: {pdf_error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
