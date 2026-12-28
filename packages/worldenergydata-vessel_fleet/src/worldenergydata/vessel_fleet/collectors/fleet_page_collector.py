"""HTML fleet page collector for contractor websites.

Uses per-contractor configs to scrape fleet pages and extract
vessel data from HTML tables and key-value pairs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from worldenergydata.vessel_fleet.collectors.base import BaseCollector
from worldenergydata.vessel_fleet.collectors.scrape_parser import (
    parse_water_depth_string,
)
from worldenergydata.vessel_fleet.parsers.html import (
    extract_key_value_pairs,
    extract_tables,
)
from worldenergydata.vessel_fleet.schemas.base import BaseVesselSchema

logger = logging.getLogger(__name__)


@dataclass
class ContractorConfig:
    """Configuration for a single contractor's fleet page collection."""

    name: str
    fleet_url: str
    vessel_category: str
    vessel_type: str
    owner: str
    table_selector: Optional[str] = None
    detail_selector: Optional[str] = None
    field_mapping: dict[str, str] = field(default_factory=dict)
    vessel_links_selector: Optional[str] = None
    rate_limit: float = 1.0
    excluded_table_types: tuple[str, ...] = ()


def _parse_year_built(value: str) -> Optional[int]:
    """Return a build year from cell text such as "2020", else None.

    Accepts text of ASCII digits only, inside the vessel schema's
    YEAR_BUILT range (1900 to 2035, both kept). Leaves out other text
    ("TBA", "2019.5", "nan", "-2019", "2,019") so that one contractor's
    text years cannot break the shared int column in the parquet file.
    """
    text = value.strip()
    if not (text.isascii() and text.isdigit()):
        return None
    try:
        return BaseVesselSchema._validate_year_built(int(text))
    except ValueError:
        return None


class FleetPageCollector(BaseCollector):
    """Collect vessel data from contractor fleet web pages."""

    def __init__(self, config: ContractorConfig) -> None:
        super().__init__(
            name=config.name,
            rate_limit=config.rate_limit,
        )
        self.config = config

    def collect(self) -> list[dict[str, Any]]:
        """Collect all vessels from the configured fleet page."""
        logger.info("Collecting fleet data from %s", self.config.fleet_url)
        html = self.get_text(self.config.fleet_url)

        vessels: list[dict[str, Any]] = []

        # Try table extraction first
        if self.config.table_selector:
            tables = extract_tables(html, self.config.table_selector)
            for table in tables:
                for row in table:
                    vessel = self._map_table_row(row)
                    if vessel:
                        vessels.append(vessel)

        # Try key-value extraction for detail pages
        if self.config.detail_selector and not vessels:
            pairs = extract_key_value_pairs(html, self.config.detail_selector)
            if pairs:
                vessel = self._map_kv_pairs(pairs)
                if vessel:
                    vessels.append(vessel)

        logger.info("Collected %d vessels from %s", len(vessels), self.config.name)
        return vessels

    def _map_table_row(self, row: dict[str, str]) -> Optional[dict[str, Any]]:
        """Map an HTML table row to a vessel record using field mapping."""
        if row.get("Type") in self.config.excluded_table_types:
            return None
        record: dict[str, Any] = {
            "VESSEL_CATEGORY": self.config.vessel_category,
            "VESSEL_TYPE": self.config.vessel_type,
            "OWNER": self.config.owner,
            "DATA_SOURCE": "contractor_fleet_page",
            "DATA_SOURCE_URL": self.config.fleet_url,
        }

        has_name = False
        for html_col, schema_field in self.config.field_mapping.items():
            value = row.get(html_col)
            if value and value.strip():
                if schema_field == "WATER_DEPTH_RATING_FT":
                    # Pages give text such as "12,000 ft."; keep feet as a
                    # float, and leave out text that is not a depth.
                    depth = parse_water_depth_string(value)
                    if depth is not None:
                        record[schema_field] = depth
                    continue
                if schema_field == "YEAR_BUILT":
                    year = _parse_year_built(value)
                    if year is not None:
                        record[schema_field] = year
                    continue
                record[schema_field] = value.strip()
                if schema_field == "VESSEL_NAME":
                    has_name = True

        if not has_name:
            return None
        return record

    def _map_kv_pairs(self, pairs: dict[str, str]) -> Optional[dict[str, Any]]:
        """Map key-value pairs to a vessel record."""
        record: dict[str, Any] = {
            "VESSEL_CATEGORY": self.config.vessel_category,
            "VESSEL_TYPE": self.config.vessel_type,
            "OWNER": self.config.owner,
            "DATA_SOURCE": "contractor_fleet_page",
            "DATA_SOURCE_URL": self.config.fleet_url,
        }

        for html_key, schema_field in self.config.field_mapping.items():
            value = pairs.get(html_key)
            if value and value.strip():
                record[schema_field] = value.strip()

        if "VESSEL_NAME" not in record:
            return None
        return record
