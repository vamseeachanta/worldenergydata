"""Check catalog coverage without reading private or external payloads."""

import csv
import gzip
import json
import subprocess
from datetime import date, timedelta

import pytest
import yaml

from scripts.curation_report import DATA, DAYS, freshness, records, table

ROOT = DATA.parent
DOC = yaml.safe_load((DATA / "catalog/curation.yml").read_text())
REPORT_DATE = date.fromisoformat(DOC["report_date"])


@pytest.fixture(scope="module")
def catalog():
    return {r["path"]: r for r in records(REPORT_DATE)}


def test_coverage_and_report(catalog):
    assert DOC["total_modules"] == len(DOC["modules"])
    assert DOC["total_datasets"] == sum(
        len(g["datasets"]) for g in DOC["modules"].values()
    )
    for path, row in catalog.items():
        assert path.startswith(f"data/modules/{row['module']}/")
        for field in (
            "name",
            "description",
            "source",
            "license",
            "update_frequency",
            "article_series",
            "owner_job",
            "known_gaps",
        ):
            assert row[field], (path, field)
        assert row["status"] in {"draft", "curated"}
        assert row["update_frequency"] in {*DAYS, "static", "on_demand"}
        assert row["row_count"] is None or row["row_count"] >= 0
        if row["availability"] == "withheld":
            assert row["row_count"] is None
        if row["status"] == "curated":
            assert row["availability"] == "tracked"
            assert row["last_refreshed"]
    files = (
        subprocess.check_output(["git", "ls-files", "-z", "data/modules"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    for path in files:
        if path.endswith(".json") and not any(
            part in path
            for part in (
                "manifest",
                "schema",
                "_metadata",
                "checkpoints/",
                "revision.json",
                "freshness.json",
                "layout.json",
                "criteria.json",
                "execution.json",
                "directional_survey_validation/source.json",
            )
        ):
            assert path in catalog, path
        if path.endswith(
            (".csv", ".csv.gz", ".parquet", ".xls", ".xlsx", ".zip", ".csv.md")
        ):
            entry = catalog[path.removesuffix(".md")]
            assert entry["availability"] in {
                "tracked",
                "lfs_stub",
                "pending",
                "withheld",
            }, path
        if path.endswith((".obj", ".msh")):
            assert any(path == p or path.startswith(p + "/") for p in catalog), path
    report = "\n".join(table(catalog.values(), REPORT_DATE)) + "\n"
    assert report == (DATA / "catalog/CATALOG.md").read_text()


def test_counts(catalog):
    for name, row in catalog.items():
        if row["availability"] != "tracked":
            continue
        path = ROOT / name
        assert path.exists(), path
        if row["format"] in ("csv", "csv.gz"):
            opener = gzip.open if name.endswith(".gz") else open
            with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                next(reader)
                count = sum(bool(record) for record in reader)
        elif row["format"] == "json" and row["row_count"] is not None:
            data = json.loads(path.read_text())
            if "records_key" in row:
                for key in row["records_key"].split("."):
                    data = data[key]
            count = len(data)
        elif row["format"] == "mesh":
            count = sum(p.suffix in {".msh", ".obj"} for p in path.rglob("*"))
        else:
            continue
        assert count == row["row_count"], path


def test_fleet_catalog_integration(catalog):
    fleet = catalog["data/modules/offshore_assets/curated/support_fleet.csv"]
    for file in ("catalog.yaml", "catalog/data-catalog.yml"):
        inventory = yaml.safe_load((DATA / file).read_text())
        modules = inventory["modules"]
        assert inventory["total_modules"] == len(modules)
        datasets = [d for g in modules.values() for d in g["datasets"]]
        stores = [d for g in modules.values() for d in g["binary_stores"]]
        if file == "catalog.yaml":
            assert inventory["total_datasets"] == len(datasets)
            assert inventory["total_binary_stores"] == len(stores)
        else:
            assert inventory["total_datasets"] == len(datasets) + len(stores)
        assert inventory["total_size_bytes"] == sum(
            d["size_bytes"] for d in datasets + stores
        )
        group = modules["offshore_assets"]
        entry = next(
            item for item in group["datasets"] if item["path"] == fleet["path"]
        )
        assert entry["row_count"] == fleet["row_count"]
        assert entry["size_bytes"] == (ROOT / entry["path"]).stat().st_size
    registry = yaml.safe_load((DATA / "catalog/source-registry.yml").read_text())
    spec = registry["modules"]["offshore_assets"]["datasets"]["support_fleet"]
    assert spec["update_frequency"] == fleet["update_frequency"]
    assert spec["license"] == fleet["license"]
    with (ROOT / fleet["path"]).open() as stream:
        assert {r["ACCESS_DATE"] for r in csv.DictReader(stream)} == {
            fleet["last_refreshed"]
        }


def test_pending_has_branch_and_evidence(catalog):
    pending = [row for row in catalog.values() if row["availability"] == "pending"]
    assert all(row["revision"] and row["status"] == "draft" for row in pending)
    assert all(row["branch"] for row in pending)
    assert not pending  # The last pending pair landed in #2256.


@pytest.mark.parametrize(
    "name, count", [("offshore_wind_farm_foundations", 150), ("sources", 263)]
)
def test_wind_foundations_landed(catalog, name, count):
    row = catalog[f"data/modules/wind/offshore_foundations/{name}.csv"]
    assert row["availability"] == "tracked"
    assert row["status"] == "draft"
    assert row["row_count"] == count
    assert "branch" not in row and "revision" not in row
    assert (ROOT / row["path"]).is_file()


@pytest.mark.parametrize(
    "name",
    ["megaprojects_lng_export_terminals", "megaprojects_data_center_campuses"],
)
def test_landed_project_tables_and_sources(catalog, name):
    for suffix in ("", "_sources"):
        row = catalog[f"data/modules/cost/curated/{name}{suffix}.csv"]
        assert row["availability"] == "tracked"
        assert "branch" not in row and "revision" not in row
        assert row["row_count"] > 0
        assert row["last_refreshed"]
        assert (ROOT / row["path"]).is_file()


def test_survey_sample_is_catalogued_as_real_data(catalog):
    # The file was a Git LFS pointer until #2342 committed its 7,931 real bytes.
    path = "data/modules/bsee/current/wells/well_directional_surveys.csv"
    assert not (ROOT / path).read_bytes().startswith(b"version https://git-lfs")
    for file in ("catalog.yaml", "catalog/data-catalog.yml"):
        module = yaml.safe_load((DATA / file).read_text())["modules"]["bsee"]
        entry = next(item for item in module["datasets"] if item["path"] == path)
        assert not entry["is_lfs_stub"] and entry["data_status"] == "real"
        assert entry["row_count"] == 100
        assert entry["size_bytes"] == (ROOT / path).stat().st_size
    assert catalog[path]["availability"] == "tracked"
    assert catalog[path]["row_count"] == 100


def test_freshness_window():
    row = dict(path="test", last_refreshed="2026-12-16", update_frequency="quarterly")
    start = date.fromisoformat(row["last_refreshed"])
    assert freshness(row, start + timedelta(days=100)) == "current"
    assert freshness(row, start + timedelta(days=101)) == "stale"
    assert freshness(row | {"last_refreshed": None}, start) == "unknown"
    with pytest.raises(ValueError):
        freshness(row, start - timedelta(days=1))


def test_table_keeps_historical_rows_from_generator(catalog):
    assert list(table(iter(catalog.values()), REPORT_DATE)) == list(
        table(catalog.values(), REPORT_DATE)
    )


def test_yaml_refresh_date_is_json_serializable(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.curation_report.DATA", tmp_path)
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog/curation.yml").write_text(
        """modules:
  example:
    update_frequency: quarterly
    datasets:
      - path: sample.csv
        last_refreshed: 2026-12-16
"""
    )
    for path in ("catalog.yaml", "catalog/data-catalog.yml"):
        (tmp_path / path).write_text("modules: {}")
    [row] = json.loads(json.dumps(list(records(date(2026, 12, 21)))))
    assert row["last_refreshed"] == "2026-12-16"
    assert row["freshness_status"] == "current"
