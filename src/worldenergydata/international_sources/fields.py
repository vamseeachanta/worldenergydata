"""Read the curated field inventory offline. See fields_international/DATA_DICTIONARY.md."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, fields
from datetime import date, datetime
from math import isfinite
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULT_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/modules/fields_international/curated/fields.csv"
)
# Annual tolerance in scripts/generate_data_catalog.py.
MAX_AGE_DAYS = 400


@dataclass(frozen=True)
class Field:
    country: str
    field: str
    unit_type: str
    basin: str | None
    block: str | None
    setting: str | None
    operator: str | None
    partners: str | None
    discovery_year: int | None
    first_production_year: int | None
    hydrocarbon: str
    status: str | None
    oil_value: float | None
    oil_unit: str | None
    oil_period: str | None
    gas_value: float | None
    gas_unit: str | None
    gas_period: str | None
    production_source: str | None
    verification: str
    gem_url: str | None
    source_url: str
    supporting_urls: str | None
    accessed_on: date
    notes: str


_CHOICES = {
    "unit_type": {"field", "cluster", "project", "complex"},
    "setting": {None, "onshore", "shallow water", "deep water", "offshore"},
    "status": {None, "producing", "suspended", "ceased", "discovered"},
    "hydrocarbon": {"oil", "gas", "oil and gas", "gas and condensate"},
    "oil_unit": {None, "million bbl", "thousand tonnes", "bbl/d"},
    "gas_unit": {
        None,
        "million m3",
        "million Sm3",
        "Bcf",
        "MMscf",
        "MMscf/d",
        "MMcf/d",
    },
}


def _validate_sources(row: Field) -> None:
    for url in [row.source_url, *(row.supporting_urls or "").split(), row.gem_url]:
        if url:
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.port == 0
                or any(c.isspace() for c in url)
            ):
                raise ValueError("expected an HTTPS source URL")
    gem_hosts = {"gem.wiki", "www.gem.wiki"}
    if row.gem_url and urlsplit(row.gem_url).hostname.rstrip(".") not in gem_hosts:
        raise ValueError("unexpected GEM locator")
    if urlsplit(row.source_url).hostname.rstrip(".") in gem_hosts:
        if not row.gem_url:
            raise ValueError("missing GEM attribution")
        expected = "gem_only"
    else:
        expected = "cross_checked" if row.gem_url else "primary_only"
    if row.verification != expected:
        raise ValueError("verification disagrees with sources")


def _validate_output(row: Field, commodity: str) -> None:
    value = getattr(row, f"{commodity}_value")
    unit = getattr(row, f"{commodity}_unit")
    period = getattr(row, f"{commodity}_period")
    if value is None and not unit and not period:
        return
    if value is None or not unit or not period or not isfinite(value) or value < 0:
        raise ValueError(f"invalid {commodity} observation")
    if re.fullmatch(r"FY\d{4}-\d{2}", period):
        year = int(period[2:6]) + 1
        if year % 100 != int(period[-2:]):
            raise ValueError("invalid fiscal period")
    elif re.fullmatch(r"\d{4}", period):
        year = int(period)
    else:
        raise ValueError("invalid annual period")
    if (
        not (row.first_production_year or row.discovery_year or 1800)
        <= year
        <= row.accessed_on.year
    ):
        raise ValueError("production period outside field chronology")


def _parse(raw: dict[str, str]) -> Field:
    if None in raw or None in raw.values():
        raise ValueError("inconsistent column count")
    values: dict[str, Any] = {key: value.strip() or None for key, value in raw.items()}
    for key in ("country", "field", "source_url", "accessed_on", "notes"):
        if not values[key]:
            raise ValueError(f"missing {key}")
    for key, choices in _CHOICES.items():
        if values[key] not in choices:
            raise ValueError(f"invalid {key}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", values["accessed_on"]):
        raise ValueError("expected YYYY-MM-DD access date")
    values["accessed_on"] = date.fromisoformat(values["accessed_on"])
    for key in ("discovery_year", "first_production_year"):
        if values[key]:
            values[key] = int(values[key])
            if not 1800 <= values[key] <= values["accessed_on"].year:
                raise ValueError("invalid field chronology")
    for key in ("oil_value", "gas_value"):
        if values[key]:
            values[key] = float(values[key])
    row = Field(**values)
    _validate_sources(row)
    if (
        row.discovery_year
        and row.first_production_year
        and row.discovery_year > row.first_production_year
    ):
        raise ValueError("invalid field chronology")
    _validate_output(row, "oil")
    _validate_output(row, "gas")
    if row.oil_value is None and row.gas_value is None:
        if row.production_source:
            raise ValueError("production source without observations")
    elif row.production_source == "gem":
        if not row.gem_url:
            raise ValueError("missing GEM production source")
    elif row.production_source != "primary" or row.verification == "gem_only":
        raise ValueError("invalid production source")
    return row


def load_fields(
    path: Path = DEFAULT_PATH, *, country: str | None = None, field: str | None = None
) -> list[Field]:
    """Validate the entire snapshot before applying case-insensitive exact filters."""
    result = []
    seen = set()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        if reader.fieldnames != [item.name for item in fields(Field)]:
            raise ValueError("unexpected fields header")
        for raw in reader:
            try:
                row = _parse(raw)
                key = row.country.casefold(), row.field.casefold()
                if key in seen:
                    raise ValueError("duplicate country and field")
                seen.add(key)
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
            if country is not None and key[0] != country.casefold():
                continue
            if field is not None and key[1] != field.casefold():
                continue
            result.append(row)
    if not seen:
        raise ValueError("empty fields snapshot")
    return result


def check_freshness(path: Path = DEFAULT_PATH, *, as_of: date | None = None) -> None:
    """Fail on stale or future access dates. Historical production can be older."""
    today = date.today() if as_of is None else as_of
    if isinstance(today, datetime):
        today = today.date()
    if not isinstance(today, date):
        raise ValueError("as_of must be a date")
    for row in load_fields(path):
        if not 0 <= (today - row.accessed_on).days <= MAX_AGE_DAYS:
            raise ValueError(
                f"{row.country} {row.field}: check access date {row.accessed_on}"
            )


if __name__ == "__main__":
    check_freshness()
