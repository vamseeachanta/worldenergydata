"""Official CORES workbook discovery and download support (#806)."""

from __future__ import annotations

import hashlib
import json
import operator
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import numpy as np

STATISTICS_PAGE_URL = "https://www.cores.es/en/estadisticas"
# Largest single read of a capped workbook body, in bytes.
_READ_CHUNK = 65536


@dataclass(frozen=True)
class CoresWorkbook:
    """Official CORES workbook contract."""

    product: str
    dataset_name: str
    source_url: str
    filename: str
    source_unit: str
    normalized_column: str


DEFAULT_WORKBOOKS = {
    "oil": CoresWorkbook(
        product="oil",
        dataset_name="CORES Indigenous Crude Oil Production",
        source_url=(
            "https://www.cores.es/sites/default/files/archivos/estadisticas/"
            "crude-oil-production.xlsx"
        ),
        filename="crude-oil-production.xlsx",
        source_unit="tonnes",
        normalized_column="oil_bbl",
    ),
    "gas": CoresWorkbook(
        product="gas",
        dataset_name="CORES Indigenous Natural Gas Production",
        source_url=(
            "https://www.cores.es/sites/default/files/archivos/estadisticas/"
            "gas-production.xlsx"
        ),
        filename="gas-production.xlsx",
        source_unit="GWh",
        normalized_column="gas_mcf",
    ),
}


@dataclass(frozen=True)
class CoresHttpResponse:
    """HTTP response value object used by the injectable downloader boundary."""

    content: bytes
    headers: Mapping[str, str]
    status: int = 200


class CoresSourceError(RuntimeError):
    """Raised when CORES source discovery or download fails closed."""


class CoresDownloadBudgetExceeded(CoresSourceError):
    """A workbook download would read more bytes than the caller allowed (#1164)."""


