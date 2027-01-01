"""Offline inspection of AEMO STTM ex ante market price CSV bytes (INT651).

Schema source: the AEMO Short Term Trading Market (STTM) report
``int651_v1_ex_ante_market_price_rpt_1`` inside the daily archives at
``https://nemweb.com.au/Reports/CURRENT/STTM/`` (for example ``Day01.zip``),
observed 2026-12-25. Each row is one gas date at one STTM hub (Adelaide,
Brisbane, Sydney in the observed file): the east-coast hub price series that
issue #824 names as a candidate Australian gas marker.

The CSV header does not state units or currency, and the reuse terms of the
report are not confirmed here, so values are kept as published, as Decimal,
without conversion. No live retrieval, averaging, marker selection or
economics is performed here; the fiscal deck that consumes a marker is later
work.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from pandas.api.types import is_integer

from worldenergydata.common.validation.rules import (
    LengthRule,
    PatternRule,
    RequiredRule,
)

SOURCE_URL = "https://nemweb.com.au/Reports/CURRENT/STTM/"
REPORT_ID = "int651_v1_ex_ante_market_price_rpt_1"
# Publisher header of REPORT_ID, observed 2026-12-25; no inferred unit suffixes.
COLUMNS = (
    "gas_date",
    "hub_identifier",
    "hub_name",
    "schedule_identifier",
    "ex_ante_market_price",
    "administered_price_period",
    "cap_applied",
    "administered_price_cap",
    "schedule_price",
    "approval_datetime",
    "report_datetime",
)
# AEMO STTM Reports Specifications v19.1 §5.4.1, checked together in _record.
_OPTIONAL_PRICES = ("administered_price_cap", "schedule_price")
OPTIONAL = ("schedule_identifier", "cap_applied", *_OPTIONAL_PRICES)
# AEMO STTM Reports Specifications v19.1 §§2.1 and 2.3. Numeric(15,4)
# leaves 15 - 4 = 11 integer digits, including the first nonzero digit.
_PRINTABLE = PatternRule("field", r"[\x20-\x7e]*\Z")
_FIELD_RULES = tuple(
    RequiredRule(column, error_message="missing record identity, price or date")
    for column in COLUMNS
    if column not in OPTIONAL
) + (
    LengthRule("hub_identifier", max_length=10),
    LengthRule("hub_name", max_length=255),
)
_SCHEDULE = PatternRule("schedule_identifier", r"(?:0|[1-9][0-9]*)\Z")
_PRICE = PatternRule("price", r"-?(?:0|[1-9][0-9]{0,10})(?:\.[0-9]{1,4})?\Z")
_PRICE_COLUMNS = ("ex_ante_market_price", *_OPTIONAL_PRICES)
# English month abbreviations as written in the observed file ("02 Dec 2026");
# parsed without the process locale.
_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ),
        start=1,
    )
}
_DATE = re.compile(r"(\d{2}) ([A-Z][a-z]{2}) (\d{4})")
_DATETIME = re.compile(r"(\d{2}) ([A-Z][a-z]{2}) (\d{4}) (\d{2}):(\d{2}):(\d{2})")


@dataclass(frozen=True)
class EconomicsCheck:
    name: str
    reason: str
    status: str = "NOT_EVALUATED"


@dataclass(frozen=True)
class STTMExAntePrice:
    """Source values; blank optional fields are unknown, times have no zone."""

    gas_date: date
    hub_identifier: str
    hub_name: str
    schedule_identifier: str | None
    ex_ante_market_price: Decimal
    administered_price_period: bool
    cap_applied: str | None
    administered_price_cap: Decimal | None
    schedule_price: Decimal | None
    approval_datetime: datetime
    report_datetime: datetime


@dataclass(frozen=True)
class STTMPriceInspection:
    records: tuple[STTMExAntePrice, ...]
    source_sha256: str
    source_size_bytes: int
    source_url: str = SOURCE_URL
    report_id: str = REPORT_ID

    @property
    def units(self) -> None:
        """The CSV header does not establish units."""
        return None

    @property
    def currency(self) -> None:
        """The CSV header does not establish a currency."""
        return None

    @property
    def date_range(self) -> tuple[date | None, date | None]:
        dates = [record.gas_date for record in self.records]
        return (min(dates), max(dates)) if dates else (None, None)

    @property
    def economics_status(self) -> str:
        return "NOT_EVALUATED"

    @property
    def economics_checks(self) -> tuple[EconomicsCheck, ...]:
        return (
            EconomicsCheck("source_units", "Publisher unit definitions are required."),
            EconomicsCheck(
                "reuse_rights", "Source-specific reuse rights are required."
            ),
            EconomicsCheck(
                "marker_selection",
                "The hub and averaging basis of an Australian fiscal deck "
                "marker are not chosen.",
            ),
            EconomicsCheck(
                "currency_basis",
                "The fiscal engine prices in USD; a sourced currency basis "
                "and exchange-rate series are required.",
            ),
        )


def _decimal(value: str, column: str) -> Decimal:
    """Read a numeric(15,4) token for one of the three INT651 price columns."""
    if not isinstance(column, str) or column not in _PRICE_COLUMNS:
        raise ValueError("invalid price column")
    if not isinstance(value, str):
        raise ValueError(f"invalid {column}")
    if value.lower().lstrip("+-") in ("nan", "inf", "infinity"):
        raise ValueError(f"non-finite {column}")
    if not _PRICE.validate(value).is_valid:
        raise ValueError(f"invalid {column}")
    return Decimal(value)


def _month(name: str) -> int:
    if name not in _MONTHS:
        raise ValueError("invalid source date")
    return _MONTHS[name]


def _date(value: str) -> date:
    match = _DATE.fullmatch(value)
    if match is None:
        raise ValueError("invalid source date")
    day, month, year = match.groups()
    try:
        return date(int(year), _month(month), int(day))
    except ValueError as exc:
        raise ValueError("invalid source date") from exc


def _datetime(value: str) -> datetime:
    match = _DATETIME.fullmatch(value)
    if match is None:
        raise ValueError("invalid source timestamp")
    day, month, year, hour, minute, second = match.groups()
    try:
        return datetime(
            int(year), _month(month), int(day), int(hour), int(minute), int(second)
        )
    except ValueError as exc:
        raise ValueError("invalid source timestamp") from exc


def _record(row: dict[str, str]) -> STTMExAntePrice:
    """Validate one complete INT651 row of printable ASCII CSV fields."""
    if not isinstance(row, dict) or row.keys() != set(COLUMNS):
        raise ValueError("malformed source row")
    row = row.copy()
    for column, value in row.items():
        if not isinstance(value, str):
            raise ValueError("malformed source row")
        if not _PRINTABLE.validate(value).is_valid:
            raise ValueError(f"invalid character in {column}")
        # csv handles double quotes. Decode single quotes before testing
        # presence, lengths, flags or the gas date/hub key (§2.1.5).
        if value == "'" or value.startswith("'") != value.endswith("'"):
            raise ValueError(f"invalid quoting in {column}")
        if value.startswith("'"):
            row[column] = value[1:-1]
    for rule in _FIELD_RULES:
        result = rule.validate(row[rule.field_name])
        if not result.is_valid:
            raise ValueError(result.error_message)
    flag = row["administered_price_period"]
    if flag not in ("Y", "N"):
        raise ValueError("invalid administered_price_period")
    schedule = row["schedule_identifier"]
    if (schedule or flag == "N") and not _SCHEDULE.validate(schedule).is_valid:
        raise ValueError("invalid schedule identifier")
    cap = row["cap_applied"]
    if (flag == "Y" and cap not in ("Y", "N")) or (flag == "N" and cap):
        raise ValueError("invalid cap_applied")
    optional_prices = {}
    for column in _OPTIONAL_PRICES:
        if bool(row[column]) != (cap == "Y"):
            raise ValueError(f"{column} inconsistent with cap_applied")
        optional_prices[column] = _decimal(row[column], column) if row[column] else None
    return STTMExAntePrice(
        gas_date=_date(row["gas_date"]),
        hub_identifier=row["hub_identifier"],
        hub_name=row["hub_name"],
        schedule_identifier=schedule or None,
        ex_ante_market_price=_decimal(
            row["ex_ante_market_price"], "ex_ante_market_price"
        ),
        administered_price_period=flag == "Y",
        cap_applied=cap or None,
        administered_price_cap=optional_prices["administered_price_cap"],
        schedule_price=optional_prices["schedule_price"],
        approval_datetime=_datetime(row["approval_datetime"]),
        report_datetime=_datetime(row["report_datetime"]),
    )


def inspect_sttm_ex_ante_csv(
    raw: bytes, *, max_bytes: int, max_rows: int
) -> STTMPriceInspection:
    """Read printable ASCII INT651 CSV bytes with positive integer limits.

    Both byte and row limits accept Python and NumPy integer scalars.
    Booleans, time intervals and non-integers are invalid.

    Header drift, malformed rows and duplicate gas date/hub keys fail instead
    of returning partial output. Source row order and Decimal values are
    retained. Administered-price rows are kept and flagged, not dropped.
    """
    if not isinstance(raw, bytes):
        raise ValueError("source must be CSV bytes")
    for name, budget in (("byte", max_bytes), ("row", max_rows)):
        if not is_integer(budget) or budget <= 0:
            raise ValueError(f"{name} budget must be a positive integer")
    if len(raw) > max_bytes:
        raise ValueError("source byte budget exceeded")
    try:
        stream = io.StringIO(raw.decode("utf-8"), newline="")
    except UnicodeDecodeError as exc:
        raise ValueError("source is not UTF-8 CSV") from exc
    reader = csv.DictReader(stream, strict=True)
    records: list[STTMExAntePrice] = []
    seen: set[tuple[date, str]] = set()
    try:
        header = reader.fieldnames
        if header is None or tuple(header) != COLUMNS:
            raise ValueError("unrecognized source header")
        for row in reader:
            if len(records) >= max_rows:
                raise ValueError("source row budget exceeded")
            record = _record(row)
            key = (record.gas_date, record.hub_identifier)
            if key in seen:
                raise ValueError("duplicate gas date/hub key")
            seen.add(key)
            records.append(record)
    except csv.Error as exc:
        raise ValueError("malformed source CSV") from exc
    return STTMPriceInspection(
        tuple(records), hashlib.sha256(raw).hexdigest(), len(raw)
    )


def hub_series(
    inspection: STTMPriceInspection, hub_identifier: str
) -> tuple[tuple[date, Decimal], ...]:
    """Return (gas date, ex ante market price) for one hub, in gas-date order.

    Values are as published (units and currency not established). A hub with
    no records is refused rather than returned as an empty series.
    """
    rows = sorted(
        (record.gas_date, record.ex_ante_market_price)
        for record in inspection.records
        if record.hub_identifier == hub_identifier
    )
    if not rows:
        raise ValueError(f"no records for hub {hub_identifier!r}")
    return tuple(rows)
