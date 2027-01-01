"""NOAA CRM volume discovery and bounded OPeNDAP request planning.

Only ``fetch_crm_subset`` touches the network, and only when called. Catalog
XML and dimension lengths must be supplied from inspected source metadata; no spatial resolution,
vertical datum, depth sign, or engineering suitability is inferred.

Sources (accessed 2026-10-19):
* NOAA NCEI, U.S. Coastal Relief Model catalog (citation: September 2010):
  https://www.ngdc.noaa.gov/thredds/catalog/crm/catalog.xml
* OPeNDAP User Guide, section 4.4.2, Constraints (undated online edition):
  https://opendap.github.io/documentation/UserGuideComprehensive.html
* NOAA THREDDS ASCII reply for crm_vol3 z[0:1:1][0:1:1] (accessed 2026-12-25;
  recorded in tests/fixtures/coastal_relief):
  https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.ascii?z%5B0:1:1%5D%5B0:1:1%5D
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, unquote
from xml.parsers import expat

import requests

from .terrain import TerrainFetchError, load_terrain_sources

# Namespace, volume naming and urlPath pattern: NOAA catalog cited above.
_NAMESPACE = "http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0"
_VOLUME_NAME = re.compile(r"crm_vol[1-9][0-9]*\.nc")


@dataclass(frozen=True)
class CrmVolume:
    """An advertised numbered volume, with catalog-configured access URLs."""

    name: str
    http_url: str
    opendap_url: str


def _catalog_datasets(catalog_xml: str | bytes) -> list[dict[str, str]]:
    """Collect dataset attributes without accepting DTDs or entity expansion."""
    parser = expat.ParserCreate(namespace_separator="}")
    root_name = None
    datasets = []

    def reject_dtd(*_args: object) -> None:
        raise ValueError("CRM catalog DTD and entity declarations are forbidden")

    def start_element(name: str, attributes: dict[str, str]) -> None:
        nonlocal root_name
        if root_name is None:
            root_name = name
        if name == f"{_NAMESPACE}}}dataset":
            datasets.append(attributes)

    # Reject at declaration time, before any internal/external entity can be
    # expanded. Expat handles encodings, so UTF-16 cannot evade a text filter.
    parser.StartDoctypeDeclHandler = reject_dtd
    parser.EntityDeclHandler = reject_dtd
    parser.StartElementHandler = start_element
    try:
        parser.Parse(catalog_xml, True)
    except expat.ExpatError as exc:
        raise ValueError("invalid CRM catalog XML") from exc
    if root_name != f"{_NAMESPACE}}}catalog":
        raise ValueError("expected a THREDDS catalog")
    return datasets


def discover_crm_volumes(
    catalog_xml: str | bytes, *, catalog_path: Path | None = None
) -> tuple[CrmVolume, ...]:
    """Read numbered CRM volumes from saved NOAA THREDDS XML.

    Endpoints come from the existing terrain source catalog. Only the numbered
    ``crm_vol*.nc`` family is supported; other products and catalog references
    are ignored. No remote service URL from the XML is followed. Inventory order
    is preserved, and malformed paths or duplicates are rejected.
    """
    datasets = _catalog_datasets(catalog_xml)
    source = load_terrain_sources(catalog_path)["noaa_ncei_coastal_relief"]
    if source["status"] != "verified":
        raise ValueError("CRM terrain source is not verified")
    endpoints = source["endpoints"]
    volumes = []
    seen = set()
    for dataset in datasets:
        name = dataset.get("name", "")
        if not _VOLUME_NAME.fullmatch(name):
            continue
        if dataset.get("urlPath") != f"crm/{name}":
            raise ValueError("unexpected CRM volume urlPath")
        volume = name.removesuffix(".nc")
        if volume in seen:
            raise ValueError("duplicate CRM volume")
        seen.add(volume)
        volumes.append(
            CrmVolume(
                volume,
                endpoints["http_file_template"].format(volume=volume),
                endpoints["opendap_template"].format(volume=volume),
            )
        )
    if not volumes:
        raise ValueError("catalog advertises no CRM volumes")
    return tuple(volumes)


@dataclass(frozen=True)
class IndexRange:
    """Zero-based inclusive DAP indices, bounded by an inspected axis length.

    DAP Guide section 4.4.2 uses [start:stride:stop], including stop if reached.
    Thus count = floor((stop - start) / stride) + 1. Zero and one below are
    index/count identities, not physical constants or acceptance limits.
    """

    start: int
    stop: int
    stride: int
    length: int

    def __post_init__(self) -> None:
        if any(
            isinstance(value, bool) or not isinstance(value, int)
            for value in (self.start, self.stop, self.stride, self.length)
        ):
            raise ValueError("indices, stride and length must be integers")
        if not (0 <= self.start <= self.stop < self.length) or self.stride <= 0:
            raise ValueError("index range outside axis or nonpositive stride")

    @property
    def count(self) -> int:
        """Number of selected cells, using DAP's inclusive stop semantics."""
        return (self.stop - self.start) // self.stride + 1

    def projection(self) -> str:
        """Return the DAP hyperslab expression for this axis."""
        return f"[{self.start}:{self.stride}:{self.stop}]"


