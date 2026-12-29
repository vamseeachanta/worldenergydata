"""Read EIA's weekly feeds from the open bulk files, which need no API key.

EIA publishes every API series as zipped JSON lines, listed in
https://www.eia.gov/opendata/bulk/manifest.txt. ``EIABulkClient`` has the same
fetch methods as ``EIAFeedClient`` and returns records with the same ``period``,
``series``, ``value`` and ``units`` keys, so ingestion can use either one.
"""

from __future__ import annotations

import io
import json
import logging
import os
import zipfile
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional

import requests

from worldenergydata.eia.client import EIAFeedError

logger = logging.getLogger(__name__)

BULK_BASE_URL = "https://www.eia.gov/opendata/bulk"

# Feed name -> (bulk file, category whose whole tree holds the feed's series).
# Category names were read from the files of 16 and 17 December 2026.
BULK_FEEDS: Dict[str, tuple[str, str]] = {
    "petroleum_weekly": ("PET", "Weekly Supply Estimates"),
    "gas_storage_weekly": ("NG", "Weekly Working Gas in Underground Storage"),
}

_CHUNK_BYTES = 1 << 20


def download_bulk(dataset: str, directory: Path, timeout: int = 120) -> Path:
    """Download one bulk file and check that it is a readable archive."""
    path = Path(directory) / f"{dataset}.zip"
    url = f"{BULK_BASE_URL}/{dataset}.zip"
    try:
        with requests.get(url, timeout=timeout, stream=True) as response:
            response.raise_for_status()
            with path.open("wb") as stream:
                for chunk in response.iter_content(_CHUNK_BYTES):
                    stream.write(chunk)
    except requests.RequestException as exc:
        raise EIAFeedError(f"EIA bulk download failed for {dataset}: {exc}") from exc
    if not zipfile.is_zipfile(path):
        raise EIAFeedError(f"EIA bulk download for {dataset} is not a zip file.")
    return path


def read_bulk(source: Path | bytes) -> Iterator[Dict[str, Any]]:
    """Yield the series and category entries of one bulk file.

    ``source`` is the path of the zip file (``str`` or ``os.PathLike``) or its
    bytes, for example frozen by ``freeze_inputs``. Anything else is refused
    with ``TypeError``; bytes that are not a zip file raise ``EIAFeedError``.
    """
    if isinstance(source, bytes):
        name = "(bytes)"
        if not zipfile.is_zipfile(io.BytesIO(source)):
            raise EIAFeedError("EIA bulk bytes are not a zip file.")
        opened: Any = io.BytesIO(source)
    elif isinstance(source, (str, os.PathLike)):
        name = Path(source).name
        opened = source
    else:
        raise TypeError(
            f"EIA bulk source must be a path or bytes, not {type(source).__name__}"
        )
    with zipfile.ZipFile(opened) as archive:
        members = [n for n in archive.namelist() if n.lower().endswith(".txt")]
        if len(members) != 1:
            raise EIAFeedError(f"EIA bulk file {name} has unexpected members.")
        with archive.open(members[0]) as stream:
            for line in stream:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except ValueError:
                        raise EIAFeedError(
                            f"EIA bulk file {name} holds a line that is not JSON."
                        ) from None


def iso_period(period: str) -> str:
    """Convert a bulk period (YYYY, YYYYMM or YYYYMMDD) to the API form."""
    if len(period) not in (4, 6, 8) or not period.isdigit():
        raise EIAFeedError(f"Unexpected EIA bulk period: {period!r}")
    return "-".join(p for p in (period[:4], period[4:6], period[6:]) if p)


def _number(value: Any) -> Optional[float]:
    """Return the value, or None for a blank or withheld observation."""
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _series_in_category(categories: Dict[int, Dict[str, Any]], name: str) -> set[str]:
    """Collect series IDs from the named category and everything below it."""
    roots = [key for key, entry in categories.items() if entry.get("name") == name]
    if len(roots) != 1:
        raise EIAFeedError(
            f"Expected one EIA bulk category {name!r}; found {len(roots)}."
        )
    children: Dict[Any, List[int]] = {}
    for key, entry in categories.items():
        children.setdefault(entry.get("parent_category_id"), []).append(key)
    series: set[str] = set()
    pending, seen = list(roots), set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        series.update(categories[key].get("childseries") or [])
        pending.extend(children.get(key, []))
    return series


def weekly_feed_records(
    source: Path | bytes, category: str, start_date: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return the weekly records of one category, oldest period first.

    ``source`` is a bulk file path or its bytes, as for ``read_bulk``.
    """
    categories: Dict[int, Dict[str, Any]] = {}
    weekly: Dict[str, Dict[str, Any]] = {}
    for entry in read_bulk(source):
        if "category_id" in entry:
            categories[entry["category_id"]] = entry
        elif entry.get("f") == "W" and "series_id" in entry:
            weekly[entry["series_id"]] = entry

    records: List[Dict[str, Any]] = []
    for series_id in sorted(_series_in_category(categories, category) & weekly.keys()):
        entry = weekly[series_id]
        for raw_period, value in entry["data"]:
            period = iso_period(raw_period)
            if start_date and period < start_date:
                continue
            records.append(
                {
                    "period": period,
                    # The API names "PET.WCRFPUS2.W" as "WCRFPUS2".
                    "series": series_id.split(".")[1],
                    "series-description": entry.get("name"),
                    "value": _number(value),
                    "units": entry.get("units"),
                }
            )
    if not records and not start_date:
        raise EIAFeedError(f"EIA bulk category {category!r} holds no weekly data.")
    records.sort(key=lambda r: (r["period"], r["series"]))
    return records


class EIABulkClient:
    """Serve the weekly feeds of ``EIAFeedClient`` from the bulk files."""

    def __init__(self, timeout: int = 120) -> None:
        self.timeout = timeout

    def _fetch(self, feed: str, start_date: Optional[str]) -> List[Dict[str, Any]]:
        dataset, category = BULK_FEEDS[feed]
        with TemporaryDirectory(prefix="eia-bulk-") as directory:
            path = download_bulk(dataset, Path(directory), self.timeout)
            records = weekly_feed_records(path, category, start_date)
        for record in records:
            record["_feed"] = feed
        logger.info("Read %d %s records from EIA bulk data", len(records), feed)
        return records

    def fetch_petroleum_weekly(
        self, start_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Return weekly petroleum supply estimates from ``start_date`` on."""
        return self._fetch("petroleum_weekly", start_date)

    def fetch_gas_storage_weekly(
        self, start_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Return weekly working gas in storage from ``start_date`` on."""
        return self._fetch("gas_storage_weekly", start_date)
