"""TNM products API record for the pinned 3DEP probe tile n30w096 (#933).

The pinned row came from the ``current`` staged path. The TNM products API
lists the same tile under ``historical/`` with its publication date. The row
ties the two by the S3 ETag and byte count of both objects, read on
26 Dec 2026. Tests use the committed JSON only.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta

import numpy as np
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


def test_historical_head_matches_december_26_capture():
    """Pin the TNM URL and HEAD headers recorded in #2837 independently of the listing."""
    row = _probe_row()
    record = dem_tile_product_record(row)
    head = row["tnm_product"]["object_match"]
    assert (
        head["historical_url"]
        == record["download_url"]
        == (
            "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/"
            "historical/n30w096/USGS_13_n30w096_20260623.tif"
        )
    )
    assert head["historical_size_bytes"] == 487_781_914
    assert head["historical_etag"] == '"cd8d0744b7df64f523eb7017ed92dda4-94"'
    assert head["historical_last_modified"] == "2026-06-24T22:03:06Z"


def test_publication_date_matches_the_fgdc_pubdate():
    row = _probe_row()
    record = dem_tile_product_record(row)
    pubdate = row["convention_evidence"]["vertical"]["metadata_pubdate"]
    assert record["publication_date"].replace("-", "") == pubdate


@pytest.mark.parametrize("old,new", [("n30w096", "n31w096"), ("20260623", "20240229")])
def test_historical_head_cannot_certify_another_url(old, new):
    product_row = deepcopy(_probe_row())
    product = product_row["tnm_product"]
    product["download_url"] = product["download_url"].replace(old, new)
    _refused(product_row)


def test_historical_head_and_product_must_identify_the_pinned_tile():
    row = deepcopy(_probe_row())
    product = row["tnm_product"]
    adjacent = product["download_url"].replace("n30w096", "n31w096")
    product["download_url"] = product["object_match"]["historical_url"] = adjacent
    _refused(row)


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


# --- after-merge read of #2837 -------------------------------------------
# Point 1: the listing evidence pinned in ``row["server"]`` must agree with
# both HEAD records. Point 2: blank text and nonpositive counts never match.

_SIZE_PATHS = [
    ("size_bytes",),
    ("server", "size_bytes"),
    ("tnm_product", "size_bytes"),
    ("tnm_product", "object_match", "current_size_bytes"),
    ("tnm_product", "object_match", "historical_size_bytes"),
]
_TEXT_PATHS = [
    ("server", "etag"),
    ("tnm_product", "source_id"),
    ("tnm_product", "object_match", "current_etag"),
    ("tnm_product", "object_match", "historical_etag"),
]
_OPTIONAL_PATHS = [
    ("tnm_product", "title"),
    ("tnm_product", "publication_date"),
    ("tnm_product", "download_url"),
    ("tnm_product", "meta_url"),
]
_BAD_VALUES = [
    True,
    False,
    np.bool_(True),
    np.ma.masked,
    float("nan"),
    None,
    timedelta(seconds=1),
    np.timedelta64(487781914, "s"),
    datetime(2026, 6, 23),
    np.datetime64("2026-06-23"),
    date(2026, 6, 23),
    complex(487781914, 0),
]


def _set(row: dict, path: tuple, value) -> dict:
    target = row
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return row


def _refused(row: dict) -> None:
    with pytest.raises(TerrainFetchError):
        dem_tile_product_record(row)


def test_pinned_listing_etag_must_match_the_head_records():
    row = _set(
        deepcopy(_probe_row()),
        ("server", "etag"),
        "00000000000000000000000000000000-94",
    )
    _refused(row)


def test_pinned_listing_size_must_match_the_head_records():
    row = _set(deepcopy(_probe_row()), ("server", "size_bytes"), 487781913)
    _refused(row)


@pytest.mark.parametrize(
    "path", [("server",), ("server", "etag"), ("server", "size_bytes")]
)
def test_missing_listing_evidence_is_refused(path):
    row = deepcopy(_probe_row())
    target = row
    for key in path[:-1]:
        target = target[key]
    target.pop(path[-1])
    _refused(row)


@pytest.mark.parametrize(
    "etag",
    [
        "cd8d0744b7df64f523eb7017ed92dda4-94",  # unquoted HEAD value
        '""cd8d0744b7df64f523eb7017ed92dda4-94""',  # quoted twice
        'W/"cd8d0744b7df64f523eb7017ed92dda4-94"',  # weak validator
        '"CD8D0744B7DF64F523EB7017ED92DDA4-94"',  # case differs
        '"cd8d0744b7df64f523eb7017ed92dda4-95"',  # part count differs
    ],
)
def test_head_etags_must_be_the_quoted_listing_etag(etag):
    row = deepcopy(_probe_row())
    match = row["tnm_product"]["object_match"]
    match["current_etag"] = match["historical_etag"] = etag
    _refused(row)


@pytest.mark.parametrize("path", _TEXT_PATHS)
@pytest.mark.parametrize("value", ["  ", "", "\t", " 6a427cc51ba49b09ad1760c5"])
def test_blank_or_padded_identifiers_are_refused(path, value):
    _refused(_set(deepcopy(_probe_row()), path, value))


def test_blank_etags_on_every_side_are_refused():
    row = _set(deepcopy(_probe_row()), ("server", "etag"), "  ")
    match = row["tnm_product"]["object_match"]
    match["current_etag"] = match["historical_etag"] = '"  "'
    _refused(row)


