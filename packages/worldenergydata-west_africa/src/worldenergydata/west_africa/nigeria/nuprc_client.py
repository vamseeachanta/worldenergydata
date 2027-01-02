"""
Nigeria NUPRC PDF downloader and blend table extractor.

NUPRC (Nigerian Upstream Petroleum Regulatory Commission) publishes
monthly crude oil and condensate production reports as PDFs at:
  https://www.nuprc.gov.ng/oil-production-status-report/

This module provides:
- PDF download with caching and retry
- pdfplumber-based table extraction for blend production tables
- Link scraping for available report URLs
"""

import calendar
import hashlib
import io
import logging
import math
import numbers
import operator
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlsplit

import numpy as np

try:
    import requests
    from requests.exceptions import RequestException
except ImportError:
    requests = None
    RequestException = Exception

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

logger = logging.getLogger(__name__)

NUPRC_BASE_URL = "https://www.nuprc.gov.ng"
NUPRC_PORTAL_PATH = "/oil-production-status-report/"

# Column keywords to identify blend production tables in PDFs
BLEND_TABLE_KEYWORDS = [
    "crude",
    "blend",
    "stream",
    "production",
    "thousand barrels",
]


class NuprcAPIError(Exception):
    """Raised when NUPRC PDF download or parsing fails."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class NuprcDownloadBudgetExceeded(NuprcAPIError):
    """A PDF download would read more bytes than the caller allowed (#1164)."""


def _is_bool(value: Any) -> bool:
    return isinstance(value, (bool, np.bool_))


class NuprcClient:
    """
    HTTP client for downloading NUPRC production report PDFs.

    Features:
    - PDF download with in-memory caching
    - Configurable timeout and retry
    - Link scraping for report index page
    - Optional byte budget over all downloads (``max_total_bytes``)

    Inputs: ``base_url`` non-blank text; ``timeout`` a finite real number of
    seconds > 0; ``cache_enabled`` a Python or NumPy boolean; ``max_retries``
    and ``max_total_bytes`` Python or NumPy integers >= 0 (``max_total_bytes``
    may be None, meaning no cap). Booleans are refused where a number is
    expected; NaN, text, bytes, complex, dates, timedeltas and masked values
    are refused.

    With ``max_total_bytes`` set, each PDF may read the remaining allowance
    plus one probe byte to detect overflow. A spent budget starts no request.
    An over-budget reply raises :class:`NuprcDownloadBudgetExceeded` without
    being cached.
    Cache hits and the bodies of retried error replies cost nothing. If a
    read fails without a reliable count, bytes_read charges the remaining
    budget plus the probe byte and no retry starts.
    """

    def __init__(
        self,
        base_url: str = NUPRC_BASE_URL,
        timeout: float = 30,
        cache_enabled: bool = True,
        max_retries: int = 2,
        max_total_bytes: Optional[int] = None,
    ):
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("base_url must be non-blank text")
        if (
            _is_bool(timeout)
            or not isinstance(timeout, numbers.Real)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be a finite number of seconds > 0")
        if not _is_bool(cache_enabled):
            raise TypeError("cache_enabled must be a boolean")
        self.base_url = base_url
        self.timeout = float(timeout)
        self.cache_enabled = bool(cache_enabled)
        self.max_retries = self._count(max_retries, "max_retries")
        self.max_total_bytes = (
            None
            if max_total_bytes is None
            else self._count(max_total_bytes, "max_total_bytes")
        )
        self.bytes_read = 0
        self._cache: Dict[str, bytes] = {}

    @staticmethod
    def _count(value: Any, name: str) -> int:
        """Return ``value`` as an ``int`` >= 0; refuse non-integers."""
        if _is_bool(value):
            raise TypeError(f"{name} must be an integer, got bool")
        if np.ma.is_masked(value):
            raise TypeError(f"{name} must be an integer, got a masked value")
        try:
            count = operator.index(value)
        except TypeError:
            raise TypeError(
                f"{name} must be an integer, got {type(value).__name__}"
            ) from None
        if count < 0:
            raise ValueError(f"{name} must not be negative")
        return count

    def _read_within_budget(self, resp: Any, url: str) -> bytes:
        """Stream a 200 reply, reading at most one byte past the budget."""
        remaining = self.max_total_bytes - self.bytes_read
        payload = bytearray()
        try:
            while True:
                size = min(65536, remaining - len(payload) + 1)
                chunk = resp.raw.read(size, decode_content=True)
                if not chunk:
                    break
                payload += chunk
                self.bytes_read += len(chunk)
                if len(payload) > remaining:
                    raise NuprcDownloadBudgetExceeded(
                        f"{url} exceeds the caller byte budget of "
                        f"{self.max_total_bytes}"
                    )
        except NuprcDownloadBudgetExceeded:
            raise
        except BaseException:
            self.bytes_read += self._unyielded_bytes(resp, len(payload), remaining)
            raise
        finally:
            resp.close()
        return bytes(payload)

    @classmethod
    def _unyielded_bytes(cls, resp: Any, yielded: int, remaining: int) -> int:
        """Charge a broken reply without counting returned bytes twice.

        urllib3 updates tell() only after a successful underlying read. A
        failed read can leave it at zero or at the last completed buffer.
        Chunked reads can lose a partial chunk, and encoded byte counts
        cannot be compared with the decoded payload length.
        """
        try:
            received = cls._count(resp.raw.tell(), "received bytes")
            if (
                received > yielded
                and not resp.headers.get("Transfer-Encoding")
                and not resp.headers.get("Content-Encoding")
            ):
                return received - yielded
        except Exception:
            pass
        # No reliable progress count. Spend the allowance and probe byte.
        return max(0, remaining + 1 - yielded)

    def _cache_key(self, url: str) -> str:
        return hashlib.md5(url.encode()).hexdigest()

    def download_pdf(self, url: str) -> bytes:
        """
        Download a PDF by URL, using cache if enabled.

        Args:
            url: Full URL of the PDF to download.

        Returns:
            Raw PDF bytes.

        Raises:
            NuprcAPIError: On HTTP error or network failure.
            NuprcDownloadBudgetExceeded: When ``max_total_bytes`` is spent.
            ValueError: When ``url`` is not non-blank text.
        """
        if not isinstance(url, str) or not url.strip():
            raise ValueError("url must be non-blank text")
        cache_key = self._cache_key(url)
        if self.cache_enabled and cache_key in self._cache:
            logger.debug("Cache hit for %s", url)
            return self._cache[cache_key]

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                if requests is None:
                    raise NuprcAPIError("requests library not installed")

                budgeted = self.max_total_bytes is not None
                if budgeted and self.bytes_read >= self.max_total_bytes:
                    raise NuprcDownloadBudgetExceeded(
                        f"byte budget of {self.max_total_bytes} is spent "
                        f"before {url}"
                    )
                if budgeted:
                    resp = requests.get(url, timeout=self.timeout, stream=True)
                else:
                    resp = requests.get(url, timeout=self.timeout)
                if resp.status_code == 200:
                    data = (
                        self._read_within_budget(resp, url)
                        if budgeted
                        else resp.content
                    )
                    if self.cache_enabled:
                        self._cache[cache_key] = data
                    return data

                # Server errors and rate limits are transient: try again.
                if (
                    resp.status_code >= 500 or resp.status_code == 429
                ) and attempt < self.max_retries:
                    if budgeted:
                        resp.close()
                    last_error = NuprcAPIError(
                        f"HTTP {resp.status_code} downloading {url}",
                        status_code=resp.status_code,
                    )
                    logger.warning(
                        "Download attempt %d/%d failed: HTTP %d",
                        attempt + 1,
                        self.max_retries + 1,
                        resp.status_code,
                    )
                    continue

                if budgeted:
                    resp.close()
                raise NuprcAPIError(
                    f"HTTP {resp.status_code} downloading {url}",
                    status_code=resp.status_code,
                )

            except NuprcAPIError:
                raise
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Download attempt %d/%d failed: %s",
                    attempt + 1,
                    self.max_retries + 1,
                    exc,
                )

        raise NuprcAPIError(
            f"Failed to download {url} after {self.max_retries + 1} attempts"
            + (f": {last_error}" if last_error else "")
        )


def parse_blend_table_from_pdf(pdf_bytes: Optional[bytes]) -> List[Dict[str, Any]]:
    """
    Extract blend production table rows from NUPRC PDF bytes.

    NUPRC PDFs use inconsistent table layouts across years.
    A nonempty PDF must supply an unambiguous period and explicit kbd units.
    Repeated blend/period values are retained once; conflicts raise an error.

    Args:
        pdf_bytes: Raw PDF content bytes, or None.

    Returns:
        List of dicts with keys: blend, volume_kbd, month, year.
        Returns empty list for empty/None input. Unsupported or malformed
        nonempty reports raise NuprcAPIError rather than returning partial data.
    """
    if not pdf_bytes:
        return []

    if pdfplumber is None:
        raise NuprcAPIError("pdfplumber not installed; cannot parse PDF tables")

    records = {}
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                tables = page.extract_tables()
                for table in tables:
                    rows = _parse_blend_rows_from_table(table, text)
                    for row in rows:
                        key = (row["blend"], row["year"], row["month"])
                        if key in records and records[key] != row:
                            raise NuprcAPIError(
                                "Conflicting repeated blend/period rows"
                            )
                        records[key] = row
    except NuprcAPIError:
        raise
    except Exception as exc:
        raise NuprcAPIError("PDF parsing failed") from exc

    if not records:
        raise NuprcAPIError("No supported blend records in PDF")
    return list(records.values())


def _report_period(text: str):
    """Accept one named calendar month/year, never the requested period.

    Multiple dates are ambiguous; caller must supply a supported table rather
    than infer which date labels the data. Calendar names: Python Library
    Reference, calendar.month_name (2025).
    """
    names = {
        name.casefold(): month for month, name in enumerate(calendar.month_name) if name
    }
    all_names = names | {
        name.casefold(): month for month, name in enumerate(calendar.month_abbr) if name
    }
    month_pattern = r"\b(?:" + "|".join(all_names) + r")\b"
    named_months = {
        all_names[name.casefold()]
        for name in re.findall(month_pattern, text, flags=re.IGNORECASE)
    }
    # A shared trailing year must not turn a range into its final month.
    range_pattern = (
        month_pattern
        + r"\.?(?:[\s,\-/]+\d{4})?\s*(?:[-–—/&]|\b(?:to|through|and)\b)\s*"
        + month_pattern
    )
    if len(named_months) != 1 or re.search(range_pattern, text, flags=re.IGNORECASE):
        raise NuprcAPIError("Report period is missing or ambiguous")
    pattern = r"\b(" + "|".join(names) + r")[\s,\-/]+(\d{4})\b"
    periods = {
        (int(year), names[name.casefold()])
        for name, year in re.findall(pattern, text, flags=re.IGNORECASE)
    }
    if len(periods) != 1:
        raise NuprcAPIError("Report period is missing or ambiguous")
    return periods.pop()


def _kbd_column(header: List[str], blend_col: int) -> int:
    """Require one column with explicit kbd units and no conflicting label.

    Only value labels and calendar labels may accompany the unit. Unknown
    qualifiers need a supported source fixture, rather than unit inference.
    """
    units = r"\bkbd\b|\bthousand barrels\s+(?:per\s+day|/\s*day)\b"
    labels = (
        r"\b(?:production|volume|quantity|rate|average|daily|monthly|crude|oil|"
        r"condensate|"
        + "|".join(name.lower() for name in calendar.month_name if name)
        + r"|\d{4})\b"
    )
    candidates = []
    for idx, cell in enumerate(header):
        if idx == blend_col or not re.search(units, cell):
            continue
        remainder = re.sub(labels, "", re.sub(units, "", cell))
        if re.search(r"[^\s()[\],:;.\-]", remainder):
            raise NuprcAPIError("Production units conflict or are unsupported")
        candidates.append(idx)
    if len(candidates) != 1:
        raise NuprcAPIError("Production units are missing or ambiguous")
    return candidates[0]


def _parse_blend_rows_from_table(
    table: Optional[List[List[Any]]],
    page_text: str = "",
) -> List[Dict[str, Any]]:
    """
    Parse blend/volume rows from a pdfplumber-extracted table.

    Args:
        table: 2D list of cell values from pdfplumber.

    Returns:
        List of parsed blend record dicts.
    """
    if not table or len(table) < 2:
        return []

    rows = []
    header = [str(cell).lower().strip() if cell else "" for cell in table[0]]

    # Identify column indices heuristically
    blend_col = _find_column(header, ["blend", "stream", "crude", "name"])
    vol_col = _find_column(
        header, ["volume", "kbd", "production", "quantity", "thousand barrels"]
    )

    if blend_col is None or vol_col is None or blend_col == vol_col:
        return []

    # No volume-to-rate inference: only explicit thousand-barrels/day labels
    # are supported. BIPM SI Brochure, 9th ed. (2019), section 3, Table 7.
    vol_col = _kbd_column(header, blend_col)
    year, month = _report_period(" ".join(header) + " " + page_text)

    for row in table[1:]:
        if not row or len(row) <= max(blend_col, vol_col):
            continue

        blend_name = str(row[blend_col]).strip().upper() if row[blend_col] else None
        volume_raw = str(row[vol_col]).strip() if row[vol_col] is not None else None

        if not blend_name or not volume_raw:
            continue
        # Total labels are report aggregates, not blend identities (SF1).
        if re.match(r"^(?:(?:GRAND|SUB)[\s-]*)?TOTAL\b", blend_name):
            continue
        if blend_name.lower() == header[blend_col]:
            continue  # Repeated table header on a continuation page.

        volume_kbd = _parse_volume(volume_raw)
        if not math.isfinite(volume_kbd) or volume_kbd < 0:
            raise NuprcAPIError("Blend production must be finite and nonnegative")

        rows.append(
            {
                "blend": blend_name,
                "volume_kbd": volume_kbd,
                "month": month,
                "year": year,
            }
        )

    return rows


# A comma is read only as a thousands separator in groups of three, with a
# dot as the decimal point. Other commas ("12,5", "1.234,5") are ambiguous
# and are not guessed: stripping them read "12,5" kbd as 125 kbd.
# A leading zero makes "0,125" ambiguous even with three digits after the comma.
_COMMA_GROUPED = re.compile(r"^[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")


def _parse_volume(volume_raw: str) -> float:
    """Return a blend volume from its cell text, or raise NuprcAPIError.

    NaN, infinity and negative values are returned and are left to the
    caller's finite and nonnegative check.
    """
    text = (
        volume_raw.replace(",", "") if _COMMA_GROUPED.match(volume_raw) else volume_raw
    )
    try:
        return float(text)
    except ValueError as exc:
        raise NuprcAPIError(
            f"Invalid blend production value {volume_raw!r}: "
            "separators are ambiguous or the text is not a number"
        ) from exc


def _find_column(header: List[str], keywords: List[str]) -> Optional[int]:
    """Return index of first header column matching any keyword."""
    for idx, cell in enumerate(header):
        for kw in keywords:
            if kw in cell:
                return idx
    return None


def list_report_urls(
    portal_url: str = NUPRC_BASE_URL + NUPRC_PORTAL_PATH,
) -> List[str]:
    """
    Scrape PDF report links from the NUPRC production status portal.

    Args:
        portal_url: URL of the NUPRC report index page.

    Returns:
        List of absolute PDF URLs found on the page.
        Raises NuprcAPIError on dependency, transport, HTTP or discovery failure.
    """
    if requests is None or BeautifulSoup is None:
        raise NuprcAPIError("requests or bs4 not installed; cannot scrape links")

    try:
        resp = requests.get(portal_url, timeout=30)
        if resp.status_code != 200:
            raise NuprcAPIError(
                "Report portal HTTP error", status_code=resp.status_code
            )

        soup = BeautifulSoup(resp.text, "html.parser")
        pdf_urls = []
        for tag in soup.find_all("a", href=True):
            href: str = tag["href"]
            # RFC 3986 (2005), section 5: resolve against the actual portal.
            url = urljoin(portal_url, href)
            parts = urlsplit(url)
            if (
                parts.scheme in {"http", "https"}
                and parts.path.lower().endswith(".pdf")
                and url not in pdf_urls
            ):
                pdf_urls.append(url)

        if not pdf_urls:
            raise NuprcAPIError("No PDF report links found in portal")
        return pdf_urls

    except NuprcAPIError:
        raise
    except Exception as exc:
        raise NuprcAPIError("Failed to discover report URLs") from exc
