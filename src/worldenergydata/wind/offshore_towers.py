"""Per-turbine tower observations keyed to the offshore foundation register."""

import json
import math
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from .offshore_foundations import OffshoreFoundationData


@dataclass(frozen=True)
class OffshoreTower:
    """Published tower mass in tonnes and heights in metres."""

    farm_id: str
    tower_mass_t: float
    tower_height_m: float | None
    hub_height_m: float
    source_url: str
    accessed: date


def _unique_fields(pairs):
    row = {}
    for field, value in pairs:
        if field in row:
            raise ValueError(f"duplicate tower field: {field}")
        row[field] = value
    return row


def load_offshore_towers(
    source: bytes, foundations: OffshoreFoundationData
) -> tuple[OffshoreTower, ...]:
    """Read a sparse tower supplement. Missing tower height stays unknown."""
    rows = json.loads(source, object_pairs_hook=_unique_fields)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list of tower records")
    farms = {farm.farm_id for farm in foundations.farms}
    towers = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.keys() != OffshoreTower.__annotations__.keys()
        ):
            raise ValueError("Invalid tower fields")
        farm = row["farm_id"]
        if not isinstance(farm, str) or farm not in farms:
            raise ValueError(f"Unknown farm_id: {farm}")
        if farm in towers:
            raise ValueError(f"duplicate farm_id: {farm}")
        for field in ("tower_mass_t", "hub_height_m", "tower_height_m"):
            value = row[field]
            if field == "tower_height_m" and value is None:
                continue
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"{farm}: invalid {field}")
        url = row["source_url"]
        if (
            not isinstance(url, str)
            or not url.startswith("https://")
            or not urlsplit(url).hostname
        ):
            raise ValueError(f"{farm}: invalid source_url")
        try:
            row["accessed"] = date.fromisoformat(row["accessed"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{farm}: invalid accessed date") from exc
        towers[farm] = OffshoreTower(**row)
    return tuple(towers.values())
