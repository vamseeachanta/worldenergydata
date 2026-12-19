"""EIA API v2 client for weekly petroleum and natural gas feed ingestion.

API base: https://api.eia.gov/v2/
Auth: EIA_API_KEY environment variable (validated at startup).

Key weekly endpoints:
  petroleum/sum/snd/w/           — Weekly petroleum status (crude, stocks, imports)
  natural-gas/stor/sum/dcu/nus/w/ — Weekly natural gas storage

Response format: JSON with response.data array.
Pagination: offset + length query params.
"""

import logging
import os
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import requests

logger = logging.getLogger(__name__)

EIA_BASE_URL: str = "https://api.eia.gov/v2"

# Weekly petroleum endpoint path
PETROLEUM_WEEKLY_PATH: str = "petroleum/sum/snd/w"

# Weekly natural gas storage endpoint path
GAS_STORAGE_WEEKLY_PATH: str = "natural-gas/stor/sum/dcu/nus/w"

# Default page size for paginated requests
DEFAULT_PAGE_SIZE: int = 5000

# Upper bound on pages per request, so a missing total cannot loop forever
MAX_PAGES: int = 1000

# Extra attempts after a rate limit, a server error or a connection failure,
# and the wait before the first of them (doubled each time)
MAX_RETRIES: int = 2
RETRY_WAIT_SECONDS: float = 2.0


# ── Error classes ──────────────────────────────────────────────────────────────


class EIAFeedError(Exception):
    """Raised when EIA API requests fail or return unexpected status codes."""


class EIAKeyError(EIAFeedError):
    """Raised when EIA_API_KEY is not configured."""


# ── EIA Feed Client ────────────────────────────────────────────────────────────


