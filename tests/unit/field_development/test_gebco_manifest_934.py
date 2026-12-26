"""The GEBCO 2024 manifest row pins a fetched digest and inspected conventions (#934).

Until the 7,466,018,396-byte CF netCDF was fetched, the row carried no SHA-256
and ``convention_evidence.status`` was ``assumed``, so ``read_depth_grid``
refused every GEBCO read. These checks pin the evidence recorded from one full
fetch: the digest, the retrieval date, the inspected variable units and the
sign of a deep-ocean sample. They read only the committed manifest; no network
request and no local grid are needed.
"""

import re

import pytest

from worldenergydata.field_development.bathymetry import load_manifest
from worldenergydata.field_development.bathymetry_grid import _qualify_conventions
from worldenergydata.field_development.terrain import load_terrain_sources

RESOLVED_URL = (
    "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2024/ice_surface_elevation/"
    "netcdf/GEBCO_2024_CF.nc"
)


@pytest.fixture(scope="module")
def row() -> dict:
    rows = [r for r in load_manifest() if r["source_id"] == "gebco_global_bathymetry"]
    assert len(rows) == 1
    return rows[0]


def test_row_pins_a_sha256_and_a_retrieval_date(row: dict) -> None:
    assert re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"]))
    assert "sha256_reason" not in row
    assert str(row["retrieval_date_utc"]).startswith("2026-12-26")


def test_row_size_and_destination_match_the_catalog(row: dict) -> None:
    catalog = load_terrain_sources()["gebco_global_bathymetry"]
    assert row["size_bytes"] == catalog["download_size_bytes"] == 7466018396
    assert row["head"]["size_bytes"] == row["size_bytes"]
    assert row["head"]["status"] == 200
    assert row["head"]["checked_at_utc"].startswith("2026-12-26")
    assert row["final_url"] == RESOLVED_URL
    assert row["filename"] == catalog["download_filename"]


def test_conventions_were_inspected_from_the_file(row: dict) -> None:
    evidence = row["convention_evidence"]
    assert evidence["status"] == "inspected"
    assert evidence["variables"]["lon"]["units"] == "degrees_east"
    assert evidence["variables"]["lat"]["units"] == "degrees_north"
    assert evidence["variables"]["elevation"]["units"] in ("m", "meters")
    assert evidence["variables"]["elevation"]["dimensions"] == ["lat", "lon"]
    # A deep-ocean sample is negative, so elevation is positive up.
    assert evidence["point_value"] < 0
    assert row["vertical_convention"] == "elevation_positive_up"
    # The reader's own qualification gate now accepts the row.
    _qualify_conventions(row)


def test_limitation_no_longer_claims_an_incomplete_transfer(row: dict) -> None:
    assert "Incomplete" not in row["limitation"]
    assert row["readiness_status"] == "partial"
