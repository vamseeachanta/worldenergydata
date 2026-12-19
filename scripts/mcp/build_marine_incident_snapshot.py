#!/usr/bin/env python3
"""Write the live-only snapshot for the ``marine_incident_query`` tool.

Reads source files downloaded by hand (no network here) through
``CrossDatabaseAnalyzer(..., allow_synthetic=False)`` and writes:

* ``marine_incident_snapshot.csv``: one row per dated incident with source,
  incident id, date, year and the normalised incident type, vessel type and
  region;
Give each source's linked vessel file (``--<source>-vessels``): vessel types
come only from it. Without one, every row of that source is ``other`` and the
tool refuses a ``vessel_type`` filter for that source.

* ``marine_incident_snapshot.json``: sidecar with the CSV SHA-256, and per
  source the publisher, address, retrieval date, licence, attribution line,
  SHA-256 of each raw file, rows read, rows not parsed, undated rows and the
  years held.

The build refuses when any row read from a source file is not parsed, unless
``--accept-unparsed`` is given; the count is then recorded in the sidecar and
reported in every tool result. Supported sources: MAIB occurrences CSV and TSB
occurrence CSV, the two importers ``CrossDatabaseAnalyzer`` reads. NTSB and USCG
have no ``CrossDatabaseAnalyzer`` importer yet, so the tool refuses them.

Usage::

    uv run python scripts/mcp/build_marine_incident_snapshot.py \\
        --output-dir data/modules/marine_safety/mcp \\
        --maib-occurrences <file> --maib-address <url> --maib-retrieved YYYY-MM-DD \\
        --tsb-occurrences <file> --tsb-address <url> --tsb-retrieved YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Sequence

from worldenergydata.marine_safety.incident_query_mcp import (
    SNAPSHOT_CSV,
    SOURCE_LICENCES,
    TOOL_NAME,
    TOOL_VERSION,
    mcp_tool,
    rows_csv,
    sha256_text,
    sidecar_path,
    synthetic_ids,
)

FIXTURE_INPUT = {"source": "tsb", "start_year": 2020, "end_year": 2022}
# Importer config key of the occurrence file for each supported source.
_CONFIG_KEY = {"maib": "occurrences_file", "tsb": "occurrence_file"}


def _dump(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _rows_read(source: str, path: Path) -> int:
    """Rows the importer yields from the occurrence file, before parsing."""
    if source == "maib":
        from worldenergydata.marine_safety.importers.maib_importer import (
            MAIBImporter,
        )

        importer = MAIBImporter(occurrences_file=path, session=None)
    else:
        from worldenergydata.marine_safety.importers.tsb_importer import (
            TSBImporter,
        )

        importer = TSBImporter(occurrence_file=path, session=None)
    return sum(1 for _ in importer.read_source())


def build_snapshot(
    inputs: dict[str, dict],
    output_dir: Path,
    *,
    accept_unparsed: bool = False,
    label: str | None = None,
) -> tuple[Path, Path]:
    """Build the snapshot from ``{source: {file, address, retrieved}}``."""
    from worldenergydata.marine_safety.cross_database import (
        CrossDatabaseAnalyzer,
        CrossDatabaseQuery,
    )

    if not inputs:
        raise ValueError("give at least one source file")
    for source, spec in inputs.items():
        if source not in _CONFIG_KEY:
            raise ValueError(f"{source}: no CrossDatabaseAnalyzer importer")
        dt.date.fromisoformat(spec["retrieved"])  # refuses a malformed date
        if not str(spec.get("address", "")).strip():
            raise ValueError(f"{source}: source address is required")
        vessels = spec.get("vessels")
        if vessels is not None and not Path(vessels).is_file():
            # The importers skip a missing vessel file silently; refuse here.
            raise ValueError(f"{source}: vessel file {vessels} not found")
    config = {}
    for source, spec in inputs.items():
        config[source] = {_CONFIG_KEY[source]: Path(spec["file"])}
        if spec.get("vessels") is not None:
            config[source]["vessels_file"] = Path(spec["vessels"])
    analyzer = CrossDatabaseAnalyzer(importer_config=config, allow_synthetic=False)
    result = analyzer.query(CrossDatabaseQuery(sources=sorted(inputs)))
    if result.data_freshness != "live" or result.data.attrs.get("data_kind") != "live":
        raise RuntimeError("analyzer did not return live-only data")
    frame = result.data
    fake = synthetic_ids()
    rows: list[dict] = []
    meta_sources: dict[str, dict] = {}
    for source, spec in sorted(inputs.items()):
        part = frame[frame["source"] == source]
        read = _rows_read(source, Path(spec["file"]))
        not_parsed = read - len(part)
        if not_parsed and not accept_unparsed:
            raise RuntimeError(
                f"{source}: {not_parsed} of {read} rows were not parsed; fix the "
                "importer or pass --accept-unparsed to record the loss"
            )
        dated = []
        for record in part.to_dict("records"):
            if (source, str(record["incident_id"])) in fake:
                raise RuntimeError(f"{source}: synthetic id {record['incident_id']}")
            date = record["date"]
            if not isinstance(date, str) or len(date) < 10:
                continue
            dated.append(
                dict(
                    source=source,
                    incident_id=str(record["incident_id"]),
                    date=date[:10],
                    year=int(date[:4]),
                    incident_type=record["incident_type"],
                    vessel_type=record["vessel_type"],
                    region=record["region"],
                )
            )
        if not dated:
            raise RuntimeError(f"{source}: no dated records")
        years = [row["year"] for row in dated]
        rows.extend(dated)
        meta_sources[source] = dict(
            SOURCE_LICENCES[source],
            address=spec["address"],
            retrieval_date=spec["retrieved"],
            raw_files=[
                dict(name=Path(path).name, role=role, sha256=_file_sha256(path))
                for role, path in (
                    ("occurrences", spec["file"]),
                    ("vessels", spec.get("vessels")),
                )
                if path is not None
            ],
            # Vessel types come only from the linked vessel file; without it
            # every row is "other" and the tool refuses a vessel_type filter.
            vessel_types_classified=spec.get("vessels") is not None,
            records_read=read,
            records_not_parsed=not_parsed,
            records_undated=len(part) - len(dated),
            records_held=len(dated),
            first_year=min(years),
            last_year=max(years),
        )
    text = rows_csv(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / SNAPSHOT_CSV.name
    csv_path.write_bytes(text.encode("utf-8"))
    sidecar = dict(
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        data_kind="live",
        csv_sha256=sha256_text(text),
        builder="scripts/mcp/build_marine_incident_snapshot.py",
        sources=meta_sources,
    )
    if label:
        sidecar["label"] = label
    meta_path = sidecar_path(csv_path)
    meta_path.write_text(_dump(sidecar), encoding="utf-8", newline="\n")
    return csv_path, meta_path


def build_fixture(snapshot: Path, fixture: Path) -> Path:
    """Write ``{"tool","input","expected_output"}`` from the real tool output."""
    fixture.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(
        tool=TOOL_NAME,
        input=FIXTURE_INPUT,
        expected_output=mcp_tool(dict(FIXTURE_INPUT), snapshot_path=snapshot),
    )
    fixture.write_text(_dump(payload), encoding="utf-8", newline="\n")
    return fixture


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", type=Path, required=True)
    for source in sorted(_CONFIG_KEY):
        parser.add_argument(f"--{source}-occurrences", type=Path)
        parser.add_argument(
            f"--{source}-vessels", type=Path, help="linked vessel file (vessel types)"
        )
        parser.add_argument(f"--{source}-address")
        parser.add_argument(f"--{source}-retrieved", help="YYYY-MM-DD")
    parser.add_argument("--accept-unparsed", action="store_true")
    parser.add_argument("--label", help="free-text label stored in the sidecar")
    parser.add_argument("--fixture", type=Path, help="also write the parity fixture")
    args = parser.parse_args(argv)
    inputs = {}
    for source in sorted(_CONFIG_KEY):
        path = getattr(args, f"{source}_occurrences")
        if path is None:
            continue
        address = getattr(args, f"{source}_address")
        retrieved = getattr(args, f"{source}_retrieved")
        if not address or not retrieved:
            parser.error(f"--{source}-address and --{source}-retrieved are required")
        inputs[source] = dict(
            file=path,
            vessels=getattr(args, f"{source}_vessels"),
            address=address,
            retrieved=retrieved,
        )
    csv_path, meta_path = build_snapshot(
        inputs, args.output_dir, accept_unparsed=args.accept_unparsed, label=args.label
    )
    print(csv_path)
    print(meta_path)
    if args.fixture is not None:
        print(build_fixture(csv_path, args.fixture))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
