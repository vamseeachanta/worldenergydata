"""NSTA production downloader with local cache and year/field parameters.

Data source: official UKCS Transition ArcGIS PPRS production points service
  https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/arcgis/rest/services/UKCS_hydrocarbon_field_production_reports_PPRS_points_(WGS84)/FeatureServer/0

The NSTA Hub CSV download redirects to this FeatureServer export. The default
uses the pageable FeatureServer query endpoint and caches rows as CSV locally.
"""

import io
import json
import logging
from pathlib import Path
from typing import Optional

import pandas as pd

try:
    import requests
except ImportError:
    requests = None

logger = logging.getLogger(__name__)

_CHUNK_BYTES = 64 * 1024


class DownloadBudgetExceeded(RuntimeError):
    """The download would read more bytes than the caller allowed (#1164)."""


def _read_capped(response, remaining: int) -> bytes:
    """Read at most ``remaining`` bytes of a streamed reply, else raise.

    One byte past the budget is enough to know the reply is too large, so the
    rest of the body is never read. Chunks are no larger than ``remaining + 1``
    bytes, so a small budget never pulls a full 64 KiB chunk.
    """
    body = bytearray()
    chunk_size = max(1, min(_CHUNK_BYTES, remaining + 1))
    try:
        for chunk in response.iter_content(chunk_size=chunk_size):
            body.extend(chunk)
            if len(body) > remaining:
                raise DownloadBudgetExceeded(
                    f"NSTA reply exceeds the remaining download budget of "
                    f"{remaining} bytes"
                )
    finally:
        response.close()
    return bytes(body)


DEFAULT_BASE_URL = (
    "https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/arcgis/rest/services/"
    "UKCS_hydrocarbon_field_production_reports_PPRS_points_(WGS84)/"
    "FeatureServer/0/query"
)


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
        max_bytes: int | None = None,
    ) -> pd.DataFrame:
        """Download NSTA production data for a given year/dataset.

        ``max_bytes`` caps the total reply bytes over all pages. Each request
        may read only what is left of it; once it is spent no further request
        starts, and a reply that would exceed it raises
        ``DownloadBudgetExceeded`` without writing the cache. ``None`` keeps
        the earlier unbounded behaviour.
        """
        if max_bytes is not None and (
            isinstance(max_bytes, bool) or not isinstance(max_bytes, int)
        ):
            raise TypeError("max_bytes must be an integer number of bytes")
        if max_bytes is not None and max_bytes < 0:
            raise ValueError("max_bytes must not be negative")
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
                max_bytes=max_bytes,
            )

        if max_bytes is None:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            content = response.content
        else:
            if max_bytes == 0:
                raise DownloadBudgetExceeded("NSTA download budget is 0 bytes")
            response = requests.get(url, timeout=60, stream=True)
            response.raise_for_status()
            content = _read_capped(response, max_bytes)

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
        max_bytes: int | None = None,
    ) -> pd.DataFrame:
        rows = []
        offset = 0
        spent = 0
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
            if max_bytes is None:
                response = requests.get(url, params=params, timeout=60)
                response.raise_for_status()
                payload = response.json()
            else:
                # remaining = max_bytes - bytes of the earlier pages; none left
                # means no further request may start.
                left = max_bytes - spent
                if left <= 0:
                    raise DownloadBudgetExceeded(
                        f"NSTA download budget of {max_bytes} bytes is spent "
                        f"after {len(rows)} rows; the year is incomplete"
                    )
                response = requests.get(url, params=params, timeout=60, stream=True)
                response.raise_for_status()
                body = _read_capped(response, left)
                spent += len(body)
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


def _is_arcgis_query_url(url: str) -> bool:
    return "/query" in url and "arcgis/rest/services" in url
