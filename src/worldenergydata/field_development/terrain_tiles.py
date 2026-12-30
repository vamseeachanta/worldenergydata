"""Bounded retrieval of a selected staged USGS DEM product.

Discovery remains in :func:`terrain.find_dem_tiles`. A successful download
establishes byte transport only: TIFF structure, CRS, vertical datum, coverage,
NoData and suitability for engineering use remain NOT_EVALUATED for it.

``dem_tile_manifest.json`` pins tiles that were downloaded and inspected
(#933): size, SHA-256, the CRS and NoData read from the GeoTIFF, and the
vertical datum and units from the publisher's FGDC metadata. Engineering
suitability stays NOT_EVALUATED there too.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import tempfile
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from worldenergydata.field_development.terrain import (
    TerrainFetchError,
    _checked_endpoint,
    load_terrain_sources,
)

__all__ = [
    "DEM_TILE_MANIFEST_PATH",
    "DemTileDownload",
    "dem_tile_conventions",
    "dem_tile_product_record",
    "download_dem_tile",
    "load_dem_tile_manifest",
    "verify_dem_tile",
]

DEM_TILE_MANIFEST_PATH = Path(__file__).with_name("dem_tile_manifest.json")
# FGDC CSDGM (FGDC-STD-001-1998) section 4.2.1, Altitude System Definition:
# altunits is the publisher's unit name; only metres are accepted here.
_METRE_UNIT_NAMES = {"meters", "metres", "meter", "metre"}

# libtiff tiff.h (accessed 2026-10-21): TIFF_VERSION_CLASSIC=42,
# TIFF_VERSION_BIG=43, TIFF_LITTLEENDIAN=0x4949, TIFF_BIGENDIAN=0x4d4d.
# https://raw.githubusercontent.com/libsdl-org/libtiff/master/libtiff/tiff.h
# These signatures identify TIFF transport; they do not validate GeoTIFF tags.
_TIFF_SIGNATURES = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_SOURCE_ID = "usgs_3dep_staged_tiles"
# Accepted staged-tile ETags and multipart limits:
# https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity-upload.html
# https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html
_S3_ETAG = re.compile(r"[0-9a-f]{32}(?:-([1-9][0-9]{0,4}))?", re.ASCII)
_S3_MIN_PART_BYTES = 5 * 1024**2
_S3_MAX_PART_BYTES = 5 * 1024**3
_S3_MAX_PARTS = 10_000
# https://www.rfc-editor.org/rfc/rfc3986.html#section-3.2.2
_REG_NAME_CHAR = r"(?:[A-Za-z0-9._~!$&'()*+,;=-]|%[0-9A-Fa-f]{2})"
# urlsplit checks bracketed addresses and parsed.port checks the range.
# Match the raw authority to exclude user information and malformed escapes.
_METADATA_AUTHORITY = re.compile(
    r"(?:"
    rf"{_REG_NAME_CHAR}+"  # reg-name or IPv4
    r"|\[[A-Za-z0-9._~!$&'()*+,;=:-]+\]"  # IPv6 or IPvFuture
    r")(?::[0-9]+)?"
)
# RFC 3986 §§3.3–3.5. Match raw components so %2F stays segment data.
_METADATA_PATH = re.compile(rf"(?:{_REG_NAME_CHAR}|[:@/])*")
_METADATA_QUERY_OR_FRAGMENT = re.compile(rf"(?:{_REG_NAME_CHAR}|[:@/?])*")


@dataclass(frozen=True)
class DemTileDownload:
    """Transport receipt retaining a snapshot of the selected TNM product."""

    path: Path
    size_bytes: int
    sha256: str
    product: dict[str, Any]
    retrieved_at: str

    def to_manifest(self) -> dict[str, Any]:
        """Return JSON-ready provenance without a machine-specific file path."""
        return {
            "source_id": _SOURCE_ID,
            "file": self.path.name,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "product": deepcopy(self.product),
            "retrieved_at": self.retrieved_at,
            "qualification": "NOT_EVALUATED",
        }


def _validate_product(product: dict[str, Any], root_url: str) -> str:
    """Accept only explicit GeoTIFF products within the catalog download root.

    Field names follow USGS TNM Access API v1, ProductsResponse (2026 access):
    https://tnmaccess.nationalmap.gov/api/v1/docs . The root permits current
    and historical products, but not arbitrary URLs from supplied metadata.
    """
    if not isinstance(product, dict):
        raise TypeError("product must be a TNM product mapping")
    if not isinstance(product.get("sourceId"), str) or not product["sourceId"].strip():
        raise ValueError("product must retain a nonempty sourceId")
    if product.get("format") != "GeoTIFF":
        raise ValueError("product format must be GeoTIFF")
    size = product.get("sizeInBytes")
    if size is not None and (type(size) is not int or size < 0):
        raise ValueError("product sizeInBytes must be a nonnegative integer")
    url = product.get("downloadURL")
    if not isinstance(url, str) or not url:
        raise ValueError("product must contain downloadURL")
    root = urlsplit(root_url)
    parsed = urlsplit(url)
    if (
        root.scheme != "https"
        or not root.netloc
        or not root.path.endswith("/")
        or parsed.scheme != "https"
        or parsed.netloc != root.netloc
        or not parsed.path.startswith(root.path)
        or not parsed.path.lower().endswith(".tif")
        or parsed.query
        or parsed.fragment
        or any(part in {".", ".."} for part in parsed.path.split("/"))
        or any(char in url for char in ("%", "\\"))
        or any(char.isspace() or ord(char) < ord(" ") for char in url)
    ):
        raise ValueError("product downloadURL must be a direct catalog-root TIFF URL")
    return url


def download_dem_tile(
    product: dict[str, Any],
    out_path: Path,
    *,
    max_bytes: int,
    timeout: float,
    catalog_path: Path | None = None,
    session: requests.Session | None = None,
) -> DemTileDownload:
    """Stream one selected TNM GeoTIFF with an explicit byte budget and timeout.

    ``product`` is an item returned by ``terrain.find_dem_tiles``; source
    metadata is copied without resolution or datum inference. ``max_bytes``
    and ``timeout`` are caller resource limits, not terrain acceptance limits.
    A missing or zero product size is treated as unknown. Positive advertised
    sizes and any HTTP Content-Length must match the received byte count.

    The download host must be listed in the catalog entry's ``allowed_hosts``,
    on port 443 with no user information. Redirects and non-identity encodings
    are refused. Files appear at out_path
    only after the complete stream passes byte-count and TIFF-signature checks.
    Existing files (including ones created during transfer) are never replaced.
    Temporary staging is on the destination filesystem; failures remove only
    that staging file. Hard-link publication requires filesystem support.
    HTTP and filesystem exceptions propagate; invalid transport raises
    :class:`TerrainFetchError`. No bulk download or retry loop is implicit.
    """
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be finite and positive")
    entry = load_terrain_sources(catalog_path)[_SOURCE_ID]
    if entry["status"] != "verified":
        raise TerrainFetchError("staged DEM source is not verified")
    snapshot = deepcopy(product)
    url = _validate_product(snapshot, entry["endpoints"]["staged_download_root"])
    # The root check binds the URL to the catalog root; allowed_hosts (#933)
    # is the list of hosts a terrain helper may contact, checked as well.
    _checked_endpoint(_SOURCE_ID, entry, url)
    expected_size = snapshot.get("sizeInBytes")
    if expected_size and expected_size > max_bytes:
        raise TerrainFetchError("product size exceeds download budget")
    target = Path(out_path)
    if target.exists() or target.is_symlink():
        raise FileExistsError("destination already exists")

    http = session or requests
    with http.get(
        url,
        stream=True,
        allow_redirects=False,
        headers={"Accept-Encoding": "identity"},
        timeout=timeout,
    ) as response:
        response.raise_for_status()
        if response.status_code != requests.codes.ok:
            raise TerrainFetchError("download requires a complete HTTP response")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise TerrainFetchError("unexpected download content encoding")
        content_length = response.headers.get("Content-Length")
        if content_length is not None:
            try:
                content_length = int(content_length)
            except (ValueError, TypeError) as exc:
                raise TerrainFetchError("invalid download content length") from exc
            if content_length < 0:
                raise TerrainFetchError("invalid download content length")
            if content_length > max_bytes:
                raise TerrainFetchError("content length exceeds download budget")

        target.parent.mkdir(parents=True, exist_ok=True)
        digest = sha256()
        count = 0
        prefix = b""
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".dem-") as staged:
            # Use the standard-library copy buffer size; it is an I/O allocation
            # choice, independent of the explicit caller byte budget.
            for chunk in response.iter_content(chunk_size=shutil.COPY_BUFSIZE):
                count += len(chunk)
                if count > max_bytes:
                    raise TerrainFetchError("stream exceeds download budget")
                prefix = (prefix + chunk)[: len(_TIFF_SIGNATURES[0])]
                digest.update(chunk)
                staged.write(chunk)
            if prefix not in _TIFF_SIGNATURES:
                raise TerrainFetchError("download did not return a TIFF signature")
            if content_length is not None and count != content_length:
                raise TerrainFetchError("received bytes differ from content length")
            if expected_size and count != expected_size:
                raise TerrainFetchError("received bytes differ from product size")
            staged.flush()
            # link() publishes a complete file atomically and fails if target
            # already exists, including when another writer won the race.
            os.link(staged.name, target)

    return DemTileDownload(
        path=target,
        size_bytes=count,
        sha256=digest.hexdigest(),
        product=snapshot,
        retrieved_at=datetime.now(timezone.utc).isoformat(),
    )


def load_dem_tile_manifest(path: Path = DEM_TILE_MANIFEST_PATH) -> list[dict[str, Any]]:
    """Return the pinned tile rows; the bundled manifest is read-only at runtime."""
    with Path(path).open(encoding="utf-8") as stream:
        return list(json.load(stream)["files"])


def dem_tile_conventions(row: dict[str, Any]) -> dict[str, Any]:
    """Return the inspected conventions of a manifest row, or refuse.

    The horizontal CRS and NoData come from the GeoTIFF tags. The staged tiles
    carry no vertical CRS, so the vertical datum and units come from the
    publisher's FGDC metadata, and the result names that basis. Only the
    inspected NAD83 and NAVD88 conventions of the pinned tile are supported.
    Engineering suitability is outside this check.
    """
    evidence = row.get("convention_evidence") or {}
    if evidence.get("status") != "inspected":
        raise TerrainFetchError("tile conventions are not inspected")
    geotiff = evidence.get("geotiff") or {}
    vertical = evidence.get("vertical") or {}
    crs = geotiff.get("crs_authority")
    nodata = geotiff.get("nodata")
    datum = vertical.get("altdatum")
    basis = vertical.get("basis")
    units = vertical.get("altunits")
    if not isinstance(crs, str) or crs != "EPSG:4269":
        raise TerrainFetchError("horizontal CRS is not established")
    if isinstance(nodata, bool) or not isinstance(nodata, (int, float)):
        raise TerrainFetchError("NoData value is not established")
    if (
        not isinstance(datum, str)
        or datum != "North American Vertical Datum of 1988"
        or not isinstance(basis, str)
        or basis
        != "publisher FGDC metadata beside the tile, section spref/vertdef/altsys"
    ):
        raise TerrainFetchError("vertical datum is not established")
    if not isinstance(units, str) or units.strip().lower() not in _METRE_UNIT_NAMES:
        raise TerrainFetchError("vertical units are not established as metres")
    return {
        "horizontal_crs": crs,
        "vertical_datum": datum,
        "vertical_datum_basis": "publisher_fgdc_metadata",
        "units": "m",
        "nodata": float(nodata),
    }


def dem_tile_product_record(row: dict[str, Any]) -> dict[str, Any]:
    """Return the TNM products API record a manifest row is tied to, or refuse.

    The pinned file comes from the ``current`` staged path; the TNM products
    API lists the same tile under ``historical/`` with its publication date.
    The tie is the S3 ETag and byte count. The row's pinned listing evidence
    (``server.etag``, ``server.size_bytes``) must agree with both HTTP HEAD
    records and with the row's size, so the helper cannot certify an object
    other than the pinned one. Equal multipart ETags are not a SHA-256 of
    the historical object; the result says so in ``match_basis``.

    Accepted domain, refused with :class:`TerrainFetchError` otherwise:

    - ``row``, ``row["server"]``, ``tnm_product`` and its ``object_match``
      are ``dict`` objects.
    - The five byte counts (row, listing, product, current HEAD, historical
      HEAD) are built-in ``int`` (``type(x) is int``, as in
      :func:`verify_dem_tile`), positive and equal. Booleans, NumPy scalars
      (``np.timedelta64`` included), floats, NaN, None, masked entries,
      complex, date, time and text values are refused.
    - ``source_id`` is ``str`` with no whitespace, as nonblank as
      :func:`_validate_product` requires of ``sourceId``.
    - ``server.etag`` is an S3 ETag as listed, unquoted: 32 lowercase hex
      digits and an optional positive ASCII part count after a dash.
      An absent count means one part. The maximum is 10,000 parts,
      each up to 5 GiB. All but the last require at least 5 MiB each.
      Each HEAD ETag must equal it inside one pair of HTTP quotes (RFC 9110
      section 8.8.3 ``entity-tag``). Weak (``W/``) validators are refused.
    - ``title``, ``publication_date``, ``download_url`` and ``meta_url`` may
      be absent (returned as None). If present each is nonblank ``str``.
      ``publication_date`` is a calendar ``YYYY-MM-DD`` date. ``download_url``
      passes :func:`_validate_product` for the staged catalog root and must
      match the historical HEAD URL for the pinned tile. ``meta_url`` is an
      HTTPS URL without whitespace or user information.
      Its host must be a nonempty RFC 3986 registered name, IPv4 address
      or bracketed IP literal. An explicit port must be decimal (0–65535).
      The path, query and fragment must use RFC 3986 characters for each
      component. Each percent escape requires two ASCII hex digits.
      Valid URLs are returned unchanged.
    """
    if not isinstance(row, dict):
        raise TerrainFetchError("manifest row is not a mapping")
    product = row.get("tnm_product")
    if not isinstance(product, dict):
        raise TerrainFetchError("TNM product record is not established")
    match = product.get("object_match")
    server = row.get("server")
    if not isinstance(match, dict):
        raise TerrainFetchError("object match evidence is not established")
    if not isinstance(server, dict):
        raise TerrainFetchError("pinned server evidence is not established")
    source_id = product.get("source_id")
    if (
        not isinstance(source_id, str)
        or not source_id.strip()
        or any(char.isspace() for char in source_id)
    ):
        raise TerrainFetchError("TNM product id is not established")
    size = row.get("size_bytes")
    if type(size) is not int or size <= 0:
        raise TerrainFetchError("manifest size is not established")
    for name, value in (
        ("pinned server", server.get("size_bytes")),
        ("TNM product", product.get("size_bytes")),
        ("current object", match.get("current_size_bytes")),
        ("historical object", match.get("historical_size_bytes")),
    ):
        if type(value) is not int or value != size:
            raise TerrainFetchError(f"{name} size does not match the row")
    etag = server.get("etag")
    tag = _S3_ETAG.fullmatch(etag) if isinstance(etag, str) else None
    if tag is None:
        raise TerrainFetchError("pinned server ETag is not established")
    parts = int(tag.group(1) or 1)
    if (
        parts > _S3_MAX_PARTS
        or size < (parts - 1) * _S3_MIN_PART_BYTES
        or size > parts * _S3_MAX_PART_BYTES
    ):
        raise TerrainFetchError("impossible multipart count for the pinned tile")
    for side in ("current", "historical"):
        head = match.get(f"{side}_etag")
        if not isinstance(head, str) or head != f'"{etag}"':
            raise TerrainFetchError(
                f"{side} object ETag does not match the pinned tile"
            )

    fields = {}
    for key in ("title", "publication_date", "download_url", "meta_url"):
        value = product.get(key) if key in product else None
        if key in product and (not isinstance(value, str) or not value.strip()):
            raise TerrainFetchError(f"TNM product {key} is not text")
        fields[key] = value
    published = fields["publication_date"]
    if published is not None:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", published):
                raise ValueError(published)
            datetime.strptime(published, "%Y-%m-%d")
        except ValueError as exc:
            raise TerrainFetchError("TNM publication date is not YYYY-MM-DD") from exc
    root = load_terrain_sources()[_SOURCE_ID]["endpoints"]["staged_download_root"]
    historical = match.get("historical_url")
    tile = row.get("tile")
    if not isinstance(tile, str) or not re.fullmatch(r"[ns]\d{2}[ew]\d{3}", tile):
        raise TerrainFetchError("pinned tile identifier is not established")
    prefix = f"{root}historical/{tile}/USGS_13_{tile}_"
    if not isinstance(historical, str) or not re.fullmatch(
        re.escape(prefix) + r"[0-9]{8}\.tif", historical
    ):
        raise TerrainFetchError("historical HEAD URL does not identify the pinned tile")
    if fields["download_url"] is not None:
        try:
            _validate_product(
                {
                    "sourceId": source_id,
                    "format": "GeoTIFF",
                    "sizeInBytes": size,
                    "downloadURL": fields["download_url"],
                },
                root,
            )
        except ValueError as exc:
            raise TerrainFetchError("TNM download URL is not a staged TIFF") from exc
        if fields["download_url"] != historical:
            raise TerrainFetchError(
                "TNM download URL does not match the historical HEAD"
            )
    meta_url = fields["meta_url"]
    if meta_url is not None:
        try:
            parsed = urlsplit(meta_url)
            _ = parsed.port  # urlsplit validates the port only on access.
            if (
                parsed.scheme != "https"
                or not _METADATA_AUTHORITY.fullmatch(parsed.netloc)
                or not _METADATA_PATH.fullmatch(parsed.path)
                or not _METADATA_QUERY_OR_FRAGMENT.fullmatch(parsed.query)
                or not _METADATA_QUERY_OR_FRAGMENT.fullmatch(parsed.fragment)
                or any(char.isspace() or ord(char) < ord(" ") for char in meta_url)
            ):
                raise ValueError
        except ValueError as exc:
            raise TerrainFetchError("TNM metadata URL is not an https URL") from exc
    return {
        "source_id": source_id,
        **fields,
        "size_bytes": size,
        "current_matches_product": True,
        "match_basis": "s3_etag_and_size",
    }


def verify_dem_tile(path: Path, row: dict[str, Any]) -> None:
    """Fail closed unless the local file has the row's byte count and SHA-256."""
    size = row.get("size_bytes")
    digest = row.get("sha256")
    if type(size) is not int or size <= 0:
        raise TerrainFetchError("manifest size is not established")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or digest.strip("0123456789abcdef")
    ):
        raise TerrainFetchError("invalid manifest SHA-256")
    target = Path(path)
    if not target.is_file() or target.stat().st_size != size:
        raise TerrainFetchError("file size does not match manifest")
    hasher = sha256()
    with target.open("rb") as stream:
        for chunk in iter(lambda: stream.read(shutil.COPY_BUFSIZE), b""):
            hasher.update(chunk)
    if hasher.hexdigest() != digest:
        raise TerrainFetchError("file SHA-256 does not match manifest")