class CoresWorkbookSource:
    """Discovers and downloads the official CORES production workbooks."""

    def __init__(
        self,
        *,
        cache_root: Path,
        http_get: Callable[..., CoresHttpResponse] | None = None,
        clock: Callable[[], str] | None = None,
    ):
        self.cache_root = Path(cache_root)
        self.raw_dir = self.cache_root / "raw"
        self.metadata_dir = self.cache_root / "metadata"
        self.metadata_path = self.metadata_dir / "cores_refresh_metadata.json"
        self._http_get = http_get or _urlopen_get
        self._clock = clock or utc_now_iso

    def discover(self, *, page_html: str | None = None) -> dict[str, CoresWorkbook]:
        html = page_html if page_html is not None else self._fetch_statistics_page()
        hrefs = _extract_hrefs(html)
        inventory = {}
        for product, workbook in DEFAULT_WORKBOOKS.items():
            source_url = _find_workbook_url(hrefs, workbook.filename)
            if source_url is None:
                raise CoresSourceError(
                    "CORES statistics page missing workbook link for "
                    f"{product}: {workbook.filename}"
                )
            inventory[product] = replace(workbook, source_url=source_url)
        return inventory

    def download_all(
        self,
        *,
        force_refresh: bool = False,
        validate_links: bool = True,
        max_bytes: int | None = None,
    ) -> dict[str, Path]:
        """Download or reuse both workbooks.

        ``max_bytes`` caps the workbook bytes read over the whole refresh: a
        Python or NumPy integer >= 0, or None for no cap. Each download may
        read only what is left; once nothing is left no request starts.
        Cached workbooks and the statistics page cost nothing.
        """
        budget = _check_inputs(force_refresh, validate_links, max_bytes)
        workbooks = self.discover() if validate_links else DEFAULT_WORKBOOKS
        paths = {}
        entries = {}
        for product, workbook in workbooks.items():
            path, entry, used = self._download_or_reuse(
                workbook, force_refresh, budget
            )
            budget = None if budget is None else budget - used
            paths[product] = path
            entries[product] = entry
        self._write_metadata(entries)
        return paths

    def download(
        self,
        product: str,
        *,
        force_refresh: bool = False,
        validate_links: bool = True,
        max_bytes: int | None = None,
    ) -> Path:
        """Download or reuse one workbook; ``product`` is "oil" or "gas".

        ``max_bytes`` follows :meth:`download_all`.
        """
        budget = _check_inputs(force_refresh, validate_links, max_bytes)
        if not isinstance(product, str) or product not in DEFAULT_WORKBOOKS:
            raise CoresSourceError(f"unknown CORES product: {product!r}")
        workbook = (
            self.discover()[product] if validate_links else DEFAULT_WORKBOOKS[product]
        )
        path, entry, _ = self._download_or_reuse(workbook, force_refresh, budget)
        metadata = self.metadata()
        entries = dict(metadata.get("workbooks", {}))
        entries[product] = entry
        self._write_metadata(entries)
        return path

    def metadata(self) -> dict[str, Any]:
        if not self.metadata_path.exists():
            return {}
        with self.metadata_path.open(encoding="utf-8") as fh:
            return json.load(fh)

    def _fetch_statistics_page(self) -> str:
        response = self._http_get(STATISTICS_PAGE_URL, method="GET")
        if response.status >= 400:
            raise CoresSourceError(
                f"CORES statistics page returned HTTP {response.status}"
            )
        return response.content.decode("utf-8", errors="replace")

    def _download_or_reuse(
        self,
        workbook: CoresWorkbook,
        force_refresh: bool,
        budget: int | None,
    ) -> tuple[Path, dict[str, Any], int]:
        """Return the path, its metadata and the network bytes read."""
        path = self.raw_dir / workbook.filename
        if path.exists() and not force_refresh:
            return path, self._cached_metadata(workbook, path), 0
        if budget is None:
            response = self._http_get(workbook.source_url, method="GET")
        elif budget <= 0:
            raise CoresDownloadBudgetExceeded(
                f"CORES download budget is spent before {workbook.filename}"
            )
        else:
            response = self._http_get(
                workbook.source_url, method="GET", max_bytes=budget
            )
            # A getter may ignore the cap; never keep bytes past it.
            _check_cap(workbook.filename, len(response.content), budget)
        _validate_workbook_response(workbook, response)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, response.content)
        metadata = self._response_metadata(workbook, path, response)
        return path, metadata, len(response.content)

    def _cached_metadata(
        self,
        workbook: CoresWorkbook,
        path: Path,
    ) -> dict[str, Any]:
        entry = self.metadata().get("workbooks", {}).get(workbook.product, {})
        if entry:
            return {**entry, "cache_reused": True}
        entry = _workbook_metadata(
            workbook=workbook,
            path=path,
            cache_root=self.cache_root,
            content=path.read_bytes(),
            headers={},
            status=None,
        )
        return {**entry, "acquired_at_utc": None, "cache_reused": True}

    def _response_metadata(
        self,
        workbook: CoresWorkbook,
        path: Path,
        response: CoresHttpResponse,
    ) -> dict[str, Any]:
        entry = _workbook_metadata(
            workbook=workbook,
            path=path,
            cache_root=self.cache_root,
            content=response.content,
            headers=response.headers,
            status=response.status,
        )
        return {**entry, "acquired_at_utc": self._clock(), "cache_reused": False}

    def _write_metadata(self, workbook_entries: Mapping[str, Any]) -> None:
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        # Issue 1293 SF4: a complete source is only as fresh as its oldest
        # acquisition. A check of cached paths is not a workbook download.
        acquired = [
            workbook_entries.get(product, {}).get("acquired_at_utc")
            for product in DEFAULT_WORKBOOKS
        ]
        refreshed = (
            min(_utc_instant(value) for value in acquired)
            .isoformat()
            .replace("+00:00", "Z")
            if all(acquired)
            else None
        )
        updated_dates = [
            _source_updated_date(workbook_entries.get(product, {}))
            for product in DEFAULT_WORKBOOKS
        ]
        metadata = {
            "statistics_page": STATISTICS_PAGE_URL,
            "refreshed_at_utc": refreshed,
            "checked_at_utc": self._clock(),
            "source_updated_date": min(updated_dates) if all(updated_dates) else None,
            "workbooks": workbook_entries,
        }
        self.metadata_path.write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def _check_inputs(force_refresh, validate_links, max_bytes) -> int | None:
    """Refuse non-boolean flags and return the byte budget as ``int`` or None.

    ``operator.index`` accepts Python and NumPy integers and refuses floats
    (NaN too), text, bytes, complex, datetime, timedelta and masked values.
    """
    for name, flag in (
        ("force_refresh", force_refresh),
        ("validate_links", validate_links),
    ):
        if not isinstance(flag, (bool, np.bool_)):
            raise TypeError(f"{name} must be a boolean, got {type(flag).__name__}")
    if max_bytes is None:
        return None
    if isinstance(max_bytes, (bool, np.bool_)):
        raise TypeError("max_bytes must be an integer, got bool")
    if isinstance(max_bytes, np.ndarray):
        # operator.index takes a 0-d array, masked or not, as its data value.
        raise TypeError(
            f"max_bytes must be an integer, got {type(max_bytes).__name__}"
        )
    try:
        budget = operator.index(max_bytes)
    except TypeError:
        raise TypeError(
            f"max_bytes must be an integer, got {type(max_bytes).__name__}"
        ) from None
    if budget < 0:
        raise ValueError("max_bytes must not be negative")
    return budget


