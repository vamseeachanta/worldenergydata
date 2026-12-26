"""The GEBCO catalog entry records what the endpoint actually serves (#934).

The entry written on 2026-07-10 describes a 4,267,373,073-byte zip at the BODC
open_download path. On 2026-12-26 that path answers 301 to a CEDA DAP netCDF
file of 7,466,018,396 bytes, so a fetch helper that trusts the zip record would
refuse the file or write it under the wrong name. These checks pin the recorded
evidence; the live re-check is the `network`-marked test at the end.
"""

import re

import pytest

from worldenergydata.field_development.terrain import load_terrain_sources

REQUEST_URL = "https://www.bodc.ac.uk/data/open_download/gebco/gebco_2024/zip/"
RESOLVED_URL = (
    "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2024/ice_surface_elevation/"
    "netcdf/GEBCO_2024_CF.nc"
)
RESOLVED_SIZE_BYTES = 7466018396


@pytest.fixture(scope="module")
def entry() -> dict:
    return load_terrain_sources()["gebco_global_bathymetry"]


def test_endpoints_record_both_the_request_and_the_resolved_url(entry: dict) -> None:
    endpoints = entry["endpoints"]
    assert endpoints["global_grid_request"] == REQUEST_URL
    assert endpoints["global_grid_netcdf"] == RESOLVED_URL
    # The old key claimed a zip the endpoint no longer serves.
    assert "global_grid_zip" not in endpoints


def test_recorded_size_and_media_type_match_the_resolved_file(entry: dict) -> None:
    assert entry["download_size_bytes"] == RESOLVED_SIZE_BYTES
    assert entry["download_media_type"] == "application/octet-stream"
    assert entry["download_filename"] == "GEBCO_2024_CF.nc"
    assert entry["format"] == "netcdf"
    # A single CF netCDF, not an archive: no member selection step applies.
    assert entry["archive"] is False


def test_verification_states_the_redirect_and_its_date(entry: dict) -> None:
    assert entry["status"] == "verified"
    assert entry["verified_on"] == "2026-12-26"
    text = " ".join(str(entry["verification"]).split())
    assert "301" in text
    assert "dap.ceda.ac.uk" in text
    assert "7,466,018,396" in text
    # The superseded 2026-07-10 zip evidence stays on the record.
    history = " ".join(str(entry["verification_history"]).split())
    assert "2026-07-10" in history and "4,267,373,073" in history


def test_grid_variant_and_sub_ice_alternative_are_named(entry: dict) -> None:
    assert entry["grid_variant"] == "ice_surface_elevation"
    notes = " ".join(str(entry["notes"]).split())
    assert "sub_ice_topo" in notes
    assert entry["endpoints"]["sub_ice_topo_netcdf"].endswith(
        "GEBCO_2024_sub_ice_topo.nc"
    )
    # The 2025 probe belongs with the dated evidence, not the standing notes.
    assert "gebco_2025" in " ".join(str(entry["verification"]).split())


def test_allowed_hosts_cover_every_hop_of_the_redirect(entry: dict) -> None:
    assert entry["allowed_hosts"] == ["dap.ceda.ac.uk", "www.bodc.ac.uk"]


def test_recorded_sizes_are_plain_integers(entry: dict) -> None:
    assert isinstance(entry["download_size_bytes"], int)
    assert not isinstance(entry["download_size_bytes"], bool)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(entry["verified_on"]))


@pytest.mark.network
@pytest.mark.slow
def test_live_endpoint_still_redirects_to_the_recorded_file(entry: dict) -> None:
    """Re-check the recorded evidence against the live endpoint."""
    import urllib.request

    request = urllib.request.Request(REQUEST_URL, method="HEAD")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(
            request, timeout=60
        ) as response:  # noqa: S310 (https pinned above)
            status, location = response.status, response.headers.get("Location")
    except _Redirected as redirect:
        status, location = redirect.status, redirect.location
    assert status == 301
    assert location == entry["endpoints"]["global_grid_netcdf"]


class _Redirected(Exception):
    def __init__(self, status: int, location: str | None):
        super().__init__(status)
        self.status = status
        self.location = location


class _NoRedirect(
    __import__("urllib.request", fromlist=["HTTPRedirectHandler"]).HTTPRedirectHandler
):
    def redirect_request(
        self, req, fp, code, msg, headers, newurl
    ):  # noqa: ANN001, D102
        raise _Redirected(code, newurl)
