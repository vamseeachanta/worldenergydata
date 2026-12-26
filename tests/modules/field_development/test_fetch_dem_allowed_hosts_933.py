"""fetch_dem reads the catalogue's ``allowed_hosts`` before it calls out (#933).

PR #2798 added ``allowed_hosts`` to both USGS 3DEP entries, but ``fetch_dem``
still sent the request to whatever ``export_image`` URL the catalogue held and
followed redirects anywhere. These checks pin the host gate: the endpoint host
must be listed, the request goes out with redirects off, and a redirect answer
is refused rather than written or chased. All offline; the session is a Mock.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from worldenergydata.field_development import terrain
from worldenergydata.field_development.terrain import TerrainFetchError, fetch_dem

BBOX = (-95.40, 29.70, -95.30, 29.80)
TIFF_STUB = b"II*\x00stub"


def _catalog_with(tmp_path: Path, **overrides) -> Path:
    """Copy the shipped catalogue with the 3DEP dynamic entry overridden."""
    payload = yaml.safe_load(terrain.TERRAIN_SOURCES_PATH.read_text("utf-8"))
    entry = payload["sources"]["usgs_3dep_dem"]
    for key, value in overrides.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    path = tmp_path / "terrain_sources.yml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return path


def _ok_session() -> Mock:
    session = Mock()
    session.get.return_value.status_code = 200
    session.get.return_value.content = TIFF_STUB
    return session


def test_shipped_catalogue_request_goes_out_with_redirects_off(tmp_path):
    session = _ok_session()
    fetch_dem(BBOX, tmp_path / "dem.tif", size=(8, 8), session=session)
    assert session.get.call_args.kwargs["allow_redirects"] is False


def test_endpoint_host_not_listed_is_refused_before_any_request(tmp_path):
    catalog = _catalog_with(
        tmp_path,
        endpoints={"export_image": "https://mirror.example.org/exportImage"},
    )
    session = _ok_session()
    with pytest.raises(TerrainFetchError, match="allowed_hosts"):
        fetch_dem(BBOX, tmp_path / "dem.tif", catalog_path=catalog, session=session)
    session.get.assert_not_called()


def test_entry_without_allowed_hosts_is_refused(tmp_path):
    catalog = _catalog_with(tmp_path, allowed_hosts=None)
    session = _ok_session()
    with pytest.raises(TerrainFetchError, match="allowed_hosts"):
        fetch_dem(BBOX, tmp_path / "dem.tif", catalog_path=catalog, session=session)
    session.get.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "https://user@elevation.nationalmap.gov/exportImage",
        "https://elevation.nationalmap.gov:8443/exportImage",
    ],
)
def test_userinfo_or_non_default_port_is_refused(tmp_path, url):
    catalog = _catalog_with(tmp_path, endpoints={"export_image": url})
    session = _ok_session()
    with pytest.raises(TerrainFetchError, match="allowed_hosts"):
        fetch_dem(BBOX, tmp_path / "dem.tif", catalog_path=catalog, session=session)
    session.get.assert_not_called()


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_redirect_answer_is_refused_and_nothing_written(tmp_path, status):
    session = Mock()
    session.get.return_value.status_code = status
    session.get.return_value.headers = {"Location": "https://elsewhere.example/x"}
    session.get.return_value.content = TIFF_STUB
    out = tmp_path / "dem.tif"
    with pytest.raises(TerrainFetchError, match="redirect"):
        fetch_dem(BBOX, out, size=(8, 8), session=session)
    assert not out.exists()
