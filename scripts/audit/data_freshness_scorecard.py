#!/usr/bin/env python3
"""Build a module-level data freshness scorecard."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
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


def _freshness_status(
    catalog_status: str,
    dataset_count: int,
    metadata: dict[str, Any],
    scheduler_manifest: dict[str, Any],
    report_date: str,
    has_local_data: bool = False,
) -> str:
    if scheduler_manifest:
        scheduler_status = scheduler_manifest.get("status", "success")
        if scheduler_status != "success":
            return "stale"
        last_success = _parse_datetime(scheduler_manifest.get("last_success_ts"))
        # A run can succeed on old files; then the files' own date decides.
        raw_files = _parse_datetime(scheduler_manifest.get("raw_files_date"))
        if raw_files and (last_success is None or raw_files < last_success):
            last_success = raw_files
        interval_days = int(scheduler_manifest.get("refresh_interval_days") or 7)
        report_dt = _parse_datetime(f"{report_date}T00:00:00+00:00")
        if last_success and report_dt:
            age_days = (report_dt - last_success).days
            return "fresh" if age_days <= interval_days else "stale"
        return "unknown"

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
    project_root: Path, module_id: str, data_root: Path | None, output: str | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (metadata, manifest), preferring a run stored in ``data_root``.

    The pair always comes from one folder, so counts and dates describe one run.
    """
    if data_root is not None:
        external = data_root / (output or f"modules/{module_id}")
        manifest = _load_json(external / "manifest.json")
        if manifest:
            return _load_json(external / "_metadata.json"), manifest
    local = project_root / "data" / "modules" / module_id
    return _load_json(local / "_metadata.json"), _load_json(local / "manifest.json")


def build_scorecard(
    project_root: Path,
    report_date: str | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Build a module-keyed freshness scorecard.

    Refreshed data is kept outside git. ``data_root`` is the folder named by
    WORLDENERGYDATA_DATA_DIR during the refresh; without it, only records inside
    the checkout count.
    """
    report_date = report_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    module_manifest = _module_records(_load_yaml(project_root / "module-manifest.yaml"))
    catalog_modules = _catalog_modules(
        _load_yaml(project_root / "data" / "catalog.yaml")
    )
    module_ids = sorted(set(module_manifest) | set(catalog_modules))

    outputs = _output_directories(project_root)
    modules: dict[str, dict[str, Any]] = {}
    for module_id in module_ids:
        manifest_entry = module_manifest.get(module_id, {})
        catalog_entry = catalog_modules.get(module_id, {})
        metadata, scheduler_manifest = _refresh_record(
            project_root, module_id, data_root, outputs.get(module_id)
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
            "freshness_status": _freshness_status(
                catalog_status,
                dataset_count,
                metadata,
                scheduler_manifest,
                report_date,
                (project_root / "data" / "modules" / module_id).is_dir(),
            ),
            "fixture_readiness": _fixture_readiness(project_root, manifest_entry),
            "in_scheduler": bool(manifest_entry.get("in_scheduler", False)),
            "public_cli": bool(manifest_entry.get("public_cli", False)),
            "dataset_count": dataset_count,
            "record_count": record_count,
            "last_refresh": metadata.get("last_refresh"),
            "scheduler_last_success_ts": scheduler_manifest.get("last_success_ts"),
            "refresh_interval_days": scheduler_manifest.get("refresh_interval_days"),
            "raw_files_date": scheduler_manifest.get("raw_files_date"),
        }

    return {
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
        "Scheduler Success | Raw files date | Snapshot retrieval (UTC) | "
        "Fixture Readiness |",
        "|---|---|---|---:|---:|---|---|---|---|---|",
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
            "{raw_files_date} | {snapshots} | {fixture_readiness} |".format(
                snapshots=", ".join(snapshots),
                module=module_id,
                catalog_status=entry["catalog_status"],
                freshness_status=entry["freshness_status"],
                dataset_count=entry["dataset_count"],
                record_count=entry["record_count"],
                last_refresh=entry.get("last_refresh") or "",
                scheduler_last_success_ts=entry.get("scheduler_last_success_ts") or "",
                raw_files_date=entry.get("raw_files_date") or "",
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
    parser.add_argument(
        "--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d")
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
    args = parse_args(argv)
    project_root = args.project_root.resolve()
    if args.data_root is not None and not args.data_root.is_dir():
        raise SystemExit("--data-root is not a folder")
    scorecard = build_scorecard(
        project_root, report_date=args.date, data_root=args.data_root
    )

    json_output = args.json_output or project_root / "data" / "freshness-scorecard.json"
    json_output.parent.mkdir(parents=True, exist_ok=True)
    json_output.write_text(
        json.dumps(scorecard, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    report_output = args.report_output or _default_report_path(project_root, args.date)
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