def _check_cap(filename: str, size: int, budget: int) -> None:
    if size > budget:
        raise CoresDownloadBudgetExceeded(
            f"{filename} exceeds the remaining download budget of {budget} bytes"
        )


def _utc_instant(value: str) -> datetime:
    """Treat legacy naive acquisitions as UTC before comparing instants."""
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(timezone.utc)


def _source_updated_date(workbook_metadata: Mapping[str, Any]) -> str | None:
    """Read a publisher date independently of download/check timestamps."""
    last_modified = workbook_metadata.get("last_modified")
    fallback = workbook_metadata.get("source_updated_date")
    if last_modified:
        try:
            return parsedate_to_datetime(str(last_modified)).date().isoformat()
        except (TypeError, ValueError):
            warnings.warn(
                "invalid CORES Last-Modified date; source date is unverified",
                RuntimeWarning,
                stacklevel=2,
            )
    return None if fallback is None else str(fallback)


class _HrefParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.hrefs.append(urljoin(STATISTICS_PAGE_URL, value))


def _extract_hrefs(html: str) -> list[str]:
    parser = _HrefParser()
    parser.feed(html)
    return parser.hrefs


def _find_workbook_url(hrefs: list[str], filename: str) -> str | None:
    for href in hrefs:
        if href.split("?", 1)[0].endswith(filename):
            return href
    return None


def _validate_workbook_response(
    workbook: CoresWorkbook,
    response: CoresHttpResponse,
) -> None:
    if response.status >= 400:
        raise CoresSourceError(f"{workbook.filename} returned HTTP {response.status}")
    if not response.content:
        raise CoresSourceError(f"{workbook.filename} download was empty")
    # Bounded HTTP reads can return EOF before the advertised length.
    length = _header(response.headers, "content-length").strip()
    if length and (not length.isdecimal() or int(length) != len(response.content)):
        raise CoresSourceError(
            f"{workbook.filename} Content-Length {length!r} does not match "
            f"{len(response.content)} bytes received"
        )
    content_type = _header(response.headers, "content-type").lower()
    valid_type = any(
        token in content_type for token in ("spreadsheet", "excel", "octet-stream")
    )
    if content_type and not valid_type:
        raise CoresSourceError(
            f"{workbook.filename} returned non-Excel content type: {content_type}"
        )


def _workbook_metadata(
    *,
    workbook: CoresWorkbook,
    path: Path,
    cache_root: Path,
    content: bytes,
    headers: Mapping[str, str],
    status: int | None,
) -> dict[str, Any]:
    return {
        "byte_count": len(content),
        "content_type": _header(headers, "content-type") or None,
        "dataset_name": workbook.dataset_name,
        "filename": workbook.filename,
        "last_modified": _header(headers, "last-modified") or None,
        "normalized_column": workbook.normalized_column,
        "raw_path": path.relative_to(cache_root).as_posix(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "source_unit": workbook.source_unit,
        "source_url": workbook.source_url,
        "status_code": status,
    }


def _header(headers: Mapping[str, str], name: str) -> str:
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return str(value)
    return ""


def _atomic_write(path: Path, content: bytes) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_bytes(content)
    tmp_path.replace(path)


def _urlopen_get(
    url: str, *, method: str = "GET", max_bytes: int | None = None
) -> CoresHttpResponse:
    """GET ``url``; with ``max_bytes`` read at most one byte past the cap.

    Accepted inputs: ``url`` and ``method`` are text; ``max_bytes`` is None or
    a Python or NumPy integer >= 0, checked by ``_check_inputs``. The body is
    read in chunks of at most ``_READ_CHUNK`` bytes: a reply without
    Content-Length makes ``read(n)`` allocate ``n`` bytes up front, so one
    ``read(max_bytes + 1)`` with ``max_bytes=sys.maxsize`` would fail.
    """
    for name, text in (("url", url), ("method", method)):
        if not isinstance(text, str):
            raise TypeError(f"{name} must be text, got {type(text).__name__}")
    max_bytes = _check_inputs(False, False, max_bytes)
    request = Request(url, method=method, headers={"User-Agent": "worldenergydata"})
    with urlopen(request, timeout=60) as response:
        if max_bytes is None:
            content = response.read()
        else:
            buffer = bytearray()
            while len(buffer) <= max_bytes:
                chunk = response.read(min(_READ_CHUNK, max_bytes + 1 - len(buffer)))
                if not chunk:
                    break
                buffer += chunk
            content = bytes(buffer)
            _check_cap(url, len(content), max_bytes)
        return CoresHttpResponse(
            content=content,
            headers=dict(response.headers.items()),
            status=getattr(response, "status", 200),
        )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
