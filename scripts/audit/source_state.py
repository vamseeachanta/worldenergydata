#!/usr/bin/env python3
"""Measure the 14 public sources on disk and write the state page and its JSON.

Each source is classed by what is on disk now, never by what a run reported:

- loaded: the full table is on disk (a successful refresh in the data folder
  whose tables hold at least one row, or a full table kept in this repository);
- raw only: the publisher's files are in the data folder, but no loaded table;
- sample: only a small table or an example is kept;
- planned: nothing usable is kept.

Counts are rows measured in the files (Parquet metadata; CSV and TXT lines less
the header; CSV members of a ZIP). Folders in the data folder are written as
``$WORLDENERGYDATA_DATA_DIR/...`` so no local path reaches public text.

Usage:
    python scripts/audit/source_state.py --data-dir "$WORLDENERGYDATA_DATA_DIR"
writes docs/data-sources/source-state.json and docs/data-sources/source-state.md.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_VAR = "$WORLDENERGYDATA_DATA_DIR"
TABLE_SUFFIXES = {".parquet", ".csv", ".txt"}

# loaded: folder below the data folder written by config/scheduler/reload_data_disk.yml
# raw: folders below the data folder with the publisher's files
# repo: tables kept in this repository; repo_full marks them as the full table
# run_18dec: record count reported by the 18 Dec 2026 refresh (its tables were lost)
SOURCES: list[dict[str, Any]] = [
    {"id": "bsee", "name": "BSEE wells, leases, production",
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
    {"id": "metocean", "name": "Waves and wind (Open-Meteo, NDBC, ERA5)",
     "loaded": "modules/metocean/loaded",
     "repo": ["data/modules/metocean/first_set_percentiles.csv"], "run_18dec": 48},
    {"id": "uswtdb", "name": "Wind farms and turbines (USWTDB)",
     "repo": ["data/modules/wind/uswtdbCSV.zip"], "repo_full": True,
     "run_18dec": 77839},
    {"id": "oil_price", "name": "Oil price",
     "repo": ["data/modules/oil_price/us_crude_oil_first_purchase_price.csv"],
     "repo_full": True, "run_18dec": 800},
    {"id": "marine_safety", "name": "Ship accidents (MAIB, USCG, OSHA)",
     "raw": ["modules/marine_safety/raw"],
     "repo": ["data/modules/marine_safety/mcp/marine_incident_snapshot.csv"],
     "repo_full": True},
    {"id": "cost", "name": "Cost index (PPI)",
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
    """Rows in one table file; 0 for a file that is not a table."""
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        import pyarrow.parquet as pq

        return pq.ParquetFile(path).metadata.num_rows
    if suffix in {".csv", ".txt"}:
        with path.open("rb") as handle:
            lines = sum(1 for _ in handle)
        return max(lines - 1, 0)
    if suffix == ".zip":
        total = 0
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                if member.filename.lower().endswith(".csv"):
                    with archive.open(member) as handle:
                        total += max(sum(1 for _ in handle) - 1, 0)
        return total
    return 0


def walk_files(folder: Path, skip_runs: bool = False):
    for root, dirs, files in os.walk(folder):
        if skip_runs and Path(root) == folder:
            dirs[:] = [d for d in dirs if d != "runs"]
        for name in files:
            path = Path(root, name)
            if not path.is_symlink():
                yield path


def measure_loaded(folder: Path) -> dict[str, Any] | None:
    """A successful refresh with at least one row in its tables, or None."""
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status", "success") != "success":
        return None
    files = [p for p in walk_files(folder, skip_runs=True)
             if p.suffix.lower() in TABLE_SUFFIXES]
    # The tables the job wrote (Parquet outside its raw/ download folder); a job
    # that only downloads (offshore safety) is counted by its raw tables.
    parquet = [p for p in files if p.suffix.lower() == ".parquet"
               and "raw" not in p.relative_to(folder).parts[:-1]]
    tables = parquet or files
    records = sum(table_rows(p) for p in tables)
    if not records:
        # No table, or only empty ones: the full table is not on disk.
        return None
    return {
        "records": records,
        "tables": len(tables),
        "bytes": sum(p.stat().st_size for p in tables),
        "date": str(manifest.get("last_success_ts", ""))[:10] or None,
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
    present = [p for p in paths if (repo_root / p).is_file()]
    if not present:
        return None
    return {
        "records": sum(table_rows(repo_root / p) for p in present),
        "files": present,
        "date": git_date(repo_root, present),
    }


def classify(spec: dict[str, Any], data_dir: Path, repo_root: Path) -> dict[str, Any]:
    loaded = measure_loaded(data_dir / spec["loaded"]) if spec.get("loaded") else None
    raw = measure_raw([data_dir / r for r in spec.get("raw", [])])
    repo = measure_repo(repo_root, spec.get("repo", []))
    row: dict[str, Any] = {"id": spec["id"], "name": spec["name"]}
    if loaded:
        row.update(state="loaded", records=loaded["records"], date=loaded["date"],
                   folder=f"{DATA_VAR}/{spec['loaded']}", tables=loaded["tables"],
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
    counts = state["counts"]
    summary = ", ".join(
        f"{counts.get(s, 0)} {s}" for s in state["states"]
    )
    lines = [
        f"# The 14 public sources: state on disk, {state['measured_on']}",
        "",
        f"**Answer.** Measured on disk on {state['measured_on']}: {summary}.",
        "",
        "Generated by `scripts/audit/source_state.py` from the files themselves; "
        "the freshness register reads `source-state.json` next to this page. "
        "Folders "
        f"marked `{DATA_VAR}` are in the permanent data folder, outside Git; "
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
        "Dates: a loaded refresh gives its success time; raw only gives the newest "
        "raw file; a repository file gives its last commit.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path,
                        default=os.environ.get("WORLDENERGYDATA_DATA_DIR"))
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--date",
                        default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--md-output", type=Path)
    args = parser.parse_args(argv)
    if not args.data_dir or not Path(args.data_dir).is_dir():
        parser.error("--data-dir (or WORLDENERGYDATA_DATA_DIR) must name a folder")
    state = build(Path(args.data_dir), args.repo_root, args.date)
    out_dir = args.repo_root / "docs" / "data-sources"
    json_out = args.json_output or out_dir / "source-state.json"
    md_out = args.md_output or out_dir / "source-state.md"
    json_out.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    md_out.write_text(render(state), encoding="utf-8")
    print(f"{json_out}: " + ", ".join(f"{v} {k}" for k, v in state["counts"].items()))
    if args.json_output is None and args.repo_root == REPO_ROOT:
        # The freshness register page shows this state; keep the two in step.
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import render_freshness_register as register

        register.main([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
