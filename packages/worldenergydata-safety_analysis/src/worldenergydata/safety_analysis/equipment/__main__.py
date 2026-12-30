# ABOUTME: Command line for the equipment failure table: build, coverage, report section.
# ABOUTME: Inputs are listed in a JSON file so each source keeps its URL and retrieval date.

"""Command line.

::

    python -m worldenergydata.safety_analysis.equipment build \
        --sources sources.json --out-dir out/ [--report-matches report_matches.csv]
    python -m worldenergydata.safety_analysis.equipment section \
        --dataset data/modules/hse/equipment_failures \
        --equipment-class mooring_line --out section.md
    python -m worldenergydata.safety_analysis.equipment phmsa-sources \
        --folder phmsa_pipeline_incidents/manual --out sources.json

``phmsa-sources`` lists the PHMSA files a person downloaded, with their URL,
retrieval time (UTC) and SHA-256.

``sources.json`` is a list of objects with ``source_id``, ``path``, ``url`` and
``retrieved`` (YYYY-MM-DD), and optionally ``title``, ``licence``, ``sha256``,
``retrieved_utc`` and ``retrieved_basis``. A relative ``path`` resolves against
the JSON file's directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from worldenergydata.safety_analysis.equipment.cases import load_cases
from worldenergydata.safety_analysis.equipment.dataset import (
    MANIFEST,
    TABLE,
    read_dataset,
)
from worldenergydata.safety_analysis.equipment.phmsa_files import (
    LANDING_URL,
    find_sources,
)
from worldenergydata.safety_analysis.equipment.report_section import (
    build_section,
    render_markdown,
)
from worldenergydata.safety_analysis.equipment.safety_alerts import read_index
from worldenergydata.safety_analysis.equipment.table import (
    SourceFile,
    build_outputs,
    build_table,
    coverage,
)
from worldenergydata.safety_analysis.equipment.taxonomy import EQUIPMENT_CLASSES


def load_sources(path: Path) -> list[SourceFile]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("sources file must be a non-empty JSON list")
    out = []
    for item in raw:
        file_path = Path(item["path"])
        if not file_path.is_absolute():
            file_path = Path(path).parent / file_path
        out.append(
            SourceFile(
                source_id=item["source_id"],
                path=file_path,
                url=item["url"],
                retrieved=item["retrieved"],
                title=item.get("title", ""),
                licence=item.get("licence", ""),
                sha256=item.get("sha256", ""),
                retrieved_utc=item.get("retrieved_utc", ""),
                retrieved_basis=item.get("retrieved_basis", ""),
            )
        )
    return out


def _phmsa_sources(args: argparse.Namespace) -> int:
    try:
        entries, skipped = find_sources(
            args.folder, url=args.url, retrieved_utc=args.retrieved_utc
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    for entry in entries:
        print(f"{entry['source_id']:34s} {entry['sha256'][:12]} {entry['retrieved']}")
    for name in skipped:
        print(
            f"skipped (earlier form or not an incident file): {name}", file=sys.stderr
        )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m worldenergydata.safety_analysis.equipment",
        description="Equipment failure table and HSE report section",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="write the table CSV and summary JSON")
    build.add_argument("--sources", required=True, type=Path)
    build.add_argument("--out-dir", required=True, type=Path)
    build.add_argument(
        "--report-matches",
        type=Path,
        help="report_matches.csv from worldenergydata.hse.report_index; fills report_url",
    )
    section = sub.add_parser("section", help="write the HSE and safety appendix")
    given = section.add_mutually_exclusive_group(required=True)
    given.add_argument("--sources", type=Path, help="source list; files are read")
    given.add_argument(
        "--dataset",
        type=Path,
        help="stored offshore table, data/modules/hse/equipment_failures",
    )
    section.add_argument(
        "--equipment-class", required=True, choices=sorted(EQUIPMENT_CLASSES)
    )
    section.add_argument("--cases", type=Path, help="case register (YAML)")
    section.add_argument("--case-id", action="append", help="case to show (repeat)")
    section.add_argument(
        "--design-links", type=Path, help='JSON {"<case id>#<n>": "Section ..."}'
    )
    section.add_argument("--letter", default="F", help="appendix letter")
    section.add_argument(
        "--missing-data",
        default="",
        help="names the missing data and the issue raised for it",
    )
    section.add_argument(
        "--alerts",
        type=Path,
        help="safety_alert_index.csv; lists the alerts that name this equipment",
    )
    section.add_argument("--out", required=True, type=Path)
    section.add_argument(
        "--allow-open", action="store_true", help="exit 0 with open items"
    )
    listing = sub.add_parser(
        "phmsa-sources", help="list the manually downloaded PHMSA files"
    )
    listing.add_argument("--folder", required=True, type=Path)
    listing.add_argument("--url", default=LANDING_URL, help="page or file address")
    listing.add_argument(
        "--retrieved-utc",
        help="download time, for example 2026-12-18T14:00:00Z "
        "(default: the file's modification time)",
    )
    listing.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "phmsa-sources":
        return _phmsa_sources(args)

    if args.command == "build":
        try:
            rows, _stats, filled = build_outputs(
                load_sources(args.sources), args.out_dir, args.report_matches
            )
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if filled is not None:
            print(f"report_url filled on {filled} rows")
        for line in coverage(rows):
            print(
                f"{line['equipment_class']:20s} {line['records']:5d} records, "
                f"{line['mechanism_stated']:5d} with a stated cause"
            )
        return 0

    left_out = {}
    try:
        cases_path = args.cases or Path(__file__).parent / "data/public_cases.yml"
        inputs = [cases_path, args.design_links, args.alerts]
        if args.dataset:
            inputs.extend([args.dataset / MANIFEST, args.dataset / TABLE])
            rows, stats, manifest = read_dataset(args.dataset)
            left_out = manifest["onshore_rows_left_out"]
        else:
            sources = load_sources(args.sources)
            inputs.append(args.sources)
            inputs.extend(source.path for source in sources)
            rows, stats = build_table(sources)
        companion = args.out.with_suffix(".json")
        if args.out.resolve() == companion.resolve() or (
            args.out.exists() and companion.exists() and args.out.samefile(companion)
        ):
            raise ValueError("section outputs must be distinct")
        for output in (args.out, companion):
            if output.exists() and any(
                output.samefile(path) for path in inputs if path is not None
            ):
                raise ValueError(f"{output.name} would overwrite an input")
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    links = {}
    if args.design_links:
        links = json.loads(args.design_links.read_text(encoding="utf-8"))
    try:
        built = build_section(
            args.equipment_class,
            rows,
            stats,
            load_cases(args.cases),
            design_links=links,
            case_ids=args.case_id,
            letter=args.letter,
            missing_data=args.missing_data,
            alerts=read_index(args.alerts) if args.alerts else (),
            left_out=left_out.get(args.equipment_class, 0),
        )
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_markdown(built), encoding="utf-8", newline="\n")
    companion.write_text(
        json.dumps(built.to_dict(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    for item in built.open_items:
        print(f"open: {item}", file=sys.stderr)
    return 0 if (not built.open_items or args.allow_open) else 1


if __name__ == "__main__":
    raise SystemExit(main())
