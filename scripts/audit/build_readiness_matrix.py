#!/usr/bin/env python3
"""Build the capability readiness matrix (#349) from presence and collection evidence.

Inputs: the JSON written by ``check_capability_inventory.py``, the output of
``pytest --collect-only -q tests``, the command-line registry and the scheduler
config. Output: one YAML record per module with a readiness lane. The lane is a
statement about presence (source, tests, index, run surface), not about whether a
module's results are correct.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REGISTRY = Path("src/worldenergydata/cli/registry.py")
SCHEDULER = Path("config/scheduler/scheduler_config.yml")

# Command-line family name -> module that owns it, where the two differ.
FAMILY_OWNER = {
    "marine-safety": "marine_safety",
    "lower-tertiary": "lower_tertiary",
    "texas-rrc": "texas_rrc",
    "kansas-kgs": "kansas_kgs",
    "mexico-cnh": "mexico_cnh",
    "lng-terminals": "lng_terminals",
    "safety-analysis": "safety_analysis",
    "vessel-hull-models": "vessel_hull_models",
    "well-dashboard": "well_production_dashboard",
    "ndbc": "metocean",
    "forecast": "production",
    "cost-check": "cost",
    "cost-estimate": "cost",
    "cost-crosscheck": "cost",
}

# Scheduler jobs whose name is not ``<module>_refresh``; owner read from the job's import.
JOB_OWNER = {
    "eia_us_refresh": "eia",
    "hse_sources_refresh": "hse",
    "boem_lease_refresh": "bsee",
    "cost_reference_refresh": "cost",
    "spain_cores_refresh": "spain",
}

# Names listed somewhere that are not packages, with where their code lives.
NOT_A_PACKAGE = {
    "boem_lease": "scheduler job boem_lease_refresh; code in packages/worldenergydata-bsee "
    "(worldenergydata.bsee.boem_lease_fetch)",
    "cost_reference": "scheduler job cost_reference_refresh; code in packages/worldenergydata-cost "
    "(worldenergydata.cost.monthly_refresh)",
    "hse_sources": "scheduler job hse_sources_refresh; code in the hse package "
    "(worldenergydata.hse.monthly_refresh)",
    "spain_cores": "scheduler job spain_cores_refresh; code in packages/worldenergydata-spain "
    "(worldenergydata.spain.production)",
    "frontier_basins": "manifest row; code is the subpackage worldenergydata.canada.emerging_basins",
    "safety_analysis_infra": "manifest row for the package worldenergydata.analysis "
    "(listed in the index as analysis)",
    "oil_price": "data/catalog.yaml entry only; refreshed by scripts/eia/refresh_prices.py",
    "pipeline": "data/catalog.yaml entry only (caller-input template and thickness-loss data)",
}

INFRA = {
    "common",
    "validation",
    "testing",
    "reporting",
    "scheduler",
    "analysis",
    "production",
}

LANES = (
    "implementation-ready",
    "planning-needed",
    "data-missing",
    "docs-stale",
    "blocked/test-infra-risk",
)


def command_families(registry_text: str) -> dict[str, list[str]]:
    """Map each owning module to its command-line family names."""
    names = re.findall(r'^    "([a-z0-9_-]+)": CommandFamily\(', registry_text, re.M)
    if not names:
        raise ValueError("no command families found in the registry")
    owned: dict[str, list[str]] = collections.defaultdict(list)
    for name in names:
        owned[FAMILY_OWNER.get(name, name)].append(name)
    return {k: sorted(v) for k, v in owned.items()}


def scheduler_jobs(config: dict) -> dict[str, list[dict]]:
    """Map each owning module to its scheduler jobs and their enabled flags."""
    owned: dict[str, list[dict]] = collections.defaultdict(list)
    for job in config["jobs"]:
        name = job["name"]
        owner = JOB_OWNER.get(name, name.removesuffix("_refresh"))
        owned[owner].append({"job": name, "enabled": bool(job.get("enabled", True))})
    return dict(owned)


SUMMARY = re.compile(r"^=*\s*(\d+)(?:/\d+)? tests? collected(?P<rest>.*)$")


def collected_per_file(collect_text: str) -> collections.Counter:
    """Count collected test ids per test file from ``pytest --collect-only -q`` output.

    The listing is refused unless it ends in a clean ``N tests collected`` summary:
    pytest still lists the ids of modules that did import when another module fails,
    so a partly failed collection must not be read as a complete one.
    """
    lines = collect_text.splitlines()
    # A keyboard interrupt can precede a clean-looking count of partial results.
    if any(
        line.startswith("ERROR ") or re.match(r"^!*\s*KeyboardInterrupt\b", line)
        for line in lines
    ):
        raise ValueError("the collection listing reports collection errors")
    summaries = [m for m in map(SUMMARY.match, (line.strip() for line in lines)) if m]
    if not summaries:
        raise ValueError("the collection listing has no 'tests collected' summary line")
    if re.search(r"\berrors?\b|[Ii]nterrupted", summaries[-1].group("rest")):
        raise ValueError("the collection listing reports collection errors")
    return collections.Counter(line.split("::", 1)[0] for line in lines if "::" in line)


def classify(row: dict) -> tuple[str, str]:
    """Return (lane, reason) for one module row; the first matching rule wins."""
    name = row["module"]
    if not row["source_paths"]:
        owner = NOT_A_PACKAGE.get(name, "owner not established")
        return "docs-stale", f"name is listed but is not a package: {owner}"
    if row["tests_collected"] == 0 and name != "testing":
        return (
            "blocked/test-infra-risk",
            "source present, no collected test matches the module path",
        )
    if row["catalog_status"] == "empty":
        return "data-missing", "data/catalog.yaml lists the module with no datasets"
    if not row["in_module_index"]:
        suffix = "" if row["in_manifest"] else " or module-manifest.yaml"
        evidence = (
            "source and tests" if row["tests_collected"] else "shared test helpers"
        )
        return "docs-stale", f"{evidence} present, not in MODULE_INDEX.md" + suffix
    if name == "testing" and row["tests_collected"] == 0:
        return (
            "implementation-ready",
            "shared test helpers with no tests of their own; tests/conftest.py imports "
            "worldenergydata.testing.performance and the whole suite collects without error",
        )
    if name in INFRA:
        return "implementation-ready", "shared infrastructure with collected tests"
    if not row["cli_families"] and not any(j["enabled"] for j in row["scheduler_jobs"]):
        return (
            "planning-needed",
            "indexed, tests collected, no CLI family and no enabled scheduler job",
        )
    return (
        "implementation-ready",
        "indexed, tests collected, CLI family or enabled scheduler job",
    )


def build_matrix(
    inventory: dict,
    collect_text: str,
    registry_text: str,
    scheduler_config: dict,
    *,
    date: str,
    main_commit: str | None = None,
) -> dict:
    per_file = collected_per_file(collect_text)
    if not per_file:
        raise ValueError("the collection listing holds no test ids")
    cli = command_families(registry_text)
    jobs = scheduler_jobs(scheduler_config)
    rows = []
    for module in inventory["modules"]:
        name = module["module"]
        tests = module["tests"] or []
        row = {
            "module": name,
            "source_paths": module["source_paths"],
            "in_module_index": module["index"],
            "in_manifest": module["manifest"],
            "catalog_status": module["catalog_status"],
            "cli_families": cli.get(name, []),
            "scheduler_jobs": jobs.get(name, []),
            "test_files_matched": len(tests),
            "tests_collected": sum(per_file.get(path, 0) for path in tests),
            "docs_files_matched": len(module["docs"] or []),
        }
        row["lane"], row["lane_reason"] = classify(row)
        rows.append(row)
    counts = collections.Counter(r["lane"] for r in rows)
    evidence = {
        "main_commit": main_commit,
        "inventory_tool": "scripts/audit/check_capability_inventory.py",
        "inventory_inputs_sha256": inventory["inputs"],
        "collection": "uv sync --frozen --all-extras --python 3.12; pytest --collect-only -q tests",
        "tests_collected_total": sum(per_file.values()),
        "test_match_rule": "a test file counts for a module when its path contains the module name "
        "as a path or name segment (the inventory tool's rule); counts are upper bounds for short names",
    }
    return {
        "issue": 349,
        "date": date,
        "schema": "readiness-refresh/1",
        "evidence": evidence,
        "lanes": {lane: counts.get(lane, 0) for lane in LANES},
        "modules": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path("."))
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--collection", type=Path, required=True)
    parser.add_argument("--date", required=True, help="report date, yyyy-mm-dd")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    root = args.project_root
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    try:
        inputs = (args.inventory, args.collection, root / REGISTRY, root / SCHEDULER)
        if args.output.exists() and any(args.output.samefile(path) for path in inputs):
            raise ValueError("output would overwrite a readiness input")
        matrix = build_matrix(
            json.loads(args.inventory.read_text(encoding="utf-8")),
            args.collection.read_text(encoding="utf-8"),
            (root / REGISTRY).read_text(encoding="utf-8"),
            yaml.safe_load((root / SCHEDULER).read_text(encoding="utf-8")),
            date=args.date,
            main_commit=commit,
        )
    except (OSError, ValueError, KeyError) as error:
        print(f"readiness matrix failed: {error}", file=sys.stderr)
        return 1
    args.output.write_text(
        yaml.safe_dump(matrix, sort_keys=False, width=120), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
