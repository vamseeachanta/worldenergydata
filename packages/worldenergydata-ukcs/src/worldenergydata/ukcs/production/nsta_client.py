"""NSTA production downloader with local cache and year/field parameters.

Data source: official UKCS Transition ArcGIS PPRS production points service
  https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/arcgis/rest/services/UKCS_hydrocarbon_field_production_reports_PPRS_points_(WGS84)/FeatureServer/0

The NSTA Hub CSV download redirects to this FeatureServer export. The default
uses the pageable FeatureServer query endpoint and caches rows as CSV locally.
"""

import codecs
import io
import json
import logging
import operator
from collections.abc import Callable
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

try:
    import requests
except ImportError:
    requests = None

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = (
    "https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/arcgis/rest/services/"
    "UKCS_hydrocarbon_field_production_reports_PPRS_points_(WGS84)/"
    "FeatureServer/0/query"
)


class NSTADownloadBudgetExceeded(RuntimeError):
    """A download would read more bytes than the caller allowed (#1164)."""


class NSTAClient:
    """Download and cache NSTA field-production CSVs by year and dataset type."""

    def __init__(
        self,
        cache_dir: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
    ):
        if cache_dir is None:
            cache_dir = str(Path(__file__).resolve().parents[1] / "data")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url

    def _cache_key(self, year: int, dataset: str = "monthly") -> str:
        return f"nsta_production_{year}_{dataset}.csv"

    def is_cached(self, year: int, dataset: str = "monthly") -> bool:
        return (self.cache_dir / self._cache_key(year, dataset)).exists()

    def load_cached(
        self,
        year: int,
        dataset: str = "monthly",
        encoding: str = "utf-8",
    ) -> pd.DataFrame:
        path = self.cache_dir / self._cache_key(year, dataset)
        return pd.read_csv(path, encoding=encoding)

    def download(
        self,
        year: int,
        dataset: str = "monthly",
        force_refresh: bool = False,
        encoding: str = "utf-8",
        max_records: int | None = None,
        max_total_bytes: int | None = None,
        *,
        get_json: Callable[[str, dict], dict] | None = None,
    ) -> pd.DataFrame:
        """Download NSTA production data for a given year/dataset.

        For uncapped ArcGIS queries, get_json can supply a conditional HTTP
        transport. Byte-limited reads always use the bounded downloader.

        Inputs: ``year`` a Python or NumPy integer >= 1; ``dataset`` non-blank
        text; ``encoding`` a known codec name; ``force_refresh`` a Python or NumPy
        boolean; ``max_records`` and ``max_total_bytes`` Python or NumPy
        integers >= 0, or None for no cap. Booleans where a number is
        expected, floats (NaN too), text, bytes, complex, dates, timedeltas
        and masked values are refused before any request.

        ``max_total_bytes`` caps the decoded reply bytes of this call: each
        request reads only what earlier pages left, no request starts once
        nothing is left, and an over-budget reply raises
        :class:`NSTADownloadBudgetExceeded` and writes no cache file. A cache
        hit costs nothing. The access terms are not checked here.
        """
        year = _count(year, "year")
        if year < 1:
            raise ValueError("year must be >= 1")
        for name, text in (("dataset", dataset), ("encoding", encoding)):
            if not isinstance(text, str) or not text.strip():
                raise TypeError(f"{name} must be non-blank text")
        try:
            codecs.lookup(encoding)
        except LookupError:
            raise ValueError(f"encoding {encoding!r} is unknown") from None
        if not isinstance(force_refresh, (bool, np.bool_)):
            raise TypeError("force_refresh must be a boolean")
        if max_records is not None:
            max_records = _count(max_records, "max_records")
        if max_total_bytes is not None:
            max_total_bytes = _count(max_total_bytes, "max_total_bytes")
        if not force_refresh and self.is_cached(year, dataset):
            logger.info("Using cached NSTA data for %d (%s)", year, dataset)
            return self.load_cached(year, dataset, encoding=encoding)

        if requests is None:
            raise RuntimeError(
                "requests library required for downloads — "
                "install with: pip install requests"
            )

        url = self._build_url(year, dataset)
        logger.info("Downloading NSTA data from %s", url)

        if _is_arcgis_query_url(url):
            return self._download_arcgis_query(
                url=url,
                year=year,
                dataset=dataset,
                max_records=max_records,
                max_total_bytes=max_total_bytes,
                get_json=get_json,
            )

        if max_total_bytes is None:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            content = response.content
        else:
            content = _read_capped(url, max_total_bytes)

        cache_path = self.cache_dir / self._cache_key(year, dataset)
        cache_path.write_bytes(content)

        return pd.read_csv(io.BytesIO(content), encoding=encoding)

    def _build_url(self, year: int, dataset: str) -> str:
        return self.base_url.format(year=year, dataset=dataset)

    def _download_arcgis_query(
        self,
        url: str,
        year: int,
        dataset: str,
        max_records: int | None,
        max_total_bytes: int | None = None,
        get_json: Callable[[str, dict], dict] | None = None,
    ) -> pd.DataFrame:
        rows = []
        bytes_read = 0
        offset = 0
        page_size = min(max_records or 2000, 2000)
        while True:
            remaining = None if max_records is None else max_records - len(rows)
            if remaining is not None and remaining <= 0:
                break
            record_count = page_size if remaining is None else min(page_size, remaining)
            params = {
                "where": f"PERIODYR = '{year}'",
                "outFields": "*",
                "returnGeometry": "false",
                "resultOffset": offset,
                "resultRecordCount": record_count,
                "f": "json",
            }
            if get_json is not None and max_total_bytes is None:
                payload = get_json(url, params)
            elif max_total_bytes is None:
                response = requests.get(url, params=params, timeout=60)
                response.raise_for_status()
                payload = response.json()
            else:
                body = _read_capped(url, max_total_bytes - bytes_read, params)
                bytes_read += len(body)
                payload = json.loads(body)
            # ArcGIS reports a failed query inside an HTTP 200 reply.
            if "error" in payload or not isinstance(payload.get("features"), list):
                raise RuntimeError(
                    f"NSTA query for {year} failed: "
                    f"{payload.get('error', 'the reply has no feature list')}"
                )
            features = payload["features"]
            page_rows = [
                feature["attributes"]
                for feature in features
                if isinstance(feature, dict)
                and isinstance(feature.get("attributes"), dict)
            ]
            rows.extend(page_rows)
            if not payload.get("exceededTransferLimit") or not features:
                break
            # ArcGIS REST API, Query (Feature Service/Layer), resultOffset and
            # resultRecordCount (online reference, accessed 2026-10-19):
            # https://developers.arcgis.com/rest/services-reference/enterprise/query-feature-service-layer/
            # The requested count is an upper bound; advance by raw features.
            offset += len(features)
        df = pd.DataFrame(rows)
        cache_path = self.cache_dir / self._cache_key(year, dataset)
        df.to_csv(cache_path, index=False)
        return df


def _count(value, name: str) -> int:
    """Return ``value`` as an ``int`` >= 0; refuse booleans and non-integers."""
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{name} must be an integer, got bool")
    try:
        count = operator.index(value)
    except TypeError:
        raise TypeError(
            f"{name} must be an integer, got {type(value).__name__}"
        ) from None
    if count < 0:
        raise ValueError(f"{name} must not be negative")
    return count


def _read_capped(url: str, remaining: int, params: dict | None = None) -> bytes:
    """Stream one reply, reading at most one byte past ``remaining``."""
    if remaining <= 0:
        raise NSTADownloadBudgetExceeded(f"NSTA byte budget is spent before {url}")
    response = requests.get(url, params=params, timeout=60, stream=True)
    body = bytearray()
    try:
        response.raise_for_status()
        for chunk in response.iter_content(chunk_size=min(65536, remaining + 1)):
            body += chunk
            if len(body) > remaining:
                raise NSTADownloadBudgetExceeded(
                    f"{url} exceeds the remaining NSTA byte budget of {remaining}"
                )
    finally:
        response.close()
    return bytes(body)


def _is_arcgis_query_url(url: str) -> bool:
    return "/query" in url and "arcgis/rest/services" in url