class EIAFeedClient:
    """HTTP client for EIA API v2 weekly petroleum and natural gas endpoints.

    The API key is read from the EIA_API_KEY environment variable at
    construction time if not supplied explicitly. An EIAKeyError is raised
    immediately if neither source provides a key.

    Args:
        api_key: EIA API key. Falls back to EIA_API_KEY env var.
        base_url: Override the EIA API v2 base URL (useful for tests).
        timeout: HTTP request timeout in seconds.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = EIA_BASE_URL,
        timeout: int = 30,
    ) -> None:
        resolved_key = api_key or os.environ.get("EIA_API_KEY")
        if not resolved_key:
            raise EIAKeyError(
                "EIA_API_KEY not set. Export EIA_API_KEY=<your_key> or "
                "pass api_key= to EIAFeedClient()."
            )
        self.api_key: str = resolved_key
        self.base_url: str = base_url.rstrip("/")
        self.timeout: int = timeout

    # ── URL helpers ───────────────────────────────────────────────────────────

    def build_endpoint_url(self, path: str) -> str:
        """Construct an EIA API v2 URL for the given endpoint path.

        The API key is NOT embedded in the URL — it is passed as a query
        parameter at request time.

        Args:
            path: Endpoint path, e.g. 'petroleum/sum/snd/w'.

        Returns:
            Full HTTPS URL string.
        """
        clean_path = path.strip("/")
        return f"{self.base_url}/{clean_path}/data/"

    # ── Response parsing ──────────────────────────────────────────────────────

    def parse_response(self, raw: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract and normalise records from an EIA API v2 JSON response.

        Args:
            raw: Full JSON response dict from EIA API v2.

        Returns:
            List of record dicts. Each record preserves all original fields
            from the API response, with 'value' coerced to float (or None).

        Raises:
            EIAFeedError: If ``response.data`` is missing or is not a list. An
                explicit empty list is a valid answer.
        """
        response = raw.get("response") if isinstance(raw, dict) else None
        data_items = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data_items, list):
            raise EIAFeedError("EIA API response has no response.data list.")
        records: List[Dict[str, Any]] = []
        for item in data_items:
            record = dict(item)
            raw_value = record.get("value")
            if raw_value is None:
                record["value"] = None
            else:
                try:
                    record["value"] = float(raw_value)
                except (TypeError, ValueError):
                    record["value"] = None
            records.append(record)
        return records

    # ── Fetch helpers ─────────────────────────────────────────────────────────

    def _redact(self, text: object) -> str:
        """Remove the API key from text that may quote the request URL."""
        clean = str(text).replace(self.api_key, "REDACTED")
        return clean.replace(quote_plus(self.api_key), "REDACTED")

    def _request_page(self, url: str, params: Dict[str, Any]) -> requests.Response:
        """GET one page, retrying failures that can pass, and return a 200 response.

        Raises:
            EIAFeedError: On a non-200 status or a network failure. The message
                never carries the API key, and the original exception is not
                chained because its text quotes the full request URL.
        """
        message = ""
        for attempt in range(MAX_RETRIES + 1):
            if attempt:
                wait = RETRY_WAIT_SECONDS * 2 ** (attempt - 1)
                logger.warning("%s Retrying in %.0f s.", message, wait)
                time.sleep(wait)
            try:
                response = requests.get(url, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                message = f"EIA API request failed: {self._redact(exc)}"
                continue
            except requests.RequestException as exc:
                message = f"EIA API request failed: {self._redact(exc)}"
                break
            if response.status_code == 200:
                return response
            if response.status_code == 429:
                message = "EIA API rate limit exceeded. Retry after backoff."
                continue
            message = (
                f"EIA API returned status {response.status_code}: "
                f"{self._redact(response.text)[:200]}"
            )
            if response.status_code < 500:
                break
        raise EIAFeedError(message)

    def _get(
        self,
        path: str,
        extra_params: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Execute a paginated GET against an EIA v2 data endpoint.

        Fetches all pages using offset/length pagination, merging results.
        Weekly feed rows are ordered by (period, series) to break period ties.

        Args:
            path: Endpoint path (no leading/trailing slash needed).
            extra_params: Additional query params (e.g. start date filter).

        Returns:
            Flat list of all record dicts across all pages.

        Raises:
            EIAFeedError: On HTTP error status (non-200), a network failure, a
                body without a data list, or more than ``MAX_PAGES`` pages.
        """
        url = self.build_endpoint_url(path)
        params: Dict[str, Any] = {
            "api_key": self.api_key,
            "frequency": "weekly",
            "data[]": "value",
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            # EIA APIv2 docs, "Sort Results" (accessed 2026-10-19):
            # https://www.eia.gov/opendata/documentation.php#SortResults
            # Sort precedence is zero-based; series breaks weekly period ties.
            "sort[1][column]": "series",
            "sort[1][direction]": "asc",
            "length": DEFAULT_PAGE_SIZE,
            "offset": 0,
        }
        if extra_params:
            params.update(extra_params)

        all_records: List[Dict[str, Any]] = []
        offset = 0

        for _ in range(MAX_PAGES):
            params["offset"] = offset
            logger.debug("EIA GET %s offset=%d", url, offset)

            try:
                raw = self._request_page(url, params).json()
            except ValueError:
                raise EIAFeedError(
                    "EIA API returned a body that is not JSON."
                ) from None
            page_records = self.parse_response(raw)
            all_records.extend(page_records)

            # Same EIA documentation, length/offset section: total can be a
            # decimal string, and offset counts rows skipped, not page sizes.
            # Without a total, only an empty page shows that the rows ended.
            total = raw["response"].get("total")
            offset += len(page_records)
            if not page_records:
                if total is not None and offset < int(total):
                    logger.warning(
                        "EIA GET %s ended at %d of %s rows", url, offset, total
                    )
                break
            if total is not None and offset >= int(total):
                break
        else:
            raise EIAFeedError(f"EIA API did not finish within {MAX_PAGES} pages.")

        return all_records

    # ── Public feed methods ───────────────────────────────────────────────────

    def fetch_petroleum_weekly(
        self,
        start_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch weekly petroleum status report data.

        Covers crude production, stocks, imports, and refinery utilisation
        from the EIA Weekly Petroleum Status Report.

        Args:
            start_date: ISO date string 'YYYY-MM-DD' for incremental fetch.
                        If None, fetches all available history.

        Returns:
            List of record dicts with a '_feed' key set to 'petroleum_weekly'.
        """
        extra: Dict[str, Any] = {}
        if start_date:
            extra["start"] = start_date

        records = self._get(PETROLEUM_WEEKLY_PATH, extra_params=extra)
        for rec in records:
            rec["_feed"] = "petroleum_weekly"
        return records

    def fetch_gas_storage_weekly(
        self,
        start_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch weekly natural gas storage report data.

        Covers US working gas in underground storage (Lower 48 states).

        Args:
            start_date: ISO date string 'YYYY-MM-DD' for incremental fetch.
                        If None, fetches all available history.

        Returns:
            List of record dicts with a '_feed' key set to 'gas_storage_weekly'.
        """
        extra: Dict[str, Any] = {}
        if start_date:
            extra["start"] = start_date

        records = self._get(GAS_STORAGE_WEEKLY_PATH, extra_params=extra)
        for rec in records:
            rec["_feed"] = "gas_storage_weekly"
        return records
