"""Read a local Texas RRC raw snapshot without the network.

The raw snapshot is the folder the ``texas-rrc refresh`` command fills
(``raw/production/pdq/PDQ_DSV.zip``, ``raw/wellbore/query/*.csv``,
``raw/permits/drilling/daf420.dat``, ``raw/completions/*.zip``,
``raw/gis/{wells,pipelines}/*.zip`` and ``manifests/*.json``). Nothing here
writes into that folder.

Field definitions come from the Commission's own manuals, opened on 2026-12-29:

* PDQ: "Production Data Query Dump" manual,
  https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf
  (SHA-256 ``a24a6b5e...04fbf4d2``; no edition date is printed in it).
* Wellbore: "RRC Online Oil and Gas Queries, Wellbore Query Data", revised
  11/01/2013,
  https://www.rrc.texas.gov/media/di1mm5or/og_wellbore_ewadefinitionmanual2013-10-30_subscription.pdf
  (SHA-256 ``b6ad3c85...08655264``).

Page numbers below are PDF pages. The Texas state code 42 comes from the
Commission's "Oil & Gas Well Records Online" page,
https://www.rrc.texas.gov/oil-and-gas/research-and-statistics/obtaining-commission-records/oil-and-gas-well-records-online/
(opened 2026-12-29), not from either manual.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

import numpy as np

from worldenergydata.texas_rrc.data.loaders import PDQLoader
from worldenergydata.texas_rrc.validators import TexasDataValidator

PDQ_MANUAL_URL = "https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf"
PDQ_MANUAL_SHA256 = "a24a6b5e5daf9863b82b579924b485de573b94e0d2da439695b72e8b04fbf4d2"
WELLBORE_MANUAL_URL = (
    "https://www.rrc.texas.gov/media/di1mm5or/"
    "og_wellbore_ewadefinitionmanual2013-10-30_subscription.pdf"
)
WELLBORE_MANUAL_SHA256 = (
    "b6ad3c8556c45555d054f9b86d0dce77593147390c0ccce1ed12ac5708655264"
)
DATA_SETS_PAGE_URL = (
    "https://www.rrc.texas.gov/resource-center/research/"
    "data-sets-available-for-download/"
)

# PDQ manual page 4: "Export Format  Delimited Text with } as the delimiter".
PDQ_DELIMITER = "}"
LEASE_TABLE = "OG_LEASE_CYCLE_DATA_TABLE"
FIELD_TABLE = "OG_FIELD_CYCLE_DATA_TABLE"
PDQ_ARCHIVE_RELATIVE = Path("raw") / "production" / "pdq" / "PDQ_DSV.zip"
# ``snapshot_filename`` of ``wellbore_query`` in data/source_catalog.yml.
WELLBORE_CSV_NAME = "OG_WELLBORE_EWA_Report.csv"
ROOT_ENV_VAR = "WED_TEXAS_RRC_ROOT"


@dataclass(frozen=True)
class FieldDefinition:
    """One source column, its unit and where the source defines it."""

    column: str
    unit: str
    definition: str
    manual: str
    page: int


def _volume(column: str, unit: str, text: str, page: int) -> FieldDefinition:
    return FieldDefinition(column, unit, text, PDQ_MANUAL_URL, page)


# Units are the source's words; "BBL" is the 42-gallon barrel, "MCF" is
# thousand cubic feet. Only these columns are read as volumes.
PDQ_VOLUME_FIELDS: dict[str, FieldDefinition] = {
    item.column: item
    for item in (
        _volume(
            "LEASE_OIL_PROD_VOL",
            "BBL",
            "The amount of oil in BBL produced by lease as reported by the "
            "operator on a production report.",
            39,
        ),
        _volume(
            "LEASE_GAS_PROD_VOL",
            "MCF",
            "The amount of gas in MCF produced by lease as reported by the "
            "operator on a production report.",
            37,
        ),
        _volume(
            "LEASE_COND_PROD_VOL",
            "BBL",
            "The amount of condensate oil in BBL produced by lease.",
            34,
        ),
        _volume(
            "LEASE_CSGD_PROD_VOL",
            "MCF",
            "The amount of casinghead gas in MCF produced by lease.",
            36,
        ),
        _volume(
            "FIELD_OIL_PROD_VOL",
            "BBL",
            "The amount of oil in BBL produced by field.",
            29,
        ),
        _volume(
            "FIELD_COND_PROD_VOL",
            "BBL",
            "The amount of condensate oil in BBL produced by field.",
            29,
        ),
        _volume(
            "FIELD_CSGD_PROD_VOL",
            "MCF",
            "The amount of casinghead gas in MCF produced by field.",
            30,
        ),
        _volume(
            "FIELD_GAS_PROD_VOL",
            "MCF",
            "The amount of gas in MCF produced by field.",
            30,
        ),
        _volume(
            "DIST_OIL_PROD_VOL",
            "BBL",
            "The amount of oil in BBL produced by district.",
            28,
        ),
        _volume(
            "DIST_COND_PROD_VOL",
            "BBL",
            "The amount of condensate oil in BBL produced by district.",
            27,
        ),
        _volume(
            "DIST_CSGD_PROD_VOL",
            "MCF",
            "The amount of casinghead gas in MCF produced by district.",
            27,
        ),
        _volume(
            "DIST_GAS_PROD_VOL",
            "MCF",
            "The amount of gas in MCF produced by district.",
            27,
        ),
    )
}

PDQ_IDENTIFIER_FIELDS: dict[str, FieldDefinition] = {
    item.column: item
    for item in (
        FieldDefinition(
            "API_COUNTY_CODE",
            "3-digit code",
            "Code that identifies the county in which an oil or gas well is "
            "located. The county code is based on 3-digit numbers.",
            PDQ_MANUAL_URL,
            22,
        ),
        FieldDefinition(
            "API_UNIQUE_NO",
            "5-digit number",
            "An API number is an 8-digit number made up of a 3-digit county "
            "code and a 5-digit unique number. There is no duplication of API "
            "numbers.",
            PDQ_MANUAL_URL,
            22,
        ),
        FieldDefinition(
            "LEASE_NO",
            "identifier",
            "RRC-assigned number representing the lease; unique within district.",
            PDQ_MANUAL_URL,
            38,
        ),
        FieldDefinition(
            "CYCLE_YEAR_MONTH",
            "YYYYMM",
            "This represents the production month and year in YYYYMM format.",
            PDQ_MANUAL_URL,
            27,
        ),
        FieldDefinition(
            "OIL_GAS_CODE",
            "O or G",
            "Code that denotes Oil or Gas (O= Oil and G= Gas).",
            PDQ_MANUAL_URL,
            41,
        ),
    )
}

# Wellbore manual PDF pages 5-7, "File Definitions": data fields 1 to 59 in
# order. The manual does not say whether the file has a header row; that it
# has none is our observation of the file downloaded on 2026-07-01 (its first
# row is a data row of 59 fields).
WELLBORE_COLUMNS: tuple[str, ...] = (
    "DISTRICT",
    "COUNTY_CODE",
    "API_NO",
    "COUNTY_NAME",
    "OIL_GAS_CODE",
    "LEASE_NAME",
    "FIELD_NUMBER",
    "FIELD_NAME",
    "LEASE_NUMBER",
    "WELL_NO_DISPLAY",
    "OIL_UNIT_NUMBER",
    "OPERATOR_NAME",
    "OPERATOR_NUMBER",
    "WB_WATER_LAND_CODE",
    "MULTI_COMP_FLAG",
    "API_DEPTH",
    "WB_SHUT_IN_DATE",
    "WB_14B2_FLAG",
    "WELL_TYPE_NAME",
    "WL_SHUT_IN_DATE",
    "PLUG_DATE",
    "PLUG_LEASE_NAME",
    "PLUG_OPERATOR_NAME",
    "RECENT_PERMIT",
    "RECENT_PERMIT_LEASE_NAME",
    "RECENT_PERMIT_OPERATOR_NO",
    "ON_SCHEDULE",
    "OG_WELLBORE_EWA_ID",
    "W2-G1_FILED_DATE",
    "W2_G1_DATE",
    "COMPLETION_DATE",
    "W3_FILE_DATE",
    "CREATED_BY",
    "CREATED_DT",
    "MODIFIED_BY",
    "MODIFIED_DT",
    "WELL_NO",
    "P5_RENEWAL_MONTH",
    "P5_RENEWAL_YEAR",
    "P5_ORG_STATUS",
    "CURR_INACT_YRS",
    "CURR_INACT_MOS",
    "WL_14B2_EXT_STATUS",
    "WL_14B2_MECH_INTEG",
    "WL_14B2_PLG_ORD_SF",
    "WL_14B2_POLLUTION",
    "WL_14B2_FLDOPS_HOLD",
    "WL_14B2_H15_PROB",
    "WL_14B2_H15_DELQ",
    "WL_14B2_OPER_DELQ",
    "WL_14B2_DIST_SFP",
    "WL_14B2_DIST_SF_CLNUP",
    "WL_14B2_DIST_ST_PLG",
    "WL_14B2_GOOD_FAITH",
    "WL_14B2_WELL_OTHER",
    "SURF_EQP_VIOL",
    "W3X_VIOL",
    "H15_STATUS_CODE",
    "ORIG_COMPLETION_DT",
)

WELLBORE_FIELD_NOTES: dict[str, FieldDefinition] = {
    "API_NO": FieldDefinition(
        "API_NO",
        "8-digit identifier",
        "The 8 digit API stored by the Railroad Commission. The first three "
        "digits represent the county code and the last five digits represent "
        "the well. The RRC API number does not include the first 2 digits for "
        "the state.",
        WELLBORE_MANUAL_URL,
        8,
    ),
    "API_DEPTH": FieldDefinition(
        "API_DEPTH",
        "unknown (the manual states no unit)",
        "Total well(bore) depth. Maximum depth of a well(bore).",
        WELLBORE_MANUAL_URL,
        8,
    ),
}

# Well-records page (module docstring): "The state code for Texas is 42 and is
# not generally displayed on Railroad Commission documents."
TEXAS_STATE_API_CODE = "42"
_API8 = re.compile(r"\d{8}")
_FIELD_NO = re.compile(r"[0-9]{8}")
YYYYMM_PATTERN = re.compile(r"(?!0000)[0-9]{4}(?:0[1-9]|1[0-2])")
# PDQ manual PDF p. 28 uses internal numbers 01–14, with 12 unused.
_DISTRICT_NUMBERS = frozenset(f"{n:02}" for n in range(1, 15) if n != 12)
_RANGE_MONTHS = (
    "OLDEST_PROD_CYCLE_YEAR_MONTH",
    "NEWEST_PROD_CYCLE_YEAR_MONTH",
    "NEWEST_SCHED_CYCLE_YEAR_MONTH",
)


class SnapshotFormatError(ValueError):
    """A raw file does not match the layout its manual describes."""


def resolve_raw_root(root: Path | str | None = None) -> Path:
    """Return the Texas RRC snapshot folder.

    Order: the argument, then ``WED_TEXAS_RRC_ROOT``, then
    ``<data root>/modules/texas_rrc`` from the shared data resolver.
    """
    if root is not None:
        return Path(root)
    env_root = os.environ.get(ROOT_ENV_VAR)
    if env_root:
        return Path(env_root)
    from worldenergydata.common.data_resolver import get_data_root_safe

    return get_data_root_safe() / "modules" / "texas_rrc"


def rrc_api_number(county_code: str, unique_no: str) -> str:
    """Join PDQ ``API_COUNTY_CODE`` and ``API_UNIQUE_NO`` into the 8-digit RRC API.

    PDQ manual page 22: 3-digit county code plus 5-digit unique number.
    """
    county = (county_code or "").strip()
    unique = (unique_no or "").strip()
    if not (county.isdigit() and len(county) == 3):
        raise SnapshotFormatError(f"API county code must be 3 digits: {county!r}")
    if not (unique.isdigit() and len(unique) == 5):
        raise SnapshotFormatError(f"API unique number must be 5 digits: {unique!r}")
    return county + unique


def api10_from_rrc(api8: str) -> str:
    """Prefix the Texas state code 42 to an 8-digit RRC API.

    Wellbore manual PDF page 8: the RRC API omits the 2 state digits. The
    value 42 is from the Commission's well-records page (module docstring).
    """
    value = (api8 or "").strip()
    if not _API8.fullmatch(value):
        raise SnapshotFormatError(f"RRC API number must be 8 digits: {value!r}")
    return TEXAS_STATE_API_CODE + value


def parse_volume(column: str, value: str | None) -> int | None:
    """Return a PDQ volume as a whole number, ``None`` when blank.

    The manual types every volume column as ``NUMBER (9)``; anything that is
    not a whole number is a format error, not a value to coerce.

    Accepted input: ``column`` a key of ``PDQ_VOLUME_FIELDS``; ``value`` text
    of an optionally signed whole number of 1-9 digits, blank text or
    ``None``. Any other type (bool, int, float, NaN, masked, datetime,
    timedelta, complex) raises ``TypeError``; other text raises
    ``SnapshotFormatError``.
    """
    if not isinstance(column, str) or column not in PDQ_VOLUME_FIELDS:
        raise KeyError(f"{column!r} is not a PDQ volume column with a known unit")
    if value is not None and not isinstance(value, str):
        raise TypeError(f"{column} must be text or None, not {type(value).__name__}")
    if value is None or not value.strip():
        return None
    text = value.strip()
    if not re.fullmatch(r"-?\d{1,9}", text):
        raise SnapshotFormatError(f"{column} is not a whole number: {value!r}")
    return int(text)


def volume_unit(column: str) -> str:
    """Return the source's unit for a PDQ volume column."""
    return PDQ_VOLUME_FIELDS[column].unit


