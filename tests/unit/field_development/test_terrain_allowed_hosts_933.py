"""fetch_dem and find_dem_tiles contact only the hosts their catalog entry names.

Issue #933: ``allowed_hosts`` was added to the 3DEP catalog entries (#2798) but
the helpers did not read it. Hosts and URLs below are synthetic test inputs;
the raster contains synthetic elevations.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from tests.modules.field_development.terrain_test_support import tiff_bytes
from worldenergydata.field_development import terrain
from worldenergydata.field_development.terrain import (
    TERRAIN_SOURCES_PATH,
    TerrainFetchError,
)

BBOX = (-95.4, 29.7, -95.3, 29.8)


def tiff_session(status_code: int = 200) -> Mock:
    session = Mock()
    session.get.return_value.content = tiff_bytes()
    session.get.return_value.headers = {}
    session.get.return_value.status_code = status_code
    return session


def catalog_copy(tmp_path: Path, source_id: str, **changes) -> Path:
    catalog = yaml.safe_load(TERRAIN_SOURCES_PATH.read_text(encoding="utf-8"))
    entry = catalog["sources"][source_id]
    for key, value in changes.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    path = tmp_path / "catalog.yml"
    path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
    return path


def test_fetch_dem_refuses_redirects(tmp_path: Path) -> None:
    session = tiff_session()
    terrain.fetch_dem(BBOX, tmp_path / "dem.tif", size=(8, 8), session=session)
    assert session.get.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("status_code", [301, 302, 303, 307, 308])
def test_fetch_dem_redirect_response_is_an_error(tmp_path: Path, status_code) -> None:
    out = tmp_path / "dem.tif"
    with pytest.raises(TerrainFetchError, match="redirect"):
        terrain.fetch_dem(BBOX, out, size=(8, 8), session=tiff_session(status_code))
    assert not out.exists()


@pytest.mark.parametrize(
    "allowed_hosts", [None, [], ["other.example.org"], ["nationalmap.gov"]]
)
def test_fetch_dem_endpoint_host_must_be_listed(tmp_path: Path, allowed_hosts) -> None:
    path = catalog_copy(tmp_path, "usgs_3dep_dem", allowed_hosts=allowed_hosts)
    session = tiff_session()
    with pytest.raises(TerrainFetchError, match="allowed_hosts"):
        terrain.fetch_dem(
            BBOX, tmp_path / "dem.tif", size=(8, 8), catalog_path=path, session=session
        )
    session.get.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "https://user@elevation.nationalmap.gov/exportImage",
        "https://elevation.nationalmap.gov:8443/exportImage",
        "https://elevation.nationalmap.gov.example.org/exportImage",
    ],
)
def test_fetch_dem_rejects_disguised_endpoint(tmp_path: Path, url) -> None:
    catalog = yaml.safe_load(TERRAIN_SOURCES_PATH.read_text(encoding="utf-8"))
    catalog["sources"]["usgs_3dep_dem"]["endpoints"]["export_image"] = url
    path = tmp_path / "catalog.yml"
    path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
    session = tiff_session()
    with pytest.raises(TerrainFetchError):
        terrain.fetch_dem(
            BBOX, tmp_path / "dem.tif", size=(8, 8), catalog_path=path, session=session
        )
    session.get.assert_not_called()


def products_session(status_code: int = 200) -> Mock:
    session = Mock()
    session.get.return_value.status_code = status_code
    session.get.return_value.json.return_value = {"total": 0, "items": []}
    return session


def test_find_dem_tiles_refuses_redirects() -> None:
    session = products_session()
    terrain.find_dem_tiles(BBOX, max_items=1, session=session)
    assert session.get.call_args.kwargs["allow_redirects"] is False


def test_find_dem_tiles_redirect_response_is_an_error() -> None:
    with pytest.raises(TerrainFetchError, match="redirect"):
        terrain.find_dem_tiles(BBOX, max_items=1, session=products_session(302))


def test_find_dem_tiles_endpoint_host_must_be_listed(tmp_path: Path) -> None:
    path = catalog_copy(
        tmp_path, "usgs_3dep_staged_tiles", allowed_hosts=["prd-tnm.s3.amazonaws.com"]
    )
    session = products_session()
    with pytest.raises(TerrainFetchError, match="allowed_hosts"):
        terrain.find_dem_tiles(BBOX, max_items=1, catalog_path=path, session=session)
    session.get.assert_not_called()
