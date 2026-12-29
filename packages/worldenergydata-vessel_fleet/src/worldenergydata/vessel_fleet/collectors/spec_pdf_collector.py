"""PDF spec sheet collector for contractor fleet data.

Downloads and parses spec sheet PDFs from contractor websites using the
rig-summary parser and optional key-value mappings.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from worldenergydata.vessel_fleet.collectors.base import BaseCollector
from worldenergydata.vessel_fleet.parsers.pdf import (
    extract_key_value_from_text,
    extract_text_from_pdf,
)
from worldenergydata.vessel_fleet.parsers.rig_summary import parse_rig_summary_text

logger = logging.getLogger(__name__)

# Issue #1102 acceptance: spec PDFs are cached under this ignored local path
# for 30 days. The TTL is a refresh policy chosen in the issue, not a measured
# publication interval of any contractor. The directory is relative to the
# repository root, where the ingest scripts run; pass it as ``cache_dir``.
SPEC_CACHE_TTL_DAYS = 30
DEFAULT_SPEC_CACHE_DIR = Path("data/modules/vessel_fleet/.local/spec_cache")


class SpecPdfCollector(BaseCollector):
    """Collect vessel specs from PDF spec sheets.

    Downloads PDFs from URLs and parses drilling-rig specifications into
    typed fields with the existing rig-summary parser. Optional mappings
    add fields without replacing normalized values or source identity.
    Non-rig categories use only the explicit mappings.
    """

    def __init__(
        self,
        *,
        name: str,
        owner: str,
        vessel_category: str = "drilling_rig",
        field_mapping: Optional[dict[str, str]] = None,
        rate_limit: float = 0.5,
        cache_dir: Optional[Path] = None,
        cache_ttl_days: float = SPEC_CACHE_TTL_DAYS,
    ) -> None:
        super().__init__(name=name, rate_limit=rate_limit)
        if not (math.isfinite(cache_ttl_days) and cache_ttl_days > 0):
            raise ValueError("cache_ttl_days must be a finite positive number")
        self.owner = owner
        self.vessel_category = vessel_category
        self.field_mapping = field_mapping or {}
        # None keeps the previous behaviour: every call downloads.
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.cache_ttl_days = cache_ttl_days

    def _cache_path(self, url: str) -> Path:
        assert self.cache_dir is not None
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.pdf"

    def _fetch_pdf(self, url: str) -> bytes:
        """Return the PDF bytes, from a fresh cache entry when one exists.

        Only a non-empty download is cached. An entry is reused while its
        age is at most the TTL (equality included) and downloaded again once
        it is older. A failed or empty download raises and writes no new
        entry; an expired entry from an earlier download stays on disk but is
        not served. An empty file in the cache is treated as absent, so empty
        bytes never reach extraction.
        """
        path = self._cache_path(url) if self.cache_dir is not None else None
        if path is not None and path.is_file():
            age_s = time.time() - path.stat().st_mtime
            if age_s <= self.cache_ttl_days * 86400:
                cached = path.read_bytes()
                if b"%PDF" in cached[:1024]:
                    logger.info("Using cached spec PDF %s", path.name)
                    return cached
        pdf_bytes = self.get_bytes(url)
        if not pdf_bytes:
            raise ValueError("empty PDF download")
        if path is not None:
            if b"%PDF" not in pdf_bytes[:1024]:
                raise ValueError("download has no PDF header")
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(f".{os.getpid()}.part")
            partial.write_bytes(pdf_bytes)
            partial.replace(path)
        return pdf_bytes

    def cached_pdf(self, url: str) -> Path:
        """Fetch a PDF and expose the cached original for provenance checks."""
        if self.cache_dir is None:
            raise ValueError("cached_pdf requires a cache directory")
        self._fetch_pdf(url)
        return self._cache_path(url)

    def collect(self) -> list[dict[str, Any]]:
        """Override in subclass or call collect_from_urls."""
        return []

    def collect_from_urls(
        self,
        pdf_urls: dict[str, str],
    ) -> list[dict[str, Any]]:
        """Collect specs from a dict of {vessel_name: pdf_url}.

        Returns only records with extracted specifications. Empty, image-only,
        unrecognized and failed PDFs are warned about and omitted, leaving
        any separately collected source-table records available to the caller.
        """
        records: list[dict[str, Any]] = []
        for vessel_name, url in pdf_urls.items():
            try:
                record = self._collect_single(vessel_name, url)
                if record:
                    records.append(record)
            except Exception as exc:
                logger.warning(
                    "Failed to collect %s from %s: %s",
                    vessel_name,
                    url,
                    exc,
                )
        return records

    def _collect_single(
        self,
        vessel_name: str,
        url: str,
    ) -> Optional[dict[str, Any]]:
        """Download and parse a single spec PDF."""
        logger.info("Downloading spec PDF for %s", vessel_name)
        pdf_bytes = self._fetch_pdf(url)

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name

        try:
            return self.parse_pdf_file(vessel_name, url, Path(tmp_path))
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def parse_pdf_file(
        self, vessel_name: str, url: str, path: Path
    ) -> Optional[dict[str, Any]]:
        """Parse a cached or archived original using the same extraction path."""
        text = extract_text_from_pdf(
            str(path), layout=self.vessel_category == "drilling_rig"
        )
        if not text.strip():
            logger.warning("Empty PDF text for %s", vessel_name)
            return None

        pairs = {
            " ".join(key.split()): value
            for key, value in extract_key_value_from_text(text).items()
        }

        record: dict[str, Any] = {
            "VESSEL_NAME": vessel_name,
            "VESSEL_CATEGORY": self.vessel_category,
            "OWNER": self.owner,
            "DATA_SOURCE": "contractor_spec_pdf",
            "DATA_SOURCE_URL": url,
        }
        specs = (
            parse_rig_summary_text(text)
            if self.vessel_category == "drilling_rig"
            else {}
        )

        for pdf_key, schema_field in self.field_mapping.items():
            # A rig DP class requires explicit evidence accepted by the parser.
            if self.vessel_category == "drilling_rig" and schema_field == "DP_CLASS":
                continue
            value = pairs.get(" ".join(pdf_key.split()))
            if value and value.strip() and schema_field not in record:
                specs.setdefault(schema_field, value.strip())

        if not specs:
            logger.warning("No recognized PDF specifications for %s", vessel_name)
            return None

        record.update(specs)
        return record