def _table_member(archive: zipfile.ZipFile, table: str) -> str:
    """Find a PDQ table name (optional .dsv) in an open ZipFile."""
    if not isinstance(archive, zipfile.ZipFile) or not isinstance(table, str):
        raise TypeError("expected an open ZIP and a PDQ table name")
    wanted = table.upper().removesuffix(".DSV")
    if not re.fullmatch(r"[A-Z0-9_]+", wanted):
        raise ValueError("invalid PDQ table name")
    for name in archive.namelist():
        if Path(name).stem.upper() == wanted:
            return name
    raise KeyError(f"PDQ archive has no table {table}")


def iter_pdq_rows(
    archive_path: Path | str,
    table: str,
    columns: Sequence[str] = (),
) -> Iterator[dict[str, str]]:
    """Stream rows of one PDQ table as text dicts, one row at a time.

    The members are up to 12.8 GB uncompressed, so nothing is read whole.
    Accept a ZIP path (Path or text), a table name (optional .dsv) and a
    sequence of column names. Names use letters, digits and underscores.
    Omit columns or pass an empty sequence for all columns. Validate row
    widths, lease keys and required months before selecting columns.
    Field-cycle rows require FIELD_NO as exactly eight ASCII digits,
    including any leading zeros (PDQ manual PDF pp. 12 and 30).
    """
    with zipfile.ZipFile(Path(archive_path)) as archive:
        member = _table_member(archive, table)
        name = Path(member).stem.upper()
        lease = name == LEASE_TABLE
        field = name == FIELD_TABLE
        # PDQ manual PDF pp. 9 and 14 require the combined month. The field
        # and district tables (pp. 11-12) allow it to be blank.
        month_required = lease or name == "OG_COUNTY_CYCLE_DATA_TABLE"
        validator = TexasDataValidator()
        columns = _checked_texts(columns, re.compile(r"[A-Za-z0-9_]+"), "column")
        with archive.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
            reader = csv.reader(text, delimiter=PDQ_DELIMITER, quoting=csv.QUOTE_NONE)
            header = next(reader, [])
            _refuse_duplicate_columns(header, member)
            required = set(columns)
            if lease:
                required.update(PDQLoader.DSV_LEASE_FIELD_MAPPING)
            if field:
                required.add("FIELD_NO")
            if month_required:
                required.add("CYCLE_YEAR_MONTH")
            dated = "CYCLE_YEAR_MONTH" in header
            if dated:
                required.update(_MONTH_PARTS)
            missing = required.difference(header)
            if missing:
                raise SnapshotFormatError(
                    f"{member} lacks columns: {', '.join(sorted(missing))}"
                )
            index = {name: position for position, name in enumerate(header)}
            wanted = list(columns) if columns else header
            for line_no, row in enumerate(reader, start=2):
                if not row:
                    continue
                if len(row) != len(header):
                    raise SnapshotFormatError(
                        f"{member} line {line_no}: {len(row)} fields, "
                        f"header has {len(header)}"
                    )
                if field and not _FIELD_NO.fullmatch(row[index["FIELD_NO"]]):
                    raise SnapshotFormatError(
                        f"{member} line {line_no}: invalid FIELD_NO (expected 8 digits)"
                    )
                if lease:
                    # PDQ manual p. 14. DISTRICT_NO is the internal numeric ID,
                    # distinct from the alphanumeric DISTRICT_NAME.
                    number = row[index["LEASE_NO"]].strip()
                    district = row[index["DISTRICT_NO"]].strip()
                    code = row[index["OIL_GAS_CODE"]].strip()
                    if code not in ("O", "G"):
                        raise SnapshotFormatError(
                            f"{member} line {line_no}: invalid OIL_GAS_CODE"
                        )
                    if district not in _DISTRICT_NUMBERS or (
                        district == "07" and code != "O"
                    ):
                        raise SnapshotFormatError(
                            f"{member} line {line_no}: invalid DISTRICT_NO"
                        )
                    if not (
                        number.isascii()
                        and len(number) <= 6
                        and validator.validate_lease_number(number)[0]
                    ):
                        raise SnapshotFormatError(
                            f"{member} line {line_no}: invalid LEASE_NO"
                        )
                if dated:
                    row[index["CYCLE_YEAR_MONTH"]] = _row_month(
                        row, index, f"{member} line {line_no}", required=month_required
                    )
                yield {name: row[index[name]] for name in wanted}