def plan_crm_subset(
    volume: CrmVolume,
    rows: IndexRange,
    columns: IndexRange,
    *,
    grid_name: str,
    max_cells: int,
) -> str:
    """Plan an ASCII DAP request for an inspected two-dimensional grid.

    Inspect the volume's .dds and .das first. Supply the exact grid name,
    dimension order and lengths from those documents. For example, NOAA's
    crm_vol3.nc.dds (accessed 2026-10-19) declares z[y][x]:
    https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.dds

    The caller must set max_cells; this is an operational budget, not a source
    accuracy criterion. It bounds selected data cells, not response bytes or
    server memory. The returned URL is a plan, not a validated dataset or a
    downloaded netCDF file. ASCII DAP responses include coordinate maps.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", grid_name):
        raise ValueError("grid_name must be a simple DAP identifier")
    if isinstance(max_cells, bool) or not isinstance(max_cells, int) or max_cells <= 0:
        raise ValueError("max_cells must be a positive integer")
    if rows.count * columns.count > max_cells:
        raise ValueError("subset exceeds max_cells")
    projection = grid_name + rows.projection() + columns.projection()
    return volume.opendap_url + ".ascii?" + quote(projection, safe=":")


_SOURCE_ID = "noaa_ncei_coastal_relief"
# NOAA's THREDDS server opens its ASCII reply with the request's DDS
# ("Dataset {"): observed reply cited above, accessed 2026-12-25. This is a
# property of that server, not of DAP2: the OPeNDAP User Guide, section 4.3.1,
# says its ASCII response carries no DDS, so a server using that form is
# refused (fails closed). HTML error pages, DAP "Error {" documents and netCDF
# bytes do not start with this prefix either.
_DAP_ASCII_PREFIX = b"Dataset {"
_CHUNK_BYTES = 64 * 1024


@dataclass(frozen=True)
class CrmSubsetReceipt:
    """Where a fetched subset came from, when, and its size and SHA-256."""

    url: str
    path: Path
    size_bytes: int
    sha256: str
    retrieved_at: str

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready record; keeps the file name only, not a local path."""
        return {
            "source_id": _SOURCE_ID,
            "url": self.url,
            "filename": self.path.name,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "retrieved_at": self.retrieved_at,
        }


def _check_planned_url(url: str, catalog_path: Path | None) -> tuple[str, int, int]:
    source = load_terrain_sources(catalog_path)[_SOURCE_ID]
    if source["status"] != "verified":
        raise ValueError("CRM terrain source is not verified")
    prefix = source["endpoints"]["opendap_template"].split("{volume}")[0]
    if not url.startswith(prefix):
        raise ValueError("URL is not on the catalogued CRM OPeNDAP endpoint")
    volume, sep, query = url[len(prefix) :].partition(".nc.ascii?")
    if not sep or not query or not re.fullmatch(r"crm_vol[1-9][0-9]*", volume):
        raise ValueError("URL is not a planned CRM ASCII subset request")

    axis = r"\[([0-9]+):([0-9]+):([0-9]+)\]"
    match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)" + axis * 2, unquote(query))
    if not match:
        raise ValueError("expected a two-dimensional CRM projection")

    def count(start: str, stride: str, stop: str) -> int:
        return IndexRange(int(start), int(stop), int(stride), int(stop) + 1).count

    return match[1], count(*match.group(2, 3, 4)), count(*match.group(5, 6, 7))


