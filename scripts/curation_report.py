"""Join article curation records and historical inventories by repository path."""

import argparse
import json
from datetime import date
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
# Same grace periods as generate_data_catalog.py, without its package dependencies.
DAYS = {"daily": 2, "weekly": 10, "monthly": 45, "quarterly": 100, "annual": 400}


def freshness(row, as_of):
    last = row["last_refreshed"]
    if not last:
        return "unknown"
    age = (as_of - date.fromisoformat(last)).days
    if age < 0:
        raise ValueError(f"Future refresh for {row['path']}")
    cadence = row["update_frequency"]
    if cadence in ("static", "on_demand"):
        return cadence
    return "stale" if age > DAYS[cadence] else "current"


def records(as_of):
    groups = yaml.safe_load((DATA / "catalog/curation.yml").read_text())["modules"]
    entries = {}
    for group in groups.values():
        defaults = {
            k: v for k, v in group.items() if k not in ("datasets", "legacy_source")
        }
        for item in group["datasets"]:
            path = item["path"]
            if path in entries:
                raise ValueError(f"Duplicate entry for {path}")
            entries[path] = defaults | item

    # Newer inventory wins for overlapping historical paths. Never inspect
    # external storage or turn a snapshot count into a claim of availability.
    for catalog in ("catalog.yaml", "catalog/data-catalog.yml"):
        modules = yaml.safe_load((DATA / catalog).read_text())["modules"]
        for module, old in modules.items():
            for item in old["datasets"] + old["binary_stores"]:
                path = item["path"]
                if path in entries or item["format"] == "binary_directory":
                    continue
                group = groups[module]
                if "legacy_source" not in group:
                    raise ValueError(f"Missing curation record for {path}")
                name = Path(path).stem
                entries[path] = dict(
                    module=module,
                    name=name,
                    path=path,
                    format=item["format"],
                    description=item.get("description") or name.replace("_", " "),
                    row_count=item.get("row_count"),
                    status="draft",
                    source=item.get("source_url") or group["legacy_source"],
                    license=group["license"],
                    owner_job=group["owner_job"],
                    article_series=group["article_series"],
                    update_frequency=item.get("update_frequency")
                    or group["update_frequency"],
                    last_refreshed=item.get("last_refreshed"),
                    availability="historical",
                    known_gaps=f"Only in data/{catalog}. Recheck rights and counts.",
                )
    for row in sorted(entries.values(), key=lambda r: r["path"]):
        if isinstance(row["last_refreshed"], date):
            row["last_refreshed"] = row["last_refreshed"].isoformat()
        yield row | {"freshness_status": freshness(row, as_of)}


def table(rows, as_of):
    yield f"# Dataset catalog, {as_of}"
    yield ""
    yield "See [curation records](curation.yml) for sources, licences, owners and gaps."
    yield "Run `python scripts/curation_report.py --json` for all fields and past entries."
    yield "Dates show the latest recorded refresh or access, including partial updates."
    yield "Withheld counts are not established. Alternate formats and samples overlap."
    yield "Draft entries still need review, even in curated directories."
    yield "Historical counts come from earlier inventories."
    yield ""
    rows = list(rows)
    for historical in (False, True):
        if historical:
            yield "<details><summary>Historical inventories only</summary>"
            yield ""
        yield "| Dataset under data/modules | Rows | Status | Freshness |"
        yield "|---|---:|---|---|"
        for row in rows:
            availability = row["availability"]
            if (availability == "historical") != historical:
                continue
            count = row["row_count"]
            number = f"{count:,}" if count is not None else "not established"
            status = row["status"]
            if availability != "tracked":
                status += " / " + availability
            if "branch" in row:
                status += " " + row["branch"]
            refreshed = row["last_refreshed"] or ""
            label = row["path"].removeprefix("data/modules/")
            freshness_cell = f"{row['freshness_status']} {refreshed}".strip()
            yield f"| `{label}` | {number} | {status} | {freshness_cell} |"
        yield ""
        if historical:
            yield "</details>"
    yield ""
    yield "## Continual improvement"
    yield ""
    yield "Track changes in coverage and source vintages across successive releases."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = records(args.as_of)
    if args.json:
        print(json.dumps(list(rows), indent=2))
    else:
        print("\n".join(table(rows, args.as_of)))
