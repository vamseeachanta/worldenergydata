#!/usr/bin/env python3
"""Build a module-level data freshness scorecard."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

# Omitted options use the environment and UTC clock. A supplied value must
# satisfy the reader's input contract, including when it is falsey.
_DEFAULT: Any = object()
UKCS_TABLE = re.compile(r"ukcs_production_([1-9][0-9]{3})_monthly[.]parquet")


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_datetime(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _module_records(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("modules", []):
        module_id = entry.get("id")
        if module_id:
            records[module_id] = entry
    return records


def _catalog_modules(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    modules = catalog.get("modules", {})
    return modules if isinstance(modules, dict) else {}


def _report_instant(day: str | None) -> datetime:
    if day is None:
        return datetime.now(timezone.utc)
    return datetime.combine(date.fromisoformat(day), time.max, timezone.utc)


def _age_status(timestamp: str | None, days: int, now: datetime) -> str:
    """A successful check is current up to and including its deadline."""
    if not timestamp:
        return "missing"
    checked = _parse_datetime(timestamp)
    if checked is None or checked > now or type(days) is not int or days <= 0:
        return "unknown"
    return "stale" if now - checked > timedelta(days=days) else "fresh"


def _catalog_status(
    catalog_status: str,
    dataset_count: int,
    metadata: dict[str, Any],
    has_local_data: bool,
) -> str:
    if catalog_status == "empty":
        return "empty"
    if catalog_status == "sample":
        return "sample"
    if dataset_count == 0 and not metadata and not has_local_data:
        return "missing"
    if catalog_status in {"runtime_fetched", "unknown"}:
        return "unknown"
    return catalog_status or "unknown"


def _fixture_readiness(project_root: Path, manifest_entry: dict[str, Any]) -> str:
    """Report packaged for a manifest-declared, repository-relative, existing nonempty path."""
    declaration = manifest_entry.get("fixture_catalog")
    if not isinstance(declaration, str) or not declaration:
        return "none"
    relative_path = Path(declaration)
    if not relative_path.parts or relative_path.anchor or ".." in relative_path.parts:
        return "none"
    # A checkout may link into a local data mount. Such data is not packaged.
    fixture_path = project_root
    for part in relative_path.parts:
        fixture_path = fixture_path / part
        if _is_link(fixture_path):
            return "none"
    return "packaged" if _has_regular_fixture(fixture_path) else "none"


def _is_link(path: Path) -> bool:
    """Treat symbolic links and Windows junctions (Python 3.12+) alike."""
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(is_junction and is_junction())


def _has_regular_fixture(path: Path) -> bool:
    """Find a nonempty regular file reachable without following any link.

    A directory counts only through such a file, so a directory that holds
    only links to data outside the checkout is not packaged (#928).
    """
    if _is_link(path):
        return False
    if path.is_file():
        return path.stat().st_size > 0
    if path.is_dir():
        return any(_has_regular_fixture(child) for child in sorted(path.iterdir()))
    return False


def _snapshots(project_root: Path) -> dict[str, Any]:
    """Track independently retrieved extracts outside module scheduler totals."""
    directory = project_root / "data/modules/bsee/leases"
    extract = _load_json(directory / "extract_manifest.json")
    sources = _load_json(directory / "source_manifest.json")
    if not extract or not sources:
        return {}
    return {
        "bsee/leases": {
            "record_count": extract["leases_ingested"],
            "retrieved_at_utc": max(f["retrieved_at_utc"] for f in sources["files"]),
            "freshness_status": "unknown",
            "source_manifest": "data/modules/bsee/leases/source_manifest.json",
        }
    }


def _output_directories(project_root: Path) -> dict[str, str]:
    """Return each scheduled module's output path below the data folder."""
    contract = _load_json(project_root / "data/source-refresh-acceptance-contract.json")
    directories: dict[str, str] = {}
    for row in contract.get("sources", []):
        output = row.get("scheduler_output_dir") or ""
        if output.startswith("data/"):
            for key in ("materialized_module_id", "module_id"):
                if row.get(key):
                    directories[row[key]] = output.removeprefix("data/")
    return directories


def _refresh_record(
    project_root: Path, module_id: str, data_root: Path, output: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read one run given two root Paths, a module ID and a relative output path.

    The module ID must be an identifier. Prefer the command's independent
    inventory even when a scheduler has since replaced the live manifest.
    An explicit cost or EIA inventory must cover the complete source.
    """
    from worldenergydata.scheduler.output import validate_output_dir

    if not isinstance(project_root, Path) or not isinstance(data_root, Path):
        raise TypeError("expected project and data root Paths")
    if not isinstance(module_id, str) or not module_id.isidentifier():
        raise ValueError("invalid module ID")
    validate_output_dir(output)
    relative = Path(output)
    if relative.anchor or ".." in relative.parts or not relative.parts:
        raise ValueError("expected a relative module output path")

    folder = data_root / relative
    manifest = _load_json(folder / "_accepted.json") or _load_json(
        folder / "manifest.json"
    )
    if not manifest:
        folder = project_root / "data" / "modules" / module_id
        manifest = _load_json(folder / "manifest.json")
    warning = manifest.get("error_msg") or ""
    if warning.lstrip().lower().startswith(("partial ", "[partial:")):
        return {}, {}
    # A reference-only job or one EIA feed cannot establish a new total,
    # date or header set for the complete source.
    if "tables" in manifest and module_id in {"cost", "eia_us"}:
        if module_id == "cost":
            from worldenergydata.cost.timeseries.dataset import TIMESERIES_CSV

            expected = {f"curated/{TIMESERIES_CSV}"}
        else:
            from worldenergydata.eia.bulk import BULK_FEEDS

            expected = {f"eia_{feed}.parquet" for feed in BULK_FEEDS}
        tables = manifest["tables"]
        if not isinstance(tables, dict) or tables.keys() != expected:
            return {}, {}
    # Scheduler metadata repeats the write count. Even an initial catalogue
    # build must not use it to seed a source total.
    if "records_updated" in manifest or manifest.get("tables"):
        return {}, manifest
    return _load_json(folder / "_metadata.json"), manifest


def _apply_run(
    name: str, row: dict, metadata: dict, manifest: dict, now: datetime
) -> None:
    """Age a module's scorecard row at a timezone-aware datetime.

    The module name must be an identifier and the row, metadata and manifest
    must be dictionaries. Inventory counts and standalone wind or oil price
    totals must be positive Python or NumPy integers to replace saved counts.
    UKCS tables use dated production filenames. Count the latest year only.
    """
    from worldenergydata.bsee.analysis.annual_duration_summary import _integer, _label

    if not _label(name, "module").isidentifier():
        raise ValueError("invalid module ID")
    if not all(isinstance(item, dict) for item in (row, metadata, manifest)):
        raise TypeError("expected a scorecard row, metadata and manifest")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("expected a timezone-aware check time")

    days = row.get("refresh_interval_days")
    stamp = row.get("scheduler_last_success_ts") or row.get("last_refresh")
    tables = manifest.get("tables")
    # A first catalogue build can discover a schedule. Once timed, only the
    # incremental jobs can advance the clock without a table inventory.
    if manifest and (tables or days is None or name in {"cost", "eia_us"}):
        stamp = manifest.get("last_success_ts")
        if days is None:
            days = manifest.get("refresh_interval_days")
        row.update(
            last_refresh=stamp,
            scheduler_last_success_ts=stamp,
            refresh_interval_days=days,
        )
        if manifest.get("status", "success") != "success":
            row["freshness_status"] = "stale"
            return
        if tables:
            counts = {
                _label(key, "table"): _integer(table["rows"], "rows")
                for key, table in tables.items()
            }
            if any(count <= 0 for count in counts.values()):
                raise ValueError(f"{name} invalid table count")
            if name == "ukcs":
                if not all(UKCS_TABLE.fullmatch(key) for key in counts):
                    raise ValueError("invalid UKCS production filename")
                row["record_count"] = counts[max(counts)]
            else:
                row["record_count"] = sum(counts.values())
    elif not manifest and name in {"wind", "oil_price"}:
        # These checkout releases have their own metadata and no scheduler.
        checked = _parse_datetime(metadata.get("last_refresh"))
        saved = _parse_datetime(stamp)
        if (
            checked
            and (saved is None or checked >= saved)
            and "record_count" in metadata
        ):
            total = _integer(metadata["record_count"], "record_count")
            # generate_metadata writes zero and a file modification date.
            if total > 0:
                stamp = metadata["last_refresh"]
                row.update(last_refresh=stamp, record_count=total)
                if checked != saved:
                    row["scheduler_last_success_ts"] = None
    if days is not None or manifest:
        row["freshness_status"] = _age_status(stamp, days, now)


def default_data_root(project_root: Path) -> Path:
    return Path(
        os.getenv("WORLDENERGYDATA_DATA_DIR")
        or os.getenv("WED_DATA_ROOT")
        or project_root / ".cache/public-sources"
    )


def column_signature(columns: list[str]) -> str:
    """Keep the ordered header check portable without committing the tables."""
    return hashlib.sha256(
        json.dumps(columns, separators=(",", ":")).encode()
    ).hexdigest()


def _remember_columns(card, name, manifest):
    if manifest.get("status") == "success" and manifest.get("tables"):
        card.setdefault("column_signatures", {})[name] = {
            key: column_signature(table["columns"])
            for key, table in manifest["tables"].items()
        }


def read_scorecard(
    project_root: Path, data_root: Path = _DEFAULT, now: datetime = _DEFAULT
) -> dict[str, Any]:
    """Age published rows using project and data Paths and an aware datetime.

    Omit the data root or instant to use the configured folder or UTC clock.
    """
    if now is _DEFAULT:
        now = datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("expected a timezone-aware check time")
    if data_root is _DEFAULT:
        data_root = default_data_root(project_root)
    if not isinstance(project_root, Path) or not isinstance(data_root, Path):
        raise TypeError("expected project and data root Paths")
    card = _load_json(project_root / "data/freshness-scorecard.json")
    outputs = _output_directories(project_root)
    for name, row in card["modules"].items():
        if row.get("refresh_interval_days") is None:
            continue
        metadata, manifest = _refresh_record(
            project_root, name, data_root, outputs.get(name, f"modules/{name}")
        )
        _apply_run(name, row, metadata, manifest, now)
        _remember_columns(card, name, manifest)
    card["generated_at"] = now.isoformat()
    card["report_date"] = now.date().isoformat()
    return card


def build_scorecard(
    project_root: Path,
    report_date: str = _DEFAULT,
    data_root: Path = _DEFAULT,
) -> dict[str, Any]:
    """Build a module-keyed freshness scorecard.

    Supply project and data Paths and a YYYY-MM-DD report date. Omit the
    data root or date to use the configured folder or current UTC instant.
    Refreshed data is kept outside git. ``data_root`` is the folder named by
    WORLDENERGYDATA_DATA_DIR during the refresh. In a clean checkout retain
    the published evidence for external runs, including their original dates.
    """
    if report_date is not _DEFAULT and not isinstance(report_date, str):
        raise TypeError("expected a YYYY-MM-DD report date")
    now = _report_instant(None if report_date is _DEFAULT else report_date)
    if report_date is not _DEFAULT and report_date != now.date().isoformat():
        raise ValueError("expected a YYYY-MM-DD report date")
    if data_root is _DEFAULT:
        data_root = default_data_root(project_root)
    if not isinstance(project_root, Path) or not isinstance(data_root, Path):
        raise TypeError("expected project and data root Paths")
    report_date = now.date().isoformat()
    saved = _load_json(project_root / "data/freshness-scorecard.json")
    timed = {
        k: v
        for k, v in saved.get("modules", {}).items()
        if v.get("refresh_interval_days") is not None
    }
    module_manifest = _module_records(_load_yaml(project_root / "module-manifest.yaml"))
    catalog_modules = _catalog_modules(
        _load_yaml(project_root / "data" / "catalog.yaml")
    )
    module_ids = sorted(set(module_manifest) | set(catalog_modules) | set(timed))

    outputs = _output_directories(project_root)
    modules: dict[str, dict[str, Any]] = {}
    for module_id in module_ids:
        previous = timed.get(module_id, {})
        manifest_entry = module_manifest.get(module_id, previous)
        catalog_entry = catalog_modules.get(module_id, {})
        metadata, scheduler_manifest = _refresh_record(
            project_root,
            module_id,
            data_root,
            outputs.get(module_id, f"modules/{module_id}"),
        )
        datasets = catalog_entry.get("datasets", []) or []
        dataset_count = len(datasets)
        record_count = metadata.get("record_count")
        if record_count is None:
            record_count = sum(int(ds.get("row_count") or 0) for ds in datasets)
        catalog_status = manifest_entry.get("catalog_status", "unknown")

        modules[module_id] = {
            "module": module_id,
            "catalog_status": catalog_status,
            "freshness_status": _catalog_status(
                catalog_status,
                dataset_count,
                metadata,
                (project_root / "data" / "modules" / module_id).is_dir(),
            ),
            "fixture_readiness": _fixture_readiness(project_root, manifest_entry),
            "in_scheduler": bool(manifest_entry.get("in_scheduler", False)),
            "public_cli": bool(manifest_entry.get("public_cli", False)),
            "dataset_count": dataset_count,
            "record_count": record_count,
            "last_refresh": metadata.get("last_refresh"),
            "scheduler_last_success_ts": None,
            "refresh_interval_days": previous.get("refresh_interval_days"),
        }
        row = modules[module_id]
        if previous:
            for key in ("last_refresh", "scheduler_last_success_ts", "record_count"):
                row[key] = previous.get(key)
        _apply_run(module_id, row, metadata, scheduler_manifest, now)
        _remember_columns(saved, module_id, scheduler_manifest)

    return {
        **{
            k: saved[k]
            for k in ("refresh_reasons", "fixed_references", "column_signatures")
            if k in saved
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "report_date": report_date,
        "module_count": len(modules),
        "modules": modules,
        "snapshots": _snapshots(project_root),
    }


def write_markdown(scorecard: dict[str, Any], output_path: Path) -> None:
    """Write a Markdown scorecard report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Data Freshness Scorecard — {scorecard['report_date']}",
        "",
        "| Module | Catalog Status | Freshness | Datasets | Records | Last Refresh | "
        "Scheduler Success | Snapshot retrieval (UTC) | Fixture Readiness |",
        "|---|---|---|---:|---:|---|---|---|---|",
    ]
    for module_id, entry in sorted(scorecard["modules"].items()):
        snapshots = [
            f"{key} ({item['record_count']} records) {item['retrieved_at_utc'][:10]}"
            for key, item in scorecard.get("snapshots", {}).items()
            if key.startswith(module_id + "/")
        ]
        lines.append(
            "| {module} | {catalog_status} | {freshness_status} | {dataset_count} | "
            "{record_count} | {last_refresh} | {scheduler_last_success_ts} | "
            "{snapshots} | {fixture_readiness} |".format(
                snapshots=", ".join(snapshots),
                module=module_id,
                catalog_status=entry["catalog_status"],
                freshness_status=entry["freshness_status"],
                dataset_count=entry["dataset_count"],
                record_count=entry["record_count"],
                last_refresh=entry.get("last_refresh") or "",
                scheduler_last_success_ts=entry.get("scheduler_last_success_ts") or "",
                fixture_readiness=entry.get("fixture_readiness", "none"),
            )
        )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _default_report_path(project_root: Path, report_date: str) -> Path:
    return (
        project_root / "docs" / "reports" / f"data-freshness-scorecard-{report_date}.md"
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--date", help="Evaluate at the end of YYYY-MM-DD UTC")
    parser.add_argument(
        "--read", action="store_true", help="Print live JSON without writing"
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        help="external data folder used by the refresh jobs (holds modules/)",
    )
    parser.add_argument("--report-output", type=Path)
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--max-unknown", type=int, default=3)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Read CLI arguments from a list of strings or the process arguments."""
    args = parse_args(argv)
    project_root = args.project_root.resolve()
    if args.data_root is not None and not args.data_root.is_dir():
        raise SystemExit("--data-root is not a folder")
    data_root = args.data_root or default_data_root(project_root)
    if args.read:
        now = _report_instant(args.date)
        print(json.dumps(read_scorecard(project_root, data_root, now), indent=2))
        return 0
    scorecard = build_scorecard(
        project_root,
        report_date=args.date if args.date is not None else _DEFAULT,
        data_root=data_root,
    )

    json_output = args.json_output or project_root / "data" / "freshness-scorecard.json"
    json_output.parent.mkdir(parents=True, exist_ok=True)
    json_output.write_text(
        json.dumps(scorecard, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    report_output = args.report_output or _default_report_path(
        project_root, scorecard["report_date"]
    )
    write_markdown(scorecard, report_output)

    if args.check:
        unknown_count = sum(
            1
            for entry in scorecard["modules"].values()
            if entry["freshness_status"] == "unknown"
        )
        if unknown_count > args.max_unknown:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
