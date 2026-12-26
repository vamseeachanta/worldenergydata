"""TNM products API record for the pinned 3DEP probe tile n30w096 (#933).

The pinned row came from the ``current`` staged path. The TNM products API
lists the same tile under ``historical/`` with its publication date. The row
ties the two by the S3 ETag and byte count of both objects, read on
26 Dec 2026. Tests use the committed JSON only.
"""

from __future__ import annotations

from copy import deepcopy

import pytest

from worldenergydata.field_development.terrain import TerrainFetchError
from worldenergydata.field_development.terrain_tiles import (
    dem_tile_product_record,
    load_dem_tile_manifest,
)


def _probe_row() -> dict:
    (row,) = [r for r in load_dem_tile_manifest() if r["tile"] == "n30w096"]
    return row


def test_probe_row_has_its_tnm_product_record():
    record = dem_tile_product_record(_probe_row())
    assert record["source_id"] == "6a427cc51ba49b09ad1760c5"
    assert record["title"] == "USGS 1/3 Arc Second n30w096 20260623"
    assert record["publication_date"] == "2026-06-23"
    assert record["size_bytes"] == 487781914
    assert record["download_url"].endswith(
        "/historical/n30w096/USGS_13_n30w096_20260623.tif"
    )
    assert record["current_matches_product"] is True


def test_publication_date_matches_the_fgdc_pubdate():
    row = _probe_row()
    record = dem_tile_product_record(row)
    pubdate = row["convention_evidence"]["vertical"]["metadata_pubdate"]
    assert record["publication_date"].replace("-", "") == pubdate


@pytest.mark.parametrize(
    "key, value",
    [
        ("size_bytes", 487781913),
        ("historical_etag", '"00000000000000000000000000000000-94"'),
        ("current_etag", None),
        ("source_id", None),
    ],
)
def test_record_refuses_a_broken_tie(key, value):
    row = deepcopy(_probe_row())
    product = row["tnm_product"]
    target = product if key in product else product["object_match"]
    if value is None:
        target.pop(key)
    else:
        target[key] = value
    with pytest.raises(TerrainFetchError):
        dem_tile_product_record(row)


def test_record_refuses_a_row_without_one():
    row = deepcopy(_probe_row())
    row.pop("tnm_product")
    with pytest.raises(TerrainFetchError, match="not established"):
        dem_tile_product_record(row)
