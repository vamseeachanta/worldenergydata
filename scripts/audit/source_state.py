#!/usr/bin/env python3
"""Measure the 14 public sources on disk and write the state page and its JSON.

Each source is classed by what is on disk now, never by what a run reported:

- loaded: the full table is on disk (a successful refresh in the data folder
  whose retained snapshot matches the manifest, or a full repository table
  with at least one row);
- raw only: the publisher's files are in the data folder, but no loaded table;
- sample: only a small table or an example is kept;
- planned: nothing usable is kept.

Counts use Parquet metadata, nonblank CSV records (including ZIP members)
and nonblank tab-delimited TXT records, excluding headers. Data paths use
``$WORLDENERGYDATA_DATA_DIR/...`` so no local path reaches public text.

Usage:
    python scripts/audit/source_state.py --data-dir "$WORLDENERGYDATA_DATA_DIR"
writes docs/data-sources/source-state.json and docs/data-sources/source-state.md.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import subprocess
import sys
import zipfile
import zlib
from contextlib import nullcontext
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from worldenergydata.common.paths import is_link
from worldenergydata.scheduler.output import (
    DATA_DIR_VARIABLE,
    completed_snapshot,
    current_output_files,
    validate_output_dir,
)

if __name__ == "__main__":
    from data_freshness_scorecard import _parse_datetime
else:
    from scripts.audit.data_freshness_scorecard import _parse_datetime

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_VAR = "$" + DATA_DIR_VARIABLE
TABLE_SUFFIXES = {".parquet", ".csv", ".txt"}

# loaded: folder below the data folder written by config/scheduler/reload_data_disk.yml
# raw: folders below the data folder with the publisher's files
# repo: tables kept in this repository; repo_full marks them as the full table
# run_18dec: record count reported by the 18 Dec 2026 refresh (its tables were lost)
SOURCES: list[dict[str, Any]] = [
    {"id": "bsee", "name": "BSEE platform and deepwater structures, pipeline permits and locations, qualified fields",
     "loaded": "modules/bsee/loaded",
     "raw": ["modules/bsee/zip", "modules/bsee/bin", "modules/bsee/PUB61121024711"],
     "run_18dec": 2043054},
    {"id": "eia", "name": "EIA energy statistics", "loaded": "modules/eia/loaded",
     "repo": ["data/modules/eia/weekly/petroleum_weekly.csv",
              "data/modules/eia/weekly/gas_storage_weekly.csv"],
     "run_18dec": 789493},
    {"id": "hse", "name": "Offshore safety (BSEE incidents)",
     "loaded": "modules/hse/loaded", "raw": ["modules/hse/raw"],
     "repo": ["data/modules/hse/incident_statistics/annual_counts.csv",
              "data/modules/hse/equipment_failures/offshore_equipment_failures.csv"],
     "run_18dec": 482663},
    {"id": "sodir", "name": "Norway (Sodir)", "loaded": "modules/sodir/loaded",
     "repo": ["examples/workflows/sodir-field-summary/data/sodir_fields.csv"],
     "run_18dec": 11864},
    {"id": "ukcs", "name": "United Kingdom (NSTA)", "loaded": "modules/ukcs/loaded",
     "repo": ["examples/workflows/ukcs-reference-report/sample_nsta_production.csv"],
     "run_18dec": 2782},
    {"id": "metocean", "name": "Open-Meteo forecasts (NDBC percentile sample)",
     "loaded": "modules/metocean/loaded",
     "repo": ["data/modules/metocean/first_set_percentiles.csv"], "run_18dec": 48},
    {"id": "uswtdb", "name": "Wind farms and turbines (USWTDB)",
     "repo": ["data/modules/wind/uswtdbCSV.zip"], "repo_full": True,
     "run_18dec": 77839},
    {"id": "oil_price", "name": "Oil prices (monthly and annual)",
     "repo": ["data/modules/oil_price/us_crude_oil_first_purchase_price.csv"],
     "repo_full": True, "run_18dec": 800},
    {"id": "marine_safety", "name": "Ship accidents (marine incident snapshot)",
     "raw": ["modules/marine_safety/raw"],
     "repo": ["data/modules/marine_safety/mcp/marine_incident_snapshot.csv"],
     "repo_full": True},
    {"id": "cost", "name": "Cost component series",
     "repo": ["data/modules/cost/curated/cost_component_timeseries.csv"]},
    {"id": "vessel_fleet", "name": "Installation vessels and rigs",
     "repo": ["packages/worldenergydata-vessel_fleet/src/worldenergydata/"
              "vessel_fleet/_data/curated/construction_vessels.csv"]},
    {"id": "lng_terminals", "name": "LNG terminals",
     "repo": ["packages/worldenergydata-lng_terminals/src/worldenergydata/"
              "lng_terminals/_data/curated/terminals_seed.csv"]},
    {"id": "us_states", "name": "Texas RRC (with Oklahoma, Kansas, Colorado)",
     "raw": ["modules/texas_rrc", "modules/oklahoma_occ", "modules/kansas_kgs",
             "modules/colorado_ecmc"]},
    {"id": "mexico_brazil_canada", "name": "Mexico, Brazil, Canada",
     "planned": True,
     "repo": ["packages/worldenergydata-canada/src/worldenergydata/canada/data/"
              "cnlopb/cnlopb_offshore_sample.csv"]},
]


def table_rows(path: Path) -> int:
    """Count records in a local Path, ignoring links and unsupported formats."""
    if is_link(path):
        return 0
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        import pyarrow.parquet as pq

        return pq.ParquetFile(path).metadata.num_rows
    if suffix not in {".csv", ".txt", ".zip"}:
        return 0

    encoding, delimiter = ("latin-1", "\t") if suffix == ".txt" else ("utf-8-sig", ",")
    total = 0
    with zipfile.ZipFile(path) if suffix == ".zip" else nullcontext() as archive:
        streams = (
            (archive.open(m) for m in archive.infolist() if m.filename.lower().endswith(".csv"))
            if archive else [path.open("rb")]
        )
        for stream in streams:
            with io.TextIOWrapper(stream, encoding=encoding, newline="") as text:
                rows = csv.reader(text, delimiter=delimiter, strict=True)
                populated = (row for row in rows if any(cell.strip() for cell in row))
                next(populated, None)  # header of this table
                total += sum(1 for _ in populated)
    return total


def walk_files(folder: Path):
    """Yield files from a raw download directory (local Path)."""
    if is_link(folder):
        return
    for root, _, files in os.walk(folder):
        for name in files:
            path = Path(root, name)
            if not path.is_symlink():
                yield path


def measure_loaded(folder: Path) -> dict[str, Any] | None:
    """Measure a local modules/<source>/loaded Path using its completed snapshot.

    The folder identifies the expected job independently of the manifest.
    A failed retry may have overwritten any subset of the live tables.
    """
    if is_link(folder) or folder.name != "loaded":
        return None
    source = folder.parent.name
    expected = "eia_us_refresh" if source == "eia" else f"{source}_refresh"
    try:
        snapshot = completed_snapshot(folder)
        if snapshot is None:
            return None
        manifest = json.loads((snapshot / "manifest.json").read_bytes())
    except (OSError, ValueError):
        return None
    if (
        not isinstance(manifest, dict)
        or manifest.get("status") != "success"
        or manifest.get("job_name") != expected
        or (source in {"sodir", "ukcs"} and manifest.get("row_limit_applied") is not False)
    ):
        return None
    # BSEE and metocean can report success with an error for a partial run.
    updated = manifest.get("records_updated")
    stamp = manifest.get("last_success_ts")
    if (
        manifest.get("error_msg") is not None
        or type(updated) is not int
        or updated < 0
        or (updated == 0 and source != "eia")
        or not isinstance(stamp, str)
    ):
        return None
    success = _parse_datetime(stamp)
    if success is None:
        return None

    files = set(current_output_files(snapshot))
    completed = manifest.get("table_rows")
    if source in {"bsee", "eia", "ukcs", "metocean"} and (
        not isinstance(completed, dict) or not completed
        or any(type(n) is not int or n <= 0 for n in completed.values())
    ):
        return None

    if source == "hse":
        from worldenergydata.hse.acquirers.bsee_acquirer import BSEE_EXTRACT_DIRS

        start = manifest.get("start_time")
        started = _parse_datetime(start) if isinstance(start, str) else None
        if started is None:
            return None
        first, last = started.timestamp(), success.timestamp()
        tables = []
        for name in BSEE_EXTRACT_DIRS.values():
            group = snapshot / "raw/bsee" / name
            archive = group.with_suffix(".zip")
            if archive not in files or not first <= archive.stat().st_mtime <= last:
                return None
            # The acquirer flattens member names. Read each member to EOF
            # (including its CRC check) and compare the extracted bytes.
            members = set()
            try:
                with zipfile.ZipFile(archive) as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        path = group / Path(info.filename).name
                        if path not in files or path in members:
                            return None
                        if not first <= path.stat().st_mtime <= last:
                            return None
                        if zf.read(info) != path.read_bytes():
                            return None
                        members.add(path)
            except (OSError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error):
                return None
            txt = {p for p in files if p.parent == group and p.suffix == ".txt"}
            if not txt or not txt <= members:
                return None
            tables.extend(txt)
    elif source == "ukcs":
        import pandas as pd

        # A UKCS refresh writes one monthly table. Retain other years only
        # when their own Parquet metadata identifies an unrestricted run.
        if len(completed) != 1 or sum(completed.values()) != updated:
            return None
        tables = []
        for path in files:
            match = re.fullmatch(r"ukcs_production_([1-9][0-9]*)_monthly[.]parquet", path.name)
            if path.parent != snapshot or not match:
                continue
            try:
                frame = pd.read_parquet(path, columns=["year"])
            except (OSError, ValueError, KeyError):
                return None
            evidence = frame.attrs.get("unrestricted_table")
            if evidence is None:
                continue
            if not isinstance(evidence, dict) or type(evidence.get(path.name)) is not int:
                return None
            years = frame["year"]
            if (
                evidence[path.name] != len(years)
                or not pd.api.types.is_integer_dtype(years)
                or years.isna().any()
                or not years.eq(int(match[1])).all()
            ):
                return None
            tables.append(path)
        if not set(completed) <= {p.name for p in tables}:
            return None
    else:
        tables = [
            p for p in files
            if "raw" not in p.relative_to(snapshot).parts[:-1] and p.suffix.lower() in TABLE_SUFFIXES
        ]
        if source == "bsee":
            from worldenergydata.scheduler.jobs.bsee_refresh import BSEE_DATASETS

            names = {entry["output_file"] for entry in BSEE_DATASETS.values()}
        elif source == "eia":
            from worldenergydata.eia.ingestion import _FEED_FILENAMES

            names = {Path(f).with_suffix(".parquet").name for f in _FEED_FILENAMES.values()}
        elif source == "sodir":
            from worldenergydata.scheduler.jobs.sodir_refresh import SODIR_DATASETS

            names = set(SODIR_DATASETS.values())
        elif source == "metocean":
            names = {"open_meteo_gom.parquet", "open_meteo_ncs.parquet"}
        else:
            names = None
        if names is not None and set(tables) != {snapshot / name for name in names}:
            return None
    try:
        counts = {p: table_rows(p) for p in tables}
    except (OSError, ValueError, EOFError, csv.Error):
        return None
    records = sum(counts.values())
    if not counts or not all(counts.values()) or updated > records:
        return None
    if source not in {"ukcs", "eia"} and records != updated:
        return None
    if source in {"bsee", "eia", "metocean"} and completed != {p.name: n for p, n in counts.items()}:
        return None
    if source == "ukcs" and any(counts[snapshot / name] != n for name, n in completed.items()):
        return None
    if source == "eia":
        for path, count in counts.items():
            raw = path.with_suffix(".jsonl")
            if raw not in files:
                return None
            with raw.open("rb") as lines:
                if sum(1 for line in lines if line.strip()) != count:
                    return None
    return {
        "records": records,
        "tables": len(tables),
        "snapshot": snapshot.name,
        "bytes": sum(p.stat().st_size for p in tables),
        "date": success.astimezone(timezone.utc).date().isoformat(),
    }


def measure_raw(folders: list[Path]) -> dict[str, Any] | None:
    count, size, newest = 0, 0, 0.0
    for folder in folders:
        if not folder.is_dir():
            continue
        for path in walk_files(folder):
            stat = path.stat()
            count += 1
            size += stat.st_size
            newest = max(newest, stat.st_mtime)
    if not count:
        return None
    date = datetime.fromtimestamp(newest, timezone.utc).strftime("%Y-%m-%d")
    return {"files": count, "bytes": size, "newest_file": date}


def git_date(repo_root: Path, paths: list[str]) -> str | None:
    """UTC date of the last commit that changed any of ``paths``, or None.

    ``%cs`` would give the committer's local date; the pages give UTC dates.
    """
    out = subprocess.run(
        ["git", "-C", str(repo_root), "log", "-1", "--format=%ct", "--", *paths],
        capture_output=True, text=True, check=False,
    )
    stamp = out.stdout.strip()
    if not stamp.isdigit():
        return None
    return datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%d")


def measure_repo(repo_root: Path, paths: list[str]) -> dict[str, Any] | None:
    """Count readable tables given a local root Path and repository-relative names."""
    validate_output_dir(repo_root)
    if not isinstance(repo_root, Path) or not isinstance(paths, list):
        raise ValueError("expected a repository Path and a list of filenames")
    for name in paths:
        validate_output_dir(name)
        if not isinstance(name, str) or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("expected a repository-relative filename")
    present = [p for p in paths if (repo_root / p).is_file()]
    try:
        records = sum(table_rows(repo_root / p) for p in present)
    except (OSError, ValueError, EOFError, RuntimeError, csv.Error, zipfile.BadZipFile, zlib.error):
        return None
    if not present or records <= 0:
        # A header-only table is not a loaded (or sample) table.
        return None
    return {
        "records": records,
        "files": present,
        "date": git_date(repo_root, present),
    }


def classify(spec: dict[str, Any], data_dir: Path, repo_root: Path) -> dict[str, Any]:
    """Classify a source definition from SOURCES and two local directory Paths."""
    if not isinstance(spec, dict) or not isinstance(spec.get("id"), str) or not spec["id"].strip():
        raise ValueError("expected a source definition")
    for root in (data_dir, repo_root):
        validate_output_dir(root)
        if not isinstance(root, Path):
            raise ValueError("expected a directory Path")
    loaded = None
    if spec.get("loaded"):
        if spec["loaded"] != f"modules/{spec['id']}/loaded":
            raise ValueError("loaded directory must belong to this source")
        loaded = measure_loaded(data_dir / spec["loaded"])
    raw = measure_raw([data_dir / r for r in spec.get("raw", [])])
    repo = measure_repo(repo_root, spec.get("repo", []))
    row: dict[str, Any] = {"id": spec["id"], "name": spec["name"]}
    if loaded:
        row.update(state="loaded", records=loaded["records"], date=loaded["date"],
                   folder=f"{DATA_VAR}/{spec['loaded']}/runs/{loaded['snapshot']}", tables=loaded["tables"],
                   bytes=loaded["bytes"])
    elif repo and spec.get("repo_full"):
        row.update(state="loaded", records=repo["records"], date=repo["date"],
                   folder="repo:" + ", ".join(repo["files"]))
    elif spec.get("planned"):
        row.update(state="planned", records=0, date=None, folder=None)
    elif raw:
        row.update(state="raw only", records=None, date=raw["newest_file"],
                   folder=", ".join(f"{DATA_VAR}/{r}" for r in spec["raw"]))
    elif repo:
        row.update(state="sample", records=repo["records"], date=repo["date"],
                   folder="repo:" + ", ".join(repo["files"]))
    else:
        row.update(state="planned", records=0, date=None, folder=None)
    row["raw"] = raw
    row["repo_sample"] = repo if row["state"] != "loaded" or loaded else None
    row["run_18dec_records"] = spec.get("run_18dec")
    reference = spec.get("run_18dec")
    if row["state"] == "loaded" and loaded and reference:
        row["change_vs_18dec_pct"] = round(
            100.0 * (loaded["records"] - reference) / reference, 2
        )
    return row


def build(data_dir: Path, repo_root: Path, measured_on: str) -> dict[str, Any]:
    rows = [classify(spec, data_dir, repo_root) for spec in SOURCES]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return {
        "measured_on": measured_on,
        "generated_by": "scripts/audit/source_state.py",
        "data_folder": DATA_VAR,
        "states": ["loaded", "raw only", "sample", "planned"],
        "counts": counts,
        "sources": rows,
    }


def _num(value: Any) -> str:
    return "" if value is None else f"{value:,}" if isinstance(value, int) else str(value)


def render(state: dict[str, Any]) -> str:
    """Render a build() inventory with an optional text measurement note."""
    counts = state["counts"]
    summary = ", ".join(
        f"{counts.get(s, 0)} {s}" for s in state["states"]
    )
    lines = [
        f"# The 14 public sources: state on disk, {state['measured_on']}",
        "",
        f"**Answer.** The {state['measured_on']} inventory reports {summary}.",
        "",
        *([state["measurement_note"], ""] if state.get("measurement_note") else []),
        "The freshness register reads `source-state.json` from this directory. "
        "Folders "
        f"marked `{DATA_VAR}` are in the data directory. "
        "`repo:` marks files in this repository.",
        "",
        "| Source | State | Records | Date | Folder | 18 Dec run (records) | Change |",
        "|---|---|---:|---|---|---:|---:|",
    ]
    for row in state["sources"]:
        change = row.get("change_vs_18dec_pct")
        lines.append(
            "| {name} | {state} | {records} | {date} | {folder} | {ref} | {chg} |".format(
                name=row["name"], state=row["state"], records=_num(row["records"]),
                date=row["date"] or "", folder=(row["folder"] or "").replace("|", "\\|"),
                ref=_num(row["run_18dec_records"]),
                chg="" if change is None else f"{change:+.2f} %",
            )
        )
    lines += [
        "",
        "Dates are UTC. Refresh dates come from the success manifest, raw dates "
        "from the newest file and repository dates from the last commit.",
        "",
        "## Continual improvement",
        "",
        "Retain the manifest and per-table row counts with each inventory so "
        "that later reviews can check refresh completeness.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Take CLI text, an existing data directory and an ISO date."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", default=os.environ.get(DATA_DIR_VARIABLE))
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--md-output", type=Path)
    argv = sys.argv[1:] if argv is None else argv
    if any(
        not isinstance(arg, str) or not arg.strip() or "\0" in arg for arg in argv
    ):
        parser.error("arguments must be nonblank text without NUL characters")
    args = parser.parse_args(argv)
    try:
        validate_output_dir(args.data_dir)
    except ValueError:
        parser.error("--data-dir (or WORLDENERGYDATA_DATA_DIR) must not be blank")
    data_dir = Path(args.data_dir)
    if not data_dir.is_dir():
        parser.error("--data-dir (or WORLDENERGYDATA_DATA_DIR) must name a folder")
    state = build(data_dir, args.repo_root, args.date.isoformat())
    out_dir = args.repo_root / "docs" / "data-sources"
    json_out = args.json_output or out_dir / "source-state.json"
    md_out = args.md_output or out_dir / "source-state.md"
    json_out.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    md_out.write_text(render(state), encoding="utf-8")
    print(f"{json_out}: " + ", ".join(f"{v} {k}" for k, v in state["counts"].items()))
    if args.json_output is None and args.repo_root == REPO_ROOT:
        # The freshness register page shows this state; keep the two in step.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import render_freshness_register as register

        register.main([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
