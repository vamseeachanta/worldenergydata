"""The USGS 3DEP catalog entries carry a current, dated re-verification (#933).

Both entries were last verified on 2026-07-10. On 2026-12-26 the dynamic
service still answers, but what it serves has moved on: the service reports a
December 2026 3DEP publication date, the 64x64 clip is a different byte length,
and the TNM query returns five products where it returned four. These checks
pin the re-verification; the live re-check is the `network`-marked test.
"""

import re

import pytest

from worldenergydata.field_development.terrain import load_terrain_sources

EXPORT_IMAGE_URL = (
    "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/"
    "ImageServer/exportImage"
)
STAGED_TILE_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/"
    "n30w096/USGS_13_n30w096.tif"
)
STAGED_TILE_SIZE_BYTES = 487781914


@pytest.fixture(scope="module")
def sources() -> dict:
    return load_terrain_sources()


def test_both_entries_record_the_december_re_verification(sources: dict) -> None:
    for source_id in ("usgs_3dep_dem", "usgs_3dep_staged_tiles"):
        entry = sources[source_id]
        assert entry["verified_on"] == "2026-12-26", source_id
        assert entry["status"] == "verified", source_id
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(entry["verified_on"]))
        # The superseded July evidence stays on the record.
        history = " ".join(str(entry["verification_history"]).split())
        assert "2026-07-10" in history, source_id


def test_dynamic_service_evidence_names_the_published_date_and_clip(
    sources: dict,
) -> None:
    text = " ".join(str(sources["usgs_3dep_dem"]["verification"]).split())
    assert "December 22, 2026" in text
    assert "66,682" in text
    assert "F32" in text
    history = " ".join(str(sources["usgs_3dep_dem"]["verification_history"]).split())
    assert "66,342" in history
    assert "2026-06-23" in history


def test_staged_tile_evidence_keeps_the_unchanged_size_and_date(sources: dict) -> None:
    entry = sources["usgs_3dep_staged_tiles"]
    text = " ".join(str(entry["verification"]).split())
    assert "487,781,914" in text
    assert "Wed, 24 Jun 2026 22:03:17 GMT" in text
    # The TNM product count for the pinned bbox moved from four to five.
    assert "5 products" in text
    assert entry["probe_tile_size_bytes"] == STAGED_TILE_SIZE_BYTES
    assert isinstance(entry["probe_tile_size_bytes"], int)
    assert not isinstance(entry["probe_tile_size_bytes"], bool)


def test_entries_name_the_hosts_a_fetch_helper_may_contact(sources: dict) -> None:
    assert sources["usgs_3dep_dem"]["allowed_hosts"] == ["elevation.nationalmap.gov"]
    assert sources["usgs_3dep_staged_tiles"]["allowed_hosts"] == [
        "prd-tnm.s3.amazonaws.com",
        "tnmaccess.nationalmap.gov",
    ]


@pytest.mark.network
@pytest.mark.slow
def test_live_endpoints_still_answer_as_recorded(sources: dict) -> None:
    """Re-check the recorded evidence against the live endpoints."""
    import urllib.request

    query = (
        "?bbox=-95.40,29.70,-95.30,29.80&bboxSR=4326&size=64,64"
        "&format=tiff&pixelType=F32&f=image"
    )
    with urllib.request.urlopen(  # noqa: S310 (https URL pinned above)
        EXPORT_IMAGE_URL + query, timeout=90
    ) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "image/tiff"
        head = response.read(4)
    # TIFF little-endian magic, as the recorded clip was.
    assert head == b"II*\x00"

    request = urllib.request.Request(STAGED_TILE_URL, method="HEAD")
    with urllib.request.urlopen(request, timeout=90) as response:  # noqa: S310
        assert response.status == 200
        assert response.headers.get_content_type() == "image/tiff"
        size = int(response.headers["Content-Length"])
    assert size == sources["usgs_3dep_staged_tiles"]["probe_tile_size_bytes"]