@pytest.mark.parametrize(
    "etag",
    [
        "cd8d0744b7df64f523eb7017ed92dda4-0",
        "cd8d0744b7df64f523eb7017ed92dda4-",
        "cd8d0744b7df64f523eb7017ed92dda",
        "zd8d0744b7df64f523eb7017ed92dda4-94",
        "cd8d0744b7df64f523eb7017ed92dda4-٩٤",
    ],
)
def test_malformed_s3_etag_is_refused_even_when_all_sides_agree(etag):
    row = _set(deepcopy(_probe_row()), ("server", "etag"), etag)
    match = row["tnm_product"]["object_match"]
    match["current_etag"] = match["historical_etag"] = f'"{etag}"'
    _refused(row)


def _multipart_row(parts: int, size: int) -> dict:
    row = deepcopy(_probe_row())
    for path in _SIZE_PATHS:
        _set(row, path, size)
    etag = f"cd8d0744b7df64f523eb7017ed92dda4-{parts}"
    row["server"]["etag"] = etag
    match = row["tnm_product"]["object_match"]
    match["current_etag"] = match["historical_etag"] = f'"{etag}"'
    return row


@pytest.mark.parametrize(
    "parts, size",
    [(95, 487_781_914), (10_001, 10_000 * 5 * 1024**2 + 1), (1, 6 * 1024**3)],
)
def test_impossible_multipart_count_is_refused_even_when_all_sides_agree(parts, size):
    _refused(_multipart_row(parts, size))


@pytest.mark.parametrize("parts, limit", [(1, 5_368_709_120), (2, 10_737_418_240)])
def test_multipart_size_limit_is_inclusive(parts, limit):
    record = dem_tile_product_record(_multipart_row(parts, limit))
    assert record["current_matches_product"] is True
    _refused(_multipart_row(parts, limit + 1))


def test_blank_product_id_is_refused():
    row = deepcopy(_probe_row())
    row["tnm_product"]["source_id"] = "  "
    _refused(row)


@pytest.mark.parametrize("size", [0, -1])
def test_equal_nonpositive_sizes_are_refused(size):
    row = deepcopy(_probe_row())
    for path in _SIZE_PATHS:
        _set(row, path, size)
    _refused(row)


@pytest.mark.parametrize("path", _SIZE_PATHS)
@pytest.mark.parametrize(
    "value",
    _BAD_VALUES
    + [
        487781914.0,
        np.int32(487781914),
        np.int64(487781914),
        np.uint32(487781914),
        "487781914",
    ],
)
def test_size_outside_the_domain_is_refused(path, value):
    _refused(_set(deepcopy(_probe_row()), path, value))


@pytest.mark.parametrize("path", _TEXT_PATHS + _OPTIONAL_PATHS)
@pytest.mark.parametrize("value", _BAD_VALUES + [487781914, np.int64(1)])
def test_text_outside_the_domain_is_refused(path, value):
    _refused(_set(deepcopy(_probe_row()), path, value))


@pytest.mark.parametrize(
    "date_text",
    ["10:20:00", "20260623", "2026-6-23", "2026-02-30", " 2026-06-23", "2026-01- 1"],
)
def test_malformed_publication_date_is_refused(date_text):
    _refused(
        _set(deepcopy(_probe_row()), ("tnm_product", "publication_date"), date_text)
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://:443/catalog",
        "https://example.org:abc/a",
        "https://example.org:/catalog",
        "https://user@example.org/catalog",
        "https://example.org:65536/a",
        "https://[broken",
        "https://{host}/catalog",
        r"https://www.sciencebase.gov\catalog\item",
        "https://example%XZ.org/catalog",
        "https://[::1%{host}]/catalog",
        "https://[v1.{host}]/catalog",
        "https://www.sciencebase.gov/catalog/item/{source_id}",
        r"https://www.sciencebase.gov/catalog\item",
        "https://www.sciencebase.gov/catalog/item/%XZ",
        "https://www.sciencebase.gov/catalog/item/%2",
        "https://example.org/item/%/details",
        "https://example.org/item/%20%2G?view=full",
        "https://example.org/item?id=%XZ",
        "https://example.org/item#{source_id}",
    ],
)
def test_malformed_metadata_url_is_refused(url):
    _refused(_set(deepcopy(_probe_row()), ("tnm_product", "meta_url"), url))


@pytest.mark.parametrize(
    "url",
    [
        "https://%65xample.org:0/catalog",
        "https://192.0.2.1:443/catalog",
        "https://[2001:db8::1]:65535/catalog",
        "https://[v1.example:80]/catalog",
        "https://example.org",
        "https://example.org/catalog/%7Bsource_id%7d/%5C%20%2F",
        "https://example.org/a:b@c/!$&'()*+,;=~?next=/x?y=%23#part/2?",
    ],
)
def test_valid_metadata_url_is_preserved(url):
    row = _set(deepcopy(_probe_row()), ("tnm_product", "meta_url"), url)
    assert dem_tile_product_record(row)["meta_url"] == url


def test_leap_day_publication_date_is_accepted():
    row = _set(
        deepcopy(_probe_row()), ("tnm_product", "publication_date"), "2024-02-29"
    )
    assert dem_tile_product_record(row)["publication_date"] == "2024-02-29"


@pytest.mark.parametrize("path", _OPTIONAL_PATHS)
def test_absent_descriptive_field_is_returned_as_none(path):
    row = deepcopy(_probe_row())
    row["tnm_product"].pop(path[-1])
    assert dem_tile_product_record(row)[path[-1]] is None


@pytest.mark.parametrize("value", [None, float("nan"), [], "row", np.ma.masked])
def test_nonmapping_row_is_refused(value):
    _refused(value)


@pytest.mark.parametrize("value", [["x"], "x", 1, float("nan"), np.ma.masked])
def test_nonmapping_object_match_or_server_is_refused(value):
    _refused(_set(deepcopy(_probe_row()), ("tnm_product", "object_match"), value))
    _refused(_set(deepcopy(_probe_row()), ("server",), value))