_MONTH_PARTS = ("CYCLE_YEAR", "CYCLE_MONTH")
_CYCLE_YEAR = re.compile(r"[0-9]{4}")
_CYCLE_MONTH = re.compile(r"[0-9]{1,2}")


def _refuse_duplicate_columns(header: Sequence[str], member: str) -> None:
    """A repeated column name would be read once but summed twice."""
    seen: set[str] = set()
    repeated = sorted({name for name in header if name in seen or seen.add(name)})
    if repeated:
        raise SnapshotFormatError(f"{member} repeats columns: {', '.join(repeated)}")


def _row_month(
    row: Sequence[str], index: Mapping[str, int], where: str, *, required: bool
) -> str:
    """Validate a width-checked DSV row against its header and table schema.

    Year and month must form a valid YYYYMM. Only a nullable combined
    month may be filled from the parts. A supplied value must match.
    """
    year = row[index["CYCLE_YEAR"]].strip()
    number = row[index["CYCLE_MONTH"]].strip()
    month = f"{year}{number.zfill(2)}"
    if not (
        _CYCLE_YEAR.fullmatch(year)
        and _CYCLE_MONTH.fullmatch(number)
        and YYYYMM_PATTERN.fullmatch(month)
    ):
        raise SnapshotFormatError(f"{where}: invalid CYCLE_YEAR or CYCLE_MONTH")
    combined = row[index["CYCLE_YEAR_MONTH"]].strip()
    if required and not combined:
        raise SnapshotFormatError(f"{where}: missing CYCLE_YEAR_MONTH")
    if combined and combined != month:
        raise SnapshotFormatError(
            f"{where}: CYCLE_YEAR or CYCLE_MONTH disagrees with CYCLE_YEAR_MONTH"
        )
    return month


