"""Pinned manifest row for the 3DEP staged probe tile n30w096 (#933).

The row records one download of 26 Dec 2026 and the conventions read from it:
the horizontal CRS and NoData from the GeoTIFF itself, the vertical datum and
units from the publisher's FGDC metadata beside the tile. Tests here use the
committed JSON and small synthetic files; the 488 MB tile is not in git.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

from worldenergydata.field_development.terrain import (
    TERRAIN_SOURCES_PATH,
    TerrainFetchError,
)
from worldenergydata.field_development.terrain_tiles import (
    DEM_TILE_MANIFEST_PATH,
    dem_tile_conventions,
    load_dem_tile_manifest,
    verify_dem_tile,
)


def _probe_row() -> dict:
    rows = load_dem_tile_manifest()
    matches = [row for row in rows if row["tile"] == "n30w096"]
    assert len(matches) == 1
    return matches[0]


def test_manifest_is_bundled_beside_the_module():
    assert DEM_TILE_MANIFEST_PATH.name == "dem_tile_manifest.json"
    assert DEM_TILE_MANIFEST_PATH.is_file()


@pytest.mark.slow
def test_wheel_ships_dem_tile_manifest(tmp_path: Path):
    root = Path(__file__).resolve().parents[3]
    package = Path("worldenergydata/field_development")
    for name in ("pyproject.toml", "MANIFEST.in", "README.md"):
        shutil.copy(root / name, tmp_path)
    shutil.copytree(root / "src" / package, tmp_path / "src" / package)
    assets = Path("data/modules/offshore_assets")
    public = (
        "schema.yaml",
        "curated/WORLD_FIELDS_2014.md",
        "curated/world_fields_2014.csv",
        "curated/world_fields_2014_depth_check.csv",
    )
    (tmp_path / assets / "curated").mkdir(parents=True)
    for name in public:
        shutil.copy(root / assets / name, tmp_path / assets / name)
    # A stale copy in the build tree must not enter the distribution.
    (tmp_path / assets / "curated/world_facilities_2014.csv").write_text("stale")
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools.build_meta import build_wheel; build_wheel('dist')",
        ],
        cwd=tmp_path,
        check=True,
    )
    (wheel,) = (tmp_path / "dist").glob("*.whl")
    with ZipFile(wheel) as archive:
        assert not any(
            path.endswith("/world_facilities_2014.csv") for path in archive.namelist()
        )
        member = (package / DEM_TILE_MANIFEST_PATH.name).as_posix()
        assert archive.read(member) == DEM_TILE_MANIFEST_PATH.read_bytes()
        for name in public:
            suffix = f".data/data/share/worldenergydata/offshore_assets/{name}"
            (entry,) = [path for path in archive.namelist() if path.endswith(suffix)]
            assert archive.read(entry) == (root / assets / name).read_bytes()


def test_probe_row_matches_the_catalog_entry():
    catalog = yaml.safe_load(TERRAIN_SOURCES_PATH.read_text(encoding="utf-8"))
    entry = catalog["sources"]["usgs_3dep_staged_tiles"]
    row = _probe_row()
    assert row["source_id"] == "usgs_3dep_staged_tiles"
    assert row["tile"] == entry["probe_tile"]
    assert row["size_bytes"] == entry["probe_tile_size_bytes"] == 487781914
    assert row["source_url"] == entry["endpoints"]["staged_tile_template"].format(
        tile="n30w096"
    )
    assert row["sha256"] == (
        "33a986ecb9abf0bf5a1a0544f30d4b40ebdf4466ee473ae1b3f01509a46e440e"
    )


def test_probe_conventions_name_their_evidence():
    conventions = dem_tile_conventions(_probe_row())
    assert conventions["horizontal_crs"] == "EPSG:4269"
    assert conventions["vertical_datum"] == "North American Vertical Datum of 1988"
    assert conventions["units"] == "m"
    assert conventions["nodata"] == -999999.0
    assert conventions["vertical_datum_basis"] == "publisher_fgdc_metadata"


def test_engineering_suitability_stays_not_evaluated():
    assert _probe_row()["qualification"] == "NOT_EVALUATED"


@pytest.mark.parametrize(
    "path, value",
    [
        (("convention_evidence", "status"), "not_inspected"),
        (("convention_evidence", "vertical", "altdatum"), None),
        (("convention_evidence", "vertical", "altdatum"), "unknown"),
        (("convention_evidence", "vertical", "basis"), None),
        (("convention_evidence", "vertical", "basis"), "assumed"),
        (("convention_evidence", "vertical", "altunits"), "feet"),
        (("convention_evidence", "geotiff", "nodata"), None),
        (("convention_evidence", "geotiff", "crs_authority"), None),
        (("convention_evidence", "geotiff", "crs_authority"), "EPSG:"),
        (("convention_evidence", "geotiff", "crs_authority"), "EPSG:None"),
        (("convention_evidence", "geotiff", "crs_authority"), "EPSG:5703"),
    ],
)
def test_conventions_refuse_missing_or_unit_doubt(path, value):
    row = deepcopy(_probe_row())
    target = row
    for key in path[:-1]:
        target = target[key]
    if value is None:
        target.pop(path[-1])
    else:
        target[path[-1]] = value
    with pytest.raises(TerrainFetchError):
        dem_tile_conventions(row)


def test_verify_refuses_a_file_that_is_not_the_pinned_tile(tmp_path: Path):
    stub = tmp_path / "USGS_13_n30w096.tif"
    stub.write_bytes(b"II*\x00stub")
    with pytest.raises(TerrainFetchError, match="size"):
        verify_dem_tile(stub, _probe_row())


def test_verify_accepts_bytes_matching_a_row(tmp_path: Path):
    payload = b"II*\x00synthetic"
    stub = tmp_path / "tile.tif"
    stub.write_bytes(payload)
    row = deepcopy(_probe_row())
    row["size_bytes"] = len(payload)
    row["sha256"] = "d6c0a4a64d8bd1c9c0bc3ca3a1a2b8e5b0de4ee9b8b2b8e7a70a8e48c6c51c9f"
    with pytest.raises(TerrainFetchError, match="SHA-256"):
        verify_dem_tile(stub, row)
    import hashlib

    row["sha256"] = hashlib.sha256(payload).hexdigest()
    verify_dem_tile(stub, row)
