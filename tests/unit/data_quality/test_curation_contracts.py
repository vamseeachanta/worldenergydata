"""Pin the committed tables that no other test covers.

Row counts, keys and units come from the review in
docs/data-quality/curation-review-2026-12-18.md. A known fault is pinned with a
strict xfail: repairing the data makes the test fail, which is the reminder to
remove the marker and the warning in that dataset's README.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
MODULES = ROOT / "data" / "modules"
CURRENT = MODULES / "bsee" / "current"
MEMBERS = ROOT / "packages"
VESSELS = "packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data"
LNG = "packages/worldenergydata-lng_terminals/src/worldenergydata/lng_terminals/_data"

# path, rows, key columns
TABLES = [
    ("data/wti-monthly.csv", 491, ["Date"]),
    (
        "data/modules/oil_price/us_crude_oil_first_purchase_price.csv",
        800,
        ["frequency", "period"],
    ),
    (
        "data/modules/pipeline_safety/raw/kaggle_usdot_pipeline/database.csv",
        2795,
        ["Report Number"],
    ),
    (
        "data/modules/bsee/jackup_liftboat_activity/activity_1997_2025.csv.gz",
        38492,
        ["activity_id"],
    ),
    ("data/modules/subsea/curated/manifold_suppliers.csv", 10, ["COMPANY"]),
    # Rebuilt from the class formula by #2343; jumpers have no public source.
    ("data/modules/subsea/curated/mooring_components.csv", 360, ["COMPONENT_ID"]),
    ("data/modules/subsea/curated/rigid_jumper_specs.csv", 0, ["COMPONENT_ID"]),
    (
        "data/modules/wind/irena_offshore_installed_cost_2010_2024.csv",
        15,
        ["year"],
    ),
    (
        "data/modules/frontier_basins/curated/frontier_discoveries.csv",
        51,
        ["DISCOVERY_NAME"],
    ),
    (f"{LNG}/curated/terminals_seed.csv", 227, ["terminal_name"]),
]


def _read(path: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(ROOT / path, low_memory=False, **kwargs)


@pytest.mark.parametrize(
    ("path", "rows", "key"), TABLES, ids=[Path(t[0]).name for t in TABLES]
)
def test_table_has_expected_rows_and_unique_complete_keys(path, rows, key):
    table = _read(path)
    assert len(table) == rows
    assert table[key].notna().all().all()
    assert not table.duplicated(key).any()


@pytest.mark.parametrize("name", ["construction_vessels", "drilling_rigs"])
def test_vessel_csv_and_parquet_hold_the_same_rows(name):
    base = ROOT / VESSELS / "curated" / name
    text = pd.read_csv(f"{base}.csv", low_memory=False)
    parquet = pd.read_parquet(f"{base}.parquet")
    assert text.shape == parquet.shape
    assert list(text.columns) == list(parquet.columns)


# --- units ------------------------------------------------------------------


def _unit_from_name():
    path = ROOT / "scripts" / "generate_catalog.py"
    spec = importlib.util.spec_from_file_location("generate_catalog_units", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._infer_unit


@pytest.mark.parametrize(
    ("column", "kind", "unit"),
    [
        ("WATER_DEPTH", "float", "feet"),
        ("WATER_DEPTH_M", "float", "m"),
        ("WATER_DEPTH_RATING_FT", "float", "feet"),
        ("WEIGHT_AIR_KIPS", "float", "kips"),
        ("WEIGHT_KG_PER_M", "float", "kg/m"),
        ("CASING_WEIGHT", "float", "lb/ft"),
        ("TURBINE_CAPACITY_MW", "float", "MW"),
        ("QUARTERS_CAPACITY", "integer", ""),
        ("TOTAL_DEPTH_DATE", "datetime", ""),
        ("capacity_mtpa", "float", "MTPA"),
        ("capex_usd_million", "float", "USD million"),
        ("GROSS_TONNAGE", "float", "GT"),
        ("WELL_NAME", "string", ""),
    ],
)
def test_unit_follows_the_column_name(column, kind, unit):
    assert _unit_from_name()(column, kind) == unit


def test_committed_schemas_do_not_contradict_unit_suffixes():
    infer = _unit_from_name()
    schemas = [
        *MODULES.glob("*/schema.yaml"),
        *MEMBERS.glob("*/src/worldenergydata/*/_data/schema.yaml"),
    ]
    wrong = []
    for path in schemas:
        for dataset in yaml.safe_load(path.read_text(encoding="utf-8"))["datasets"]:
            columns = dataset.get("columns") or []
            unit_columns = {
                c["name"]
                for c in columns
                if c.get("type") == "string" and c.get("enum")
            }
            for column in columns:
                unit, expected = column.get("unit"), infer(
                    column["name"], column.get("type", "")
                )
                if unit in unit_columns:
                    # The unit is named per row by another column of the table.
                    continue
                if unit and expected and unit != expected:
                    wrong.append((path.parent.name, column["name"], unit, expected))
    assert wrong == []


def test_a_per_row_unit_names_a_listed_column():
    """A unit that is a column name must name an enum column of the same table."""
    schemas = [
        *MODULES.glob("*/schema.yaml"),
        *MEMBERS.glob("*/src/worldenergydata/*/_data/schema.yaml"),
    ]
    found, wrong = [], []
    for path in schemas:
        for dataset in yaml.safe_load(path.read_text(encoding="utf-8"))["datasets"]:
            columns = {c["name"]: c for c in dataset.get("columns") or []}
            for column in columns.values():
                unit = column.get("unit") or ""
                if not unit or unit not in columns:
                    continue
                found.append((path.parent.name, column["name"], unit))
                target = columns[unit]
                if target.get("type") != "string" or not target.get("enum"):
                    wrong.append((path.parent.name, column["name"], unit))
    assert ("offshore_assets", "CAPACITY", "CAPACITY_METRIC") in found
    assert wrong == []


# --- known faults -------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="survey sample is a Git LFS pointer")
def test_no_committed_table_is_a_git_lfs_pointer():
    tables = [*MODULES.rglob("*.csv"), *MEMBERS.glob("*/src/**/*.csv")]
    assert tables
    pointers = [
        p.relative_to(ROOT).as_posix()
        for p in tables
        if p.read_bytes()[:40].startswith(b"version https://git-lfs")
    ]
    assert pointers == []


def test_well_table_rows_have_well_numbers():
    wells = _read(
        "data/modules/bsee/current/wells/well_data.csv", usecols=["API_WELL_NUMBER"]
    )
    assert wells["API_WELL_NUMBER"].notna().all()


def test_bsee_samples_do_not_share_one_list_of_wells():
    # The ten samples that shared one list were deleted (PRO-132, #2342).
    lists = []
    for path in sorted(CURRENT.glob("*/*.csv")):
        sample = pd.read_csv(path, nrows=100, low_memory=False)
        if "API_WELL_NUMBER" in sample:
            lists.append(tuple(sample["API_WELL_NUMBER"].astype("int64")))
    # Tables on different subjects cannot all list the same 100 wells in order.
    assert max(lists.count(wells) for wells in lists) <= 2


def test_rigid_jumper_ratings_stay_below_yield_pressure():
    jumpers = _read("data/modules/subsea/curated/rigid_jumper_specs.csv")
    grade = jumpers["MATERIAL_GRADE"].str.extract(r"(\d+)")[0].astype(float)
    yield_pressure = 2 * grade * 1000 * jumpers["WALL_THICKNESS_IN"] / jumpers["OD_IN"]
    assert (jumpers["PRESSURE_RATING_PSI"] < yield_pressure).all()


def test_invented_incidents_are_labelled_and_nothing_publishes_them():
    folder = MODULES / "marine_safety" / "synthetic"
    assert "not real" in (folder / "README.md").read_text(encoding="utf-8")
    # The hurricane mooring infographic built on them was withdrawn (#2344).
    reports = ROOT / "reports" / "modules" / "marketing"
    assert not list(reports.glob("*hurricane_mooring*"))