def pdq_header(archive_path: Path | str, table: str) -> list[str]:
    """Read the header from a ZIP path and PDQ table name (optional .dsv).

    A header that repeats a column name raises ``SnapshotFormatError``.
    """
    with zipfile.ZipFile(Path(archive_path)) as archive:
        member = _table_member(archive, table)
        with archive.open(member) as raw:
            first = io.TextIOWrapper(raw, encoding="latin-1").readline()
    header = first.rstrip("\r\n").split(PDQ_DELIMITER)
    _refuse_duplicate_columns(header, member)
    return header


def pdq_date_range(archive_path: Path | str) -> dict[str, str]:
    """Return the single row of ``GP_DATE_RANGE_CYCLE_DATA_TABLE``.

    Accept a ZIP path. The three required months must be valid YYYYMM
    values (PDQ manual p. 8). Extract dates are nullable.
    """
    rows = iter_pdq_rows(archive_path, "GP_DATE_RANGE_CYCLE_DATA_TABLE")
    row = next(rows, None)
    if row is None:
        raise SnapshotFormatError("PDQ archive has an empty date-range table")
    if next(rows, None) is not None:
        raise SnapshotFormatError("PDQ archive has multiple date-range records")
    record = {key: value.strip() for key, value in row.items()}
    for column in _RANGE_MONTHS:
        if not YYYYMM_PATTERN.fullmatch(record.get(column, "")):
            raise SnapshotFormatError(
                f"invalid or missing {column} in date-range table"
            )
    if record[_RANGE_MONTHS[0]] > record[_RANGE_MONTHS[1]]:
        raise SnapshotFormatError(
            "oldest production month exceeds newest production month"
        )
    return record


def field_month_volumes(
    archive_path: Path | str,
    field_numbers: Iterable[str],
    months: Iterable[str],
) -> dict[tuple[str, str], dict[str, int | None]]:
    """Return field-level volumes from ``OG_FIELD_CYCLE_DATA_TABLE``.

    Keys are ``(FIELD_NO, CYCLE_YEAR_MONTH)``; values hold oil and condensate
    in BBL and casinghead and gas-well gas in MCF, as published. A field is
    reported by district, so one month can have several rows; if any of
    them leaves a volume blank (the manual allows null volumes) that
    volume's sum is unknown and is ``None``, never a partial sum.

    Accept a ZIP path (Path or text) and two iterables of text. Each field
    number must have eight ASCII digits. Each month must be a valid YYYYMM.
    Refuse invalid field identifiers in the source before selecting rows.
    """
    fields = set(_checked_texts(field_numbers, _FIELD_NO, "field number"))
    wanted_months = set(_checked_texts(months, YYYYMM_PATTERN, "month (YYYYMM)"))
    volume_columns = (
        "FIELD_OIL_PROD_VOL",
        "FIELD_CSGD_PROD_VOL",
        "FIELD_GAS_PROD_VOL",
        "FIELD_COND_PROD_VOL",
    )
    result: dict[tuple[str, str], dict[str, int | None]] = {}
    rows = iter_pdq_rows(
        archive_path,
        FIELD_TABLE,
        ("FIELD_NO", "FIELD_NAME", "CYCLE_YEAR_MONTH", *volume_columns),
    )
    for row in rows:
        if (
            row["FIELD_NO"] not in fields
            or row["CYCLE_YEAR_MONTH"] not in wanted_months
        ):
            continue
        key = (row["FIELD_NO"], row["CYCLE_YEAR_MONTH"])
        totals = result.setdefault(key, {column: 0 for column in volume_columns})
        for column in volume_columns:
            value = parse_volume(column, row[column])
            previous = totals[column]
            totals[column] = (
                None if value is None or previous is None else previous + value
            )
    return result


def _checked_texts(values: Iterable[str], pattern: re.Pattern[str], label: str):
    if isinstance(values, (str, bytes)):
        raise TypeError(f"{label}s must be a collection of text, not one text")
    checked = []
    for item in values:
        if not isinstance(item, str):
            raise TypeError(f"{label} must be text, not {type(item).__name__}")
        if not pattern.fullmatch(item):
            raise ValueError(f"{label} is malformed: {item!r}")
        checked.append(item)
    return checked


def _iso_mtime(path: Path) -> str:
    stamp = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def _count_lines(stream: io.BufferedIOBase) -> int:
    count = 0
    last = b""
    while chunk := stream.read(16 * 1024 * 1024):
        count += chunk.count(b"\n")
        last = chunk[-1:]
    if last and last != b"\n":
        count += 1
    return count


def _count_data_rows(stream: io.BufferedIOBase) -> int:
    """Count non-blank lines after the header in an unchecked binary member."""
    if not isinstance(stream, io.BufferedIOBase):
        raise TypeError("expected a binary PDQ member stream")
    count = 0
    carry = b""
    while chunk := stream.read(16 * 1024 * 1024):
        parts = (carry + chunk.replace(b"\r", b"")).split(b"\n")
        carry = parts.pop()
        count += len(parts) - parts.count(b"")
    return count + (1 if carry else 0)