def _validate_crm_grid(body: bytearray, grid: str, rows: int, columns: int) -> None:
    """Check the requested array and both coordinate maps in the NOAA reply."""

    def values(line: str, count: int) -> bool:
        cells = line.split(",")
        return len(cells) == count and all(math.isfinite(float(c)) for c in cells)

    try:
        header, data = re.split(r"(?m)^-{3,}\r?$", body.decode("ascii"), maxsplit=1)
        dims = re.search(
            rf"\b{grid}\[(\w+)\s*=\s*{rows}\]\[(\w+)\s*=\s*{columns}\];", header
        )
        lines = (line.strip() for line in data.splitlines() if line.strip())
        if not dims or next(lines) != f"{grid}.{grid}[{rows}][{columns}]":
            raise ValueError
        for i in range(rows):
            label, _, cells = next(lines).partition(",")
            if label != f"[{i}]" or not values(cells, columns):
                raise ValueError
        for name, size in zip(dims.groups(), (rows, columns)):
            if next(lines) != f"{grid}.{name}[{size}]" or not values(next(lines), size):
                raise ValueError
        if next(lines, None) is not None:
            raise ValueError
    except (StopIteration, ValueError):
        raise TerrainFetchError("incomplete or invalid CRM DAP ASCII grid") from None


def fetch_crm_subset(
    url: str,
    out_path: Path,
    *,
    max_bytes: int,
    timeout: float,
    session: requests.Session | None = None,
    catalog_path: Path | None = None,
    now: Callable[[], datetime] | None = None,
) -> CrmSubsetReceipt:
    """Fetch one planned ASCII subset to a new file and return its receipt.

    ``url`` must come from :func:`plan_crm_subset` for the catalogued OPeNDAP
    endpoint. ``max_bytes`` is a caller budget on the response body; the
    transfer stops and nothing is kept once it is exceeded. Redirects and
    non-200 replies are refused, an existing ``out_path`` is never replaced,
    and the body must start with ``Dataset {`` as NOAA's THREDDS ASCII
    reply does (not a general DAP2 rule; see ``_DAP_ASCII_PREFIX``). ``session`` is an
    injectable session so tests stay offline. The grid and coordinate maps
    must match the requested shape before any file is created.

    The receipt records URL, UTC retrieval time, byte count and SHA-256. It
    does not qualify datum, sign, units or engineering suitability.
    """
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")
    projection = _check_planned_url(url, catalog_path)
    out_path = Path(out_path)
    if out_path.exists():
        raise FileExistsError(f"refusing to replace {out_path.name}")

    http = session or requests
    retrieved = (now or (lambda: datetime.now(timezone.utc)))()
    response = http.get(url, stream=True, allow_redirects=False, timeout=timeout)
    try:
        if response.status_code != 200:
            raise TerrainFetchError(
                f"CRM subset request returned HTTP {response.status_code}"
            )
        body = bytearray()
        for chunk in response.iter_content(chunk_size=_CHUNK_BYTES):
            body.extend(chunk)
            if len(body) > max_bytes:
                raise TerrainFetchError("CRM subset response exceeds max_bytes")
    finally:
        response.close()
    if not body.startswith(_DAP_ASCII_PREFIX):
        raise TerrainFetchError("CRM subset response is not a DAP ASCII body")

    _validate_crm_grid(body, *projection)
    with open(out_path, "xb") as handle:
        handle.write(body)
    return CrmSubsetReceipt(
        url=url,
        path=out_path,
        size_bytes=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
        retrieved_at=retrieved.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