def _pdq_inventory(
    path: Path, count_rows: bool, check_tables: bool = False
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Inspect a ZIP Path. Python bool flags select counts and extra checks."""
    if not isinstance(count_rows, bool) or not isinstance(check_tables, bool):
        raise TypeError("count_rows and check_tables must be bools")
    checked = (LEASE_TABLE,) if count_rows else ()
    if check_tables:
        checked = CHECKED_TABLES
    checks = []
    tables = []
    if not isinstance(path, Path):
        raise TypeError("path must be a PDQ archive Path")
    with zipfile.ZipFile(path) as archive:
        for info in sorted(archive.infolist(), key=lambda item: item.filename):
            with archive.open(info) as raw:
                header = raw.readline().decode("latin-1").rstrip("\r\n")
                try:
                    member_date = datetime(*info.date_time)
                except ValueError as exc:
                    # A damaged central directory can hold an impossible date.
                    raise zipfile.BadZipFile(
                        f"{info.filename}: invalid member date ({exc})"
                    ) from exc
                entry: dict[str, Any] = {
                    "table": Path(info.filename).stem,
                    "uncompressed_bytes": info.file_size,
                    "member_date": member_date.strftime("%Y-%m-%dT%H:%M:%S"),
                    "columns": header.split(PDQ_DELIMITER),
                }
                if count_rows and entry["table"] not in checked:
                    entry["data_rows"] = _count_data_rows(raw)
            if entry["table"] == LEASE_TABLE and not checked:
                try:
                    first = next(iter_pdq_rows(path, LEASE_TABLE), None)
                    entry["has_data_rows"] = first is not None
                    if first is not None:
                        for column in PDQLoader.DSV_LEASE_FIELD_MAPPING:
                            if column in PDQ_VOLUME_FIELDS:
                                parse_volume(column, first[column])
                except SnapshotFormatError as exc:
                    entry["row_problem"] = str(exc)
            entry["volume_units"] = {
                column: PDQ_VOLUME_FIELDS[column].unit
                for column in entry["columns"]
                if column in PDQ_VOLUME_FIELDS
            }
            tables.append(entry)
    # One pass per checked table supplies both the count and the measurements.
    by_name = {entry["table"]: entry for entry in tables}
    for name in checked:
        try:
            check = check_pdq_table(path, name)
        except (KeyError, SnapshotFormatError) as exc:
            check = {"table": name, "problem": str(exc.args[0])}
        else:
            if count_rows and name in by_name:
                by_name[name]["data_rows"] = check["rows"]
            elif name == LEASE_TABLE and name in by_name:
                by_name[name]["has_data_rows"] = check["rows"] > 0
        checks.append(check)
    result: dict[str, Any] = {"tables": tables, "date_range": {}}
    try:
        result["date_range"] = pdq_date_range(path)
    except (KeyError, SnapshotFormatError) as exc:
        # An empty archive or a missing/empty date-range table is reported
        # (module_status turns it into an error), not raised.
        result["date_range_problem"] = str(exc.args[0] if exc.args else exc)
    return result, checks


_MODIFIED_DT = WELLBORE_COLUMNS.index("MODIFIED_DT")


def _record_day(value: str) -> str | None:
    """``01-DEC-20 03.11.10.000000 AM`` -> ``2020-12-01``."""
    try:
        return datetime.strptime(value[:9], "%d-%b-%y").date().isoformat()
    except ValueError:
        return None


def _wellbore_inventory(path: Path, count_rows: bool) -> dict[str, Any]:
    """Rows of the wellbore CSV (observed: no header), checked against 59 fields.

    ``newest_modified_dt`` is the newest record date inside the file: a
    file fetched today can still hold an old extract.
    """
    width = len(WELLBORE_COLUMNS)
    rows = 0
    widths: dict[int, int] = {}
    bad_api = 0
    newest: str | None = None
    first_fields = 0
    with path.open("r", encoding="latin-1", newline="") as stream:
        for row in csv.reader(stream):
            rows += 1
            if rows == 1:
                first_fields = len(row)
            widths[len(row)] = widths.get(len(row), 0) + 1
            if len(row) == width:
                if not _API8.fullmatch(row[2]):
                    bad_api += 1
                day = _record_day(row[_MODIFIED_DT])
                if day and (newest is None or day > newest):
                    newest = day
            if not count_rows:
                break
    result: dict[str, Any] = {
        "header_row": False,
        "columns_expected": width,
        "first_row_fields": first_fields,
    }
    if count_rows:
        result.update(
            {
                "csv_rows": rows,
                "rows_with_59_fields": widths.get(width, 0),
                "row_widths": {str(k): v for k, v in sorted(widths.items())},
                "rows_with_api_not_8_digits": bad_api,
                "newest_modified_dt": newest,
            }
        )
    return result


def _plain_file(path: Path, root: Path, count_rows: bool) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "path": path.relative_to(root).as_posix(),
        "bytes": path.stat().st_size,
        "modified_utc": _iso_mtime(path),
    }
    if count_rows and path.suffix.lower() == ".dat":
        with path.open("rb") as stream:
            entry["lines"] = _count_lines(stream)
    return entry


def _manifest_summary(root: Path) -> dict[str, dict[str, Any]]:
    """Read manifests under a snapshot directory Path, matching PDQ to the local ZIP.

    Prefer SHA-256, then byte size. Only use legacy downloads without either
    field when no production download records an identity. A manifest that
    is not a JSON object (empty, cut short by an interrupted refresh, null,
    not UTF-8) could be the production download, so it is listed under
    ``unreadable`` and production identity is not established.
    """
    production = []
    newest: dict[str, dict[str, Any]] = {}
    if not isinstance(root, Path):
        raise TypeError("root must be a snapshot directory Path")
    manifest_dir = root / "manifests"
    if not manifest_dir.is_dir():
        return newest
    unreadable = []
    for path in sorted(manifest_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            payload = None
        if not isinstance(payload, dict):
            unreadable.append(path.name)
            continue
        source_id = payload.get("source_id")
        if not source_id:
            continue
        record = {
            "manifest": path.name,
            "status": payload.get("status"),
            "retrieved_at": payload.get("retrieved_at"),
            "byte_size": payload.get("byte_size"),
            "checksum_sha256": payload.get("checksum_sha256"),
            "refresh_cadence": payload.get("refresh_cadence"),
            "artifacts": len(payload.get("artifacts") or []),
            "error": "present" if payload.get("error") else None,
        }
        if source_id == "production_pdq" and record["status"] == "downloaded":
            production.append(record)
            continue
        previous = newest.get(source_id)
        if previous is None or (
            record["status"] == "downloaded"
            and (
                previous["status"] != "downloaded"
                or (record["retrieved_at"] or "") > (previous["retrieved_at"] or "")
            )
        ):
            newest[source_id] = record

    if unreadable:
        newest["unreadable"] = {"manifests": unreadable}
        newest.pop("production_pdq", None)
        return newest
    archive = root / PDQ_ARCHIVE_RELATIVE
    if not production or not archive.is_file():
        return newest
    size = archive.stat().st_size
    # A weaker record must not override or rescue a demonstrated mismatch.
    for key in ("checksum_sha256", "byte_size"):
        identified = [r for r in production if r[key] is not None]
        if identified:
            production = identified
            break
    digest = None
    latest = None
    for record in production:
        expected_size = record["byte_size"]
        if expected_size is not None:
            if type(expected_size) is not int or expected_size != size:
                continue
        expected = record["checksum_sha256"]
        if expected is not None:
            if not isinstance(expected, str):
                continue
            # Stream the archive at most once, even with many download manifests.
            if digest is None:
                checksum = hashlib.sha256()
                with archive.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        checksum.update(chunk)
                digest = checksum.hexdigest()
            if expected.lower() != digest:
                continue
        timestamp = record["retrieved_at"]
        if not isinstance(timestamp, str):
            continue
        try:
            day = _day(timestamp)
        except ValueError:
            continue
        if day is not None and (latest is None or day > latest):
            newest["production_pdq"] = record
            latest = day
    return newest


SOURCE_FOLDERS: dict[str, Path] = {
    "production_pdq": Path("raw/production/pdq"),
    "wellbore_query": Path("raw/wellbore/query"),
    "drilling_permits": Path("raw/permits/drilling"),
    "completion_data": Path("raw/completions"),
    "well_gis_layers": Path("raw/gis/wells"),
    "pipeline_gis_layers": Path("raw/gis/pipelines"),
}


def build_inventory(
    root: Path | str | None = None,
    count_rows: bool = True,
    *,
    check_tables: bool = False,
) -> dict[str, Any]:
    """Describe a local snapshot: files, dates, record counts and tables.

    All paths in the result are relative to the snapshot folder, so the
    result can be published without naming a machine. Accept a directory
    path or nonempty path text (None uses the configured root) and a Python
    bool for each flag. Counting validates all leases. check_tables adds
    district, field and completion checks. With both off, probe one lease.
    """
    if not isinstance(count_rows, bool) or not isinstance(check_tables, bool):
        raise TypeError("count_rows and check_tables must be bools")
    checks = []
    if isinstance(root, str) and not root.strip():
        raise ValueError("root must not be blank")
    base = resolve_raw_root(root)
    if not base.is_dir():
        raise FileNotFoundError(f"Texas RRC snapshot folder not found: {base}")
    sources: dict[str, Any] = {}
    for source_id, relative in SOURCE_FOLDERS.items():
        folder = base / relative
        files = (
            sorted(p for p in folder.glob("*") if p.is_file())
            if folder.is_dir()
            else []
        )
        entry: dict[str, Any] = {
            "folder": relative.as_posix(),
            "file_count": len(files),
            "bytes": sum(p.stat().st_size for p in files),
            "oldest_file_utc": min((_iso_mtime(p) for p in files), default=None),
            "newest_file_utc": max((_iso_mtime(p) for p in files), default=None),
        }
        if len(files) <= 5:
            entry["files"] = [_plain_file(p, base, count_rows) for p in files]
        # Open only the file each source is saved as, never "the first file":
        # a stray file (``.DS_Store``, a partial download) must not be read.
        pdq_archive = base / PDQ_ARCHIVE_RELATIVE
        wellbore_csv = base / relative / WELLBORE_CSV_NAME
        if source_id == "production_pdq" and pdq_archive.is_file():
            try:
                entry["pdq"], checks = _pdq_inventory(
                    pdq_archive, count_rows, check_tables
                )
            except (
                zipfile.BadZipFile,
                EOFError,
                zlib.error,
                csv.Error,
                OSError,
                RuntimeError,
            ) as exc:
                # Both the header scan and the streamed checks can detect damage.
                detail = exc.strerror if isinstance(exc, OSError) else str(exc)
                entry["pdq"] = {
                    "archive_problem": f"PDQ_DSV.zip: {detail or type(exc).__name__}"
                }
        if source_id == "wellbore_query" and wellbore_csv.is_file():
            entry["wellbore"] = _wellbore_inventory(wellbore_csv, count_rows)
        sources[source_id] = entry
    return {
        "schema": "texas_rrc_raw_inventory/1",
        "snapshot_root": "texas_rrc (path withheld; set WED_TEXAS_RRC_ROOT)",
        "pdq_manual": {"url": PDQ_MANUAL_URL, "sha256": PDQ_MANUAL_SHA256},
        "wellbore_manual": {
            "url": WELLBORE_MANUAL_URL,
            "sha256": WELLBORE_MANUAL_SHA256,
        },
        "sources": sources,
        "manifests": _manifest_summary(base),
        "rows_counted": count_rows,
        "checks": checks,
    }


def production_record_count(inventory: Mapping[str, Any]) -> int | None:
    """Lease-month production rows (``OG_LEASE_CYCLE_DATA_TABLE``)."""
    pdq = inventory.get("sources", {}).get("production_pdq", {}).get("pdq", {})
    for table in pdq.get("tables", []):
        if table["table"] == "OG_LEASE_CYCLE_DATA_TABLE":
            return table.get("data_rows")
    return None


CHECKED_TABLES = (
    "OG_DISTRICT_CYCLE_DATA_TABLE",
    FIELD_TABLE,
    "OG_WELL_COMPLETION_DATA_TABLE",
    "OG_LEASE_CYCLE_DATA_TABLE",
)


def check_pdq_table(archive_path: Path | str, table: str) -> dict[str, Any]:
    """Read every row of one table and check it against the manual.

    Accept a ZIP path and PDQ table name (optional .dsv). An empty table
    has unknown totals. Count negative and blank volumes separately.
    A column's ``sum`` is ``None`` (unknown) when any
    of its values is blank or not a whole number: never a partial sum. In
    ``OG_WELL_COMPLETION_DATA_TABLE`` every county code and unique number
    pair must form an 8-digit RRC API.
    """
    header = pdq_header(archive_path, table)
    volumes = [column for column in header if column in PDQ_VOLUME_FIELDS]
    has_api = {"API_COUNTY_CODE", "API_UNIQUE_NO"} <= set(header)
    columns = tuple(volumes) + (("API_COUNTY_CODE", "API_UNIQUE_NO") if has_api else ())
    rows = 0
    stats = {column: {"blank": 0, "negative": 0, "not_whole": 0} for column in volumes}
    sums = {column: 0 for column in volumes}
    api_bad = 0
    api_seen: set[str] = set()
    api_duplicates = 0
    for row in iter_pdq_rows(archive_path, table, columns):
        rows += 1
        for column in volumes:
            try:
                value = parse_volume(column, row[column])
            except SnapshotFormatError:
                stats[column]["not_whole"] += 1
                continue
            if value is None:
                stats[column]["blank"] += 1
            else:
                if value < 0:
                    stats[column]["negative"] += 1
                sums[column] += value
        if has_api:
            try:
                api = rrc_api_number(row["API_COUNTY_CODE"], row["API_UNIQUE_NO"])
            except SnapshotFormatError:
                api_bad += 1
            else:
                if api in api_seen:
                    api_duplicates += 1
                api_seen.add(api)
    result: dict[str, Any] = {
        "table": table,
        "rows": rows,
        "volumes": {
            column: {
                **stats[column],
                "sum": (
                    sums[column]
                    if rows
                    and stats[column]["blank"] == 0
                    and stats[column]["not_whole"] == 0
                    else None
                ),
                "unit": volume_unit(column),
            }
            for column in volumes
        },
    }
    if has_api:
        result["api"] = {
            "invalid": api_bad,
            "distinct": len(api_seen),
            "repeated_rows": api_duplicates,
        }
    return result


# RRC data-sets page (read 2026-12-29): the PDQ dump is updated on the "Last
# Saturday each month". Two last Saturdays are 28 or 35 days apart, so the
# snapshot is overdue once it is more than 35 days old.
PDQ_REFRESH_INTERVAL_DAYS = 35


def _day(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


_DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


def snapshot_freshness(
    raw_files_date: str | None,
    as_of: str,
    interval_days: int = PDQ_REFRESH_INTERVAL_DAYS,
) -> tuple[str, int | None]:
    """Return (``fresh``/``stale``/``missing``/``unavailable``, age in days).

    Never ``fresh`` when the raw files are older than the interval. A
    date-only ``as_of`` (``YYYY-MM-DD``) is the whole UTC day: a snapshot
    retrieved at any time that day is in time for it, with age 0. The age is
    the whole days from the retrieval to 00:00 UTC of ``as_of``, never below
    0. A snapshot retrieved after ``as_of`` (after the end of a date-only
    day) cannot describe that day: the result is ``unavailable`` with the
    (negative) age.

    Accepted input: ``raw_files_date`` ISO 8601 text or ``None``; ``as_of``
    non-empty ISO 8601 text; ``interval_days`` a whole number >= 0 (``int``
    or a NumPy integer). Booleans, ``np.timedelta64``, floats, NaN, None for
    ``as_of``, datetime and complex values raise ``TypeError``; empty or
    malformed text raises ``ValueError``.
    """
    if raw_files_date is not None and not isinstance(raw_files_date, str):
        raise TypeError("raw_files_date must be ISO 8601 text or None")
    if not isinstance(as_of, str):
        raise TypeError("as_of must be ISO 8601 text")
    if not as_of.strip():
        raise ValueError("as_of must not be empty")
    if not isinstance(interval_days, (int, np.integer)) or isinstance(
        interval_days, (bool, np.bool_, np.timedelta64)
    ):
        raise TypeError("interval_days must be a whole number of days")
    if interval_days < 0:
        raise ValueError("interval_days must not be negative")
    report_day = _day(as_of)
    files_day = _day(raw_files_date)
    if files_day is None:
        return "missing", None
    age = (report_day - files_day).days
    if _DATE_ONLY.fullmatch(as_of):
        # A date-only report day ends at 00:00 UTC of the next day.
        too_late = files_day >= report_day + timedelta(days=1)
    else:
        too_late = files_day > report_day
    if too_late:
        return "unavailable", age
    age = max(age, 0)
    return ("fresh" if age <= interval_days else "stale"), age


def _lease_table_problem(inventory: Mapping[str, Any]) -> str | None:
    """Check a build_inventory mapping for loader columns and evidence of rows.

    A counted lease table needs a positive Python or NumPy integer. A quick
    inventory needs an explicit true result from its first-row probe. A
    counted inventory needs a complete lease volume check. A damaged ZIP,
    invalid months or a failed check prevent publication as fresh.
    """
    if not isinstance(inventory, Mapping):
        raise TypeError("inventory must be a build_inventory mapping")
    pdq = inventory["sources"]["production_pdq"].get("pdq")
    if pdq is None:
        return None
    if pdq.get("archive_problem"):
        return pdq["archive_problem"]
    table = next(
        (t for t in pdq.get("tables", []) if t.get("table") == LEASE_TABLE), None
    )
    if table is None:
        return f"{LEASE_TABLE} not in PDQ_DSV.zip"
    # Check column presence only. A blank volume in a data row is valid.
    valid, errors = TexasDataValidator().validate_schema(
        dict.fromkeys(table.get("columns", []), True),
        {"required": PDQLoader.DSV_LEASE_FIELD_MAPPING},
    )
    if not valid:
        return f"{LEASE_TABLE}: {', '.join(errors)}"
    if "row_problem" in table:
        return table["row_problem"]
    if pdq.get("date_range_problem"):
        return pdq["date_range_problem"]
    # Saved inventories may predate the checks made while reading the ZIP.
    dates = pdq.get("date_range", {})
    for column in _RANGE_MONTHS:
        value = dates.get(column)
        if not isinstance(value, str) or not YYYYMM_PATTERN.fullmatch(value):
            return f"invalid or missing {column} in date-range table"
    if dates[_RANGE_MONTHS[0]] > dates[_RANGE_MONTHS[1]]:
        return "oldest production month exceeds newest production month"
    check = next(
        (c for c in inventory.get("checks", []) if c.get("table") == LEASE_TABLE),
        None,
    )
    if check is not None:
        if check.get("problem"):
            return f"{LEASE_TABLE} check: {check['problem']}"
        volumes = check.get("volumes", {})
        required = PDQLoader.DSV_LEASE_FIELD_MAPPING.keys() & PDQ_VOLUME_FIELDS.keys()
        if not required.issubset(volumes):
            return f"{LEASE_TABLE} check lacks required volumes"
        bad = sorted(c for c in required if volumes[c].get("not_whole") != 0)
        if bad:
            return f"{LEASE_TABLE} check: malformed volumes in {', '.join(bad)}"
        if "data_rows" in table and check.get("rows") != table["data_rows"]:
            return f"{LEASE_TABLE} check disagrees with the row count"
    elif inventory.get("rows_counted"):
        return f"{LEASE_TABLE} has no volume check"
    if "data_rows" in table:
        rows = table["data_rows"]
        if (
            not isinstance(rows, (int, np.integer))
            or isinstance(rows, (bool, np.timedelta64))
            or rows <= 0
        ):
            return f"{LEASE_TABLE} has no data rows"
    elif table.get("has_data_rows") is not True:
        return f"{LEASE_TABLE} has no data rows"
    return None


def module_status(inventory: Mapping[str, Any], as_of: str) -> dict[str, Any]:
    """Return ``_metadata.json`` and ``manifest.json`` payloads for the scorecard.

    The dates are the raw files' own dates, never the time this ran.
    ``success`` needs a ``downloaded`` production manifest and the
    ``PDQ_DSV.zip`` archive on disk holding ``OG_LEASE_CYCLE_DATA_TABLE``
    with a usable first row in a quick inventory and a complete lease
    check in a counted inventory. A reported field table problem,
    missing production or an unmatched manifest gives
    ``error`` and ``missing``. A snapshot retrieved after ``as_of`` is
    ``unavailable`` and also ``error``.

    Accepted input: ``inventory`` as ``build_inventory`` returns it;
    ``as_of`` ISO 8601 text (checked by ``snapshot_freshness``).
    """
    production_problem = _lease_table_problem(inventory)
    for check in inventory.get("checks", []):
        if check.get("table") == FIELD_TABLE:
            production_problem = production_problem or check.get("problem")
    unreadable = inventory.get("manifests", {}).get("unreadable")
    if unreadable and production_problem is None:
        production_problem = "unreadable download manifests: " + ", ".join(
            unreadable["manifests"]
        )
    pdq_source = inventory["sources"]["production_pdq"]
    pdq_manifest = inventory.get("manifests", {}).get("production_pdq", {})
    archive_present = "pdq" in pdq_source and production_problem is None
    downloaded = pdq_manifest.get("status") == "downloaded"
    retrieved = pdq_manifest.get("retrieved_at") if downloaded else None
    # The manifest's retrieval time survives a copy; a file time may not.
    raw_files_date = retrieved if archive_present else None
    date_range = pdq_source.get("pdq", {}).get("date_range", {})
    newest_month = (
        date_range.get("NEWEST_PROD_CYCLE_YEAR_MONTH") if archive_present else None
    )
    status, age = snapshot_freshness(raw_files_date, as_of)
    records = production_record_count(inventory)
    total_bytes = sum(item["bytes"] for item in inventory["sources"].values())
    file_count = sum(item["file_count"] for item in inventory["sources"].values())
    metadata = {
        "module": "texas_rrc",
        "last_refresh": retrieved,
        "record_count": records,
        "record_count_basis": "data rows of OG_LEASE_CYCLE_DATA_TABLE in PDQ_DSV.zip",
        "file_count": file_count,
        "total_size_bytes": total_bytes,
        "source_url": DATA_SETS_PAGE_URL,
    }
    manifest = {
        "module": "texas_rrc",
        "status": "success" if status in ("fresh", "stale") else "error",
        "last_success_ts": retrieved,
        "raw_files_date": raw_files_date,
        "refresh_interval_days": PDQ_REFRESH_INTERVAL_DAYS,
        "refresh_interval_basis": "PDQ dump: last Saturday each month (RRC data-sets page)",
        "newest_production_month": (
            f"{newest_month[:4]}-{newest_month[4:]}" if newest_month else None
        ),
        "source_extract_date": date_range.get("OIL_EXTRACT_DATE"),
        "production_archive_present": "pdq" in pdq_source,
        "production_table_problem": production_problem,
        "freshness_status": status,
        "age_days": age,
        "as_of": as_of,
        "record_count": records,
    }
    return {"metadata": metadata, "manifest": manifest}


def write_module_status(
    inventory: Mapping[str, Any],
    output_dir: Path | str,
    as_of: str,
) -> dict[str, Path]:
    """Write ``raw_inventory.json``, ``_metadata.json`` and ``manifest.json``.

    Refused (``ValueError``) when rows were not counted: the files would
    replace the published record count with ``null``.
    """
    if inventory.get("rows_counted") is not True:
        raise ValueError("write_module_status needs an inventory with rows counted")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    status = module_status(inventory, as_of)
    paths = {
        "inventory": out / "raw_inventory.json",
        "metadata": out / "_metadata.json",
        "manifest": out / "manifest.json",
    }
    payloads = {
        "inventory": inventory,
        "metadata": status["metadata"],
        "manifest": status["manifest"],
    }
    for key, path in paths.items():
        path.write_text(
            json.dumps(payloads[key], indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return paths


__all__ = [
    "CHECKED_TABLES",
    "check_pdq_table",
    "DATA_SETS_PAGE_URL",
    "PDQ_REFRESH_INTERVAL_DAYS",
    "module_status",
    "snapshot_freshness",
    "write_module_status",
    "FieldDefinition",
    "PDQ_IDENTIFIER_FIELDS",
    "PDQ_MANUAL_URL",
    "PDQ_VOLUME_FIELDS",
    "SnapshotFormatError",
    "WELLBORE_COLUMNS",
    "WELLBORE_FIELD_NOTES",
    "WELLBORE_MANUAL_URL",
    "api10_from_rrc",
    "build_inventory",
    "field_month_volumes",
    "iter_pdq_rows",
    "parse_volume",
    "pdq_date_range",
    "pdq_header",
    "production_record_count",
    "resolve_raw_root",
    "rrc_api_number",
    "volume_unit",
]
