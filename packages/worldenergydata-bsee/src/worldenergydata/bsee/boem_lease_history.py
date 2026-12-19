"""Lease ownership and assignment history from the BOEM raw lease files (#1927).

``lease_history("MC", 252)`` or ``lease_history("G28148")`` returns one row per
dated event for every lease on the block (or for the one lease), in date order:
lease effective date and sale, every owner share with effective and approval
dates, operator designations, segregations, other serial-register remarks,
status with expiry or termination date, and the BOEM deepwater field code and
nickname.

Every row names the raw member it came from (``source_file``), the 1-based data
record in that member (``source_record``, header excluded) and the member's
SHA-256 (``source_sha256``). Rows built by joining a second record (a company
name or an owner-group share) list that record in ``joined_records``.

The source is a directory holding either the four BOEM archives
(``LeaseOwnerRawData.zip``, ``SerialRegRawData.zip``, ``LABRawData.zip``,
``DeepQualRawData.zip``, as written by
:func:`worldenergydata.bsee.boem_lease_fetch.fetch_boem_lease_archives`) or the
extracted members laid out as ``<Archive>/<member>.txt``. Members that are
absent are skipped and reported by :meth:`BoemLeaseSource.missing_members`.

Decoding is strict Windows-1252 (the observed source encoding). Rows are taken
as the source gives them: owners from different tables are not merged, and a
``1/1/1900`` date, used upstream as a placeholder, is returned as missing.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

# Version of the row semantics of :func:`lease_history`. Bump when a change
# alters which rows are returned or what a column means.
LEASE_HISTORY_VERSION = "1.0.0"

# Expected header of every member this module reads, in source order.
MEMBER_COLUMNS: dict[str, tuple[str, ...]] = {
    "LeaseOwnerRawData/mv_lease_owners_main.txt": (
        "LEASE_NUMBER", "MMS_COMPANY_NUM", "BUS_ASC_NAME", "ASGN_STATUS_CODE",
        "OWNER_ALIQUOT_CD", "SN_LSE_OWNER", "ASSGN_APRV_DATE", "MMS_STRT_DATE",
        "ASSGN_TERM_DATE", "OWNER_GROUP_CODE", "ASSIGNMENT_PCT", "ASSGN_EFF_DATE",
        "LEASE_NUM",
    ),
    "SerialRegRawData/mv_serreg_companies.txt": (
        "MMS_COMPANY_NUM", "MMS_START_DATE", "BUS_ASC_NAME",
    ),
    "SerialRegRawData/mv_serreg_leases.txt": (
        "LEASE_NUMBER", "LEASE_EFF_DATE", "LEASE_EXPT_EXPIR", "LEASE_STATUS_CD",
        "ROYALTY_RATE", "SN_TRACTS_FK", "SALE_NUMBER", "CURRENT_AREA",
        "INITIAL_AREA", "RENT_PER_UNIT", "BROBIDAMOUNT", "BROBIDPERUNIT",
        "BROSNBID", "SALE_DATE", "DESCRIPTION", "SYS_MEAS_FLAG",
    ),
    "SerialRegRawData/mv_serreg_lease_owners.txt": (
        "LEASE_NUMBER", "SEELEASEFILE", "ASSIGNMENTPERCENTAGE", "ASGNEDAPPRDATE",
        "OWNER_ALIQUOT_CD", "ASGN_EFF_DATE", "MMS_START_DATE", "MMS_COMPANY_NUM",
    ),
    "SerialRegRawData/mv_serreg_lease_owner_assigns.txt": (
        "SN_OWNER_GRP_FK", "MMS_COMPANY_NUM", "MMS_START_DATE", "ASSIGNMENT_PCT",
    ),
    "SerialRegRawData/mv_serreg_lease_owner_groups.txt": (
        "LEASE_NUMBER", "ASGN_APRV_DATE", "SN_OWNER_GRP", "ASGN_EFF_DATE",
        "OWNER_ALQT_DESC",
    ),
    "SerialRegRawData/mv_serreg_lease_owner_remarks.txt": (
        "OWNER_ALIQUOT_CD", "ASGN_EFF_DATE", "MMS_COMPANY_NUM", "ASGN_APRV_DATE",
        "LEASE_NUMBER", "MMS_START_DATE", "ASSIGNMENT_PCT", "OWNER_ALQT_DESC",
        "ALIQUOT_AREA",
    ),
    "SerialRegRawData/mv_serreg_remarks.txt": (
        "LEASE_NUMBER", "RMK_ORDR", "REMARK_DATE", "REMARK",
    ),
    "LABRawData/mv_lease_area_block.txt": (
        "LEASE_NUMBER", "AREA_CODE", "BLOCK_NUM", "LEASE_STATUS_CD",
        "LEASE_EFF_DATE", "LEASE_EXPIR_DATE", "BLK_MAX_WTR_DPTH",
    ),
    "DeepQualRawData/mv_deep_water_field_leases.txt": (
        "FLD_NICK_NAME", "LEASE_NUMBER", "AREA_CODE", "BLOCK_NUMBER",
        "FLD_AVG_WTR_DPTH", "BUS_ASC_NAME", "FIELD_NAME_CODE", "FLD_DISCVR_DATE",
        "FLD_FIRST_PROD", "LEASE_QLFY_DATE", "FIRST_PROD_DATE", "FLD_LSE_EXPIR_DT",
    ),
}  # fmt: skip

COLUMNS = [
    "lease_number", "area_code", "block_number", "event_date", "event",
    "assignee", "company_number", "share_pct", "aliquot", "effective_date",
    "approval_date", "end_date", "status", "sale_number", "sale_date",
    "related_leases", "field_name_code", "field_nickname", "detail",
    "source_file", "source_record", "source_sha256", "joined_records",
]  # fmt: skip

_EVENT_ORDER = {
    "lease_effective": 0,
    "owner": 1,
    "operator_designation": 2,
    "segregation": 3,
    "remark": 4,
    "deepwater_field": 5,
    "expired": 6,
    "terminated": 6,
    "relinquished": 6,
    "status": 7,
}
_ENDED_STATUS = {"EXPIR": "expired", "TERMIN": "terminated", "RELINQ": "relinquished"}
_PLACEHOLDER_DATES = {date(1900, 1, 1)}
_LEASE_RE = re.compile(r"^(?:OCS[- ]?)?([A-Z]?)0*(\d{1,6})$")
_LEASE_IN_TEXT_RE = re.compile(r"\b(?:OCS[- ]?)?([GN])[- ]?(\d{4,5})\b")
_OPERATOR_RE = re.compile(
    r"\bdesignat\w*\s+(?P<name>.+?)\s+as\s+(?:the\s+)?(?:new\s+)?operator",
    re.IGNORECASE | re.DOTALL,
)
_SEGREGATION_RE = re.compile(r"segregat", re.IGNORECASE)


@dataclass(frozen=True)
class SourceRow:
    """One raw data record with its location."""

    member: str
    ordinal: int
    values: dict[str, str]


def normalize_lease_number(value: str) -> str:
    """Return the BOEM lease number, e.g. ``"OCS-G 28148"`` -> ``"G28148"``.

    Numbers without a letter prefix are Gulf of America leases and get ``G``.
    """
    text = re.sub(r"\s+", "", str(value).upper())
    match = _LEASE_RE.match(text)
    if not match:
        raise ValueError(f"Not a BOEM lease number: {value!r}")
    prefix, number = match.groups()
    return f"{prefix or 'G'}{int(number):05d}"


def parse_date(raw: str | None) -> date | None:
    """Parse ``M/D/YYYY`` with an optional time; blank or ``1/1/1900`` is None."""
    text = (raw or "").strip()
    if not text:
        return None
    day = text.split(" ", 1)[0]
    try:
        parsed = datetime.strptime(day, "%m/%d/%Y").date()
    except ValueError as error:
        raise ValueError(f"Unrecognized BOEM date: {raw!r}") from error
    return None if parsed in _PLACEHOLDER_DATES else parsed


def parse_percent(raw: str | None) -> float | None:
    """Parse ``"  33.33334 %"`` or ``"20"``; blank is None."""
    text = (raw or "").replace("%", "").strip()
    if not text:
        return None
    value = float(text)
    if not 0 <= value <= 100:
        raise ValueError(f"Assignment percentage outside 0-100: {raw!r}")
    return value


def _block(raw: str | None) -> int | None:
    text = (raw or "").strip()
    return int(text) if text.isdigit() else None


class BoemLeaseSource:
    """Read and index the BOEM lease members found under ``root``."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        if not self.root.is_dir():
            raise FileNotFoundError(f"BOEM lease source directory not found: {root}")
        self._rows: dict[str, list[SourceRow] | None] = {}
        self._digests: dict[str, str] = {}
        self._by_lease: dict[str, dict[str, list[SourceRow]]] = {}

    # -- raw access -----------------------------------------------------------
    def _raw_bytes(self, member: str) -> bytes | None:
        extracted = self.root / member
        if extracted.is_file():
            return extracted.read_bytes()
        archive_name, file_name = member.split("/", 1)
        archive = self.root / f"{archive_name}.zip"
        if not archive.is_file():
            return None
        with zipfile.ZipFile(archive) as bundle:
            matches = [
                name
                for name in bundle.namelist()
                if name.rsplit("/", 1)[-1].lower() == file_name.lower()
            ]
            if not matches:
                return None
            if len(matches) > 1:
                raise ValueError(f"{archive.name} holds {file_name} more than once")
            return bundle.read(matches[0])

    def rows(self, member: str) -> list[SourceRow] | None:
        """All data records of ``member``, or None when the member is absent."""
        if member not in self._rows:
            raw = self._raw_bytes(member)
            if raw is None:
                self._rows[member] = None
            else:
                self._digests[member] = hashlib.sha256(raw).hexdigest()
                self._rows[member] = list(read_member(member, raw))
        return self._rows[member]

    def digest(self, member: str) -> str | None:
        self.rows(member)
        return self._digests.get(member)

    def missing_members(self) -> list[str]:
        return [m for m in MEMBER_COLUMNS if self.rows(m) is None]

    def by_lease(self, member: str) -> dict[str, list[SourceRow]]:
        if member not in self._by_lease:
            index: dict[str, list[SourceRow]] = defaultdict(list)
            for row in self.rows(member) or []:
                lease = row.values.get("LEASE_NUMBER", "").strip()
                if lease:
                    index[lease].append(row)
            self._by_lease[member] = dict(index)
        return self._by_lease[member]

    # -- lookups --------------------------------------------------------------
    def leases_on_block(self, area_code: str, block: int | str) -> list[str]:
        """Lease numbers BOEM lists on the block (LAB, then DeepQual)."""
        area = area_code.strip().upper()
        number = int(str(block).strip())
        found: set[str] = set()
        for member, area_key, block_key in (
            ("LABRawData/mv_lease_area_block.txt", "AREA_CODE", "BLOCK_NUM"),
            (
                "DeepQualRawData/mv_deep_water_field_leases.txt",
                "AREA_CODE",
                "BLOCK_NUMBER",
            ),
        ):
            for row in self.rows(member) or []:
                values = row.values
                if (
                    values[area_key].strip().upper() == area
                    and _block(values[block_key]) == number
                ):
                    found.add(values["LEASE_NUMBER"].strip())
        return sorted(found)


def read_member(member: str, raw: bytes) -> Iterable[SourceRow]:
    """Decode strict cp1252, check the header, and yield every data record."""
    expected = MEMBER_COLUMNS[member]
    text = raw.decode("cp1252")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = tuple(next(reader))
    except StopIteration as error:
        raise ValueError(f"{member} is empty") from error
    if header != expected:
        raise ValueError(f"{member} header changed: {header!r}")
    for ordinal, record in enumerate(reader, 1):
        if len(record) != len(expected):
            raise ValueError(
                f"{member} record {ordinal} has {len(record)} fields, "
                f"expected {len(expected)}"
            )
        yield SourceRow(member, ordinal, dict(zip(expected, record)))


class _Builder:
    """Turn the indexed members into history rows for one lease."""

    def __init__(self, source: BoemLeaseSource) -> None:
        self.source = source
        self._companies: dict[str, list[tuple[date | None, SourceRow]]] | None = None
        self._assigns: dict[str, list[SourceRow]] | None = None

    def companies(self) -> dict[str, list[tuple[date | None, SourceRow]]]:
        if self._companies is None:
            index: dict[str, list[tuple[date | None, SourceRow]]] = defaultdict(list)
            for row in (
                self.source.rows("SerialRegRawData/mv_serreg_companies.txt") or []
            ):
                start = parse_date(row.values["MMS_START_DATE"])
                index[row.values["MMS_COMPANY_NUM"].strip()].append((start, row))
            for entries in index.values():
                entries.sort(key=lambda item: item[0] or date.min)
            self._companies = dict(index)
        return self._companies

    def assigns(self) -> dict[str, list[SourceRow]]:
        if self._assigns is None:
            index: dict[str, list[SourceRow]] = defaultdict(list)
            for row in (
                self.source.rows("SerialRegRawData/mv_serreg_lease_owner_assigns.txt")
                or []
            ):
                index[row.values["SN_OWNER_GRP_FK"].strip()].append(row)
            self._assigns = dict(index)
        return self._assigns

    def company_name(
        self, number: str, on: date | None
    ) -> tuple[str | None, str | None]:
        """Company name in force on ``on`` (latest start on or before it)."""
        entries = self.companies().get(number.strip())
        if not entries:
            return None, None
        chosen = entries[0][1]
        for start, row in entries:
            if on is None or start is None or start <= on:
                chosen = row
        return chosen.values["BUS_ASC_NAME"].strip(), _ref(chosen)

    def row(self, origin: SourceRow, lease: str, event: str, **fields: Any) -> dict:
        record = dict.fromkeys(COLUMNS)
        record.update(
            lease_number=lease,
            event=event,
            source_file=origin.member,
            source_record=origin.ordinal,
            source_sha256=self.source.digest(origin.member),
        )
        record.update(fields)
        return record

    def build(self, lease: str) -> list[dict]:
        out: list[dict] = []
        source = self.source

        for row in source.by_lease("SerialRegRawData/mv_serreg_leases.txt").get(
            lease, []
        ):
            v = row.values
            out.append(
                self.row(
                    row,
                    lease,
                    "lease_effective",
                    event_date=parse_date(v["LEASE_EFF_DATE"]),
                    effective_date=parse_date(v["LEASE_EFF_DATE"]),
                    end_date=parse_date(v["LEASE_EXPT_EXPIR"]),
                    status=v["LEASE_STATUS_CD"].strip() or None,
                    sale_number=v["SALE_NUMBER"].strip() or None,
                    sale_date=parse_date(v["SALE_DATE"]),
                    detail=(
                        "Primary term ends on end_date"
                        if v["LEASE_EXPT_EXPIR"].strip()
                        else None
                    ),
                )
            )

        for row in source.by_lease("SerialRegRawData/mv_serreg_lease_owners.txt").get(
            lease, []
        ):
            v = row.values
            effective = parse_date(v["ASGN_EFF_DATE"])
            number = v["MMS_COMPANY_NUM"].strip()
            name = v["SEELEASEFILE"].strip()
            joined = None
            if not name or name.upper() == "SEE LEASE FILE":
                name, joined = self.company_name(number, effective)
            out.append(
                self.row(
                    row,
                    lease,
                    "owner",
                    event_date=effective,
                    assignee=name,
                    company_number=number or None,
                    share_pct=parse_percent(v["ASSIGNMENTPERCENTAGE"]),
                    aliquot=v["OWNER_ALIQUOT_CD"].strip() or None,
                    effective_date=effective,
                    approval_date=parse_date(v["ASGNEDAPPRDATE"]),
                    joined_records=joined,
                )
            )

        for row in source.by_lease("LeaseOwnerRawData/mv_lease_owners_main.txt").get(
            lease, []
        ):
            v = row.values
            effective = parse_date(v["ASSGN_EFF_DATE"])
            out.append(
                self.row(
                    row,
                    lease,
                    "owner",
                    event_date=effective,
                    assignee=v["BUS_ASC_NAME"].strip() or None,
                    company_number=v["MMS_COMPANY_NUM"].strip() or None,
                    share_pct=parse_percent(v["ASSIGNMENT_PCT"]),
                    aliquot=v["OWNER_ALIQUOT_CD"].strip() or None,
                    effective_date=effective,
                    approval_date=parse_date(v["ASSGN_APRV_DATE"]),
                    end_date=parse_date(v["ASSGN_TERM_DATE"]),
                    status=v["ASGN_STATUS_CODE"].strip() or None,
                )
            )

        for row in source.by_lease(
            "SerialRegRawData/mv_serreg_lease_owner_remarks.txt"
        ).get(lease, []):
            v = row.values
            effective = parse_date(v["ASGN_EFF_DATE"])
            number = v["MMS_COMPANY_NUM"].strip()
            name, joined = self.company_name(number, effective)
            out.append(
                self.row(
                    row,
                    lease,
                    "owner",
                    event_date=effective,
                    assignee=name,
                    company_number=number or None,
                    share_pct=parse_percent(v["ASSIGNMENT_PCT"]),
                    aliquot=v["OWNER_ALIQUOT_CD"].strip() or None,
                    effective_date=effective,
                    approval_date=parse_date(v["ASGN_APRV_DATE"]),
                    detail=_clean(v["OWNER_ALQT_DESC"]),
                    joined_records=joined,
                )
            )

        for group in source.by_lease(
            "SerialRegRawData/mv_serreg_lease_owner_groups.txt"
        ).get(lease, []):
            g = group.values
            effective = parse_date(g["ASGN_EFF_DATE"])
            for share in self.assigns().get(g["SN_OWNER_GRP"].strip(), []):
                number = share.values["MMS_COMPANY_NUM"].strip()
                name, company_ref = self.company_name(number, effective)
                refs = [_ref(share)] + ([company_ref] if company_ref else [])
                out.append(
                    self.row(
                        group,
                        lease,
                        "owner",
                        event_date=effective,
                        assignee=name,
                        company_number=number or None,
                        share_pct=parse_percent(share.values["ASSIGNMENT_PCT"]),
                        effective_date=effective,
                        approval_date=parse_date(g["ASGN_APRV_DATE"]),
                        detail=_clean(g["OWNER_ALQT_DESC"]),
                        joined_records="; ".join(refs),
                    )
                )

        for row in source.by_lease("SerialRegRawData/mv_serreg_remarks.txt").get(
            lease, []
        ):
            out.append(self._remark(row, lease))

        for row in source.by_lease("LABRawData/mv_lease_area_block.txt").get(lease, []):
            v = row.values
            status = v["LEASE_STATUS_CD"].strip() or None
            event = _ENDED_STATUS.get(status or "", "status")
            ended = parse_date(v["LEASE_EXPIR_DATE"])
            out.append(
                self.row(
                    row,
                    lease,
                    event,
                    event_date=ended if event != "status" else None,
                    effective_date=parse_date(v["LEASE_EFF_DATE"]),
                    end_date=ended,
                    status=status,
                    detail=(
                        None
                        if event != "status"
                        else "Status at retrieval; the source gives no status date"
                    ),
                )
            )

        for row in source.by_lease(
            "DeepQualRawData/mv_deep_water_field_leases.txt"
        ).get(lease, []):
            v = row.values
            qualified = parse_date(v["LEASE_QLFY_DATE"])
            out.append(
                self.row(
                    row,
                    lease,
                    "deepwater_field",
                    event_date=qualified,
                    end_date=parse_date(v["FLD_LSE_EXPIR_DT"]),
                    field_name_code=v["FIELD_NAME_CODE"].strip() or None,
                    field_nickname=v["FLD_NICK_NAME"].strip() or None,
                    detail=_join_detail(
                        ("company", v["BUS_ASC_NAME"]),
                        ("discovered", v["FLD_DISCVR_DATE"]),
                        ("field first production", v["FLD_FIRST_PROD"]),
                        ("lease qualified", v["LEASE_QLFY_DATE"]),
                        ("lease first production", v["FIRST_PROD_DATE"]),
                    ),
                )
            )

        self._fill_lease_attributes(lease, out)
        return out

    def _remark(self, row: SourceRow, lease: str) -> dict:
        v = row.values
        text = _clean(v["REMARK"]) or ""
        event, assignee, related = "remark", None, None
        operator = _OPERATOR_RE.search(text)
        if _SEGREGATION_RE.search(text):
            event = "segregation"
            others = sorted(
                {f"{p}{int(n):05d}" for p, n in _LEASE_IN_TEXT_RE.findall(text)}
                - {lease}
            )
            related = ", ".join(others) or None
        elif operator:
            event = "operator_designation"
            assignee = re.sub(r"\s+", " ", operator.group("name")).strip(" ,.")
        return self.row(
            row,
            lease,
            event,
            event_date=parse_date(v["REMARK_DATE"]),
            assignee=assignee,
            related_leases=related,
            detail=text,
        )

    def _fill_lease_attributes(self, lease: str, out: list[dict]) -> None:
        lab = self.source.by_lease("LABRawData/mv_lease_area_block.txt").get(lease)
        deep = self.source.by_lease(
            "DeepQualRawData/mv_deep_water_field_leases.txt"
        ).get(lease)
        area = block = code = nickname = None
        if lab:
            area = lab[0].values["AREA_CODE"].strip() or None
            block = _block(lab[0].values["BLOCK_NUM"])
        if deep:
            area = area or deep[0].values["AREA_CODE"].strip() or None
            block = (
                block if block is not None else _block(deep[0].values["BLOCK_NUMBER"])
            )
            code = deep[0].values["FIELD_NAME_CODE"].strip() or None
            nickname = deep[0].values["FLD_NICK_NAME"].strip() or None
        for record in out:
            record["area_code"] = area
            record["block_number"] = block
            record["field_name_code"] = record["field_name_code"] or code
            record["field_nickname"] = record["field_nickname"] or nickname


def _ref(row: SourceRow) -> str:
    return f"{row.member}:{row.ordinal}"


def _clean(text: str | None) -> str | None:
    """Collapse whitespace (including cp1252 no-break spaces) for display."""
    if text is None:
        return None
    cleaned = re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()
    return cleaned or None


def _join_detail(*pairs: tuple[str, str]) -> str | None:
    parts = [f"{label} {value.strip()}" for label, value in pairs if value.strip()]
    return "; ".join(parts) or None


def _sort_key(record: dict) -> tuple:
    when = record["event_date"]
    return (
        when is None,
        when or date.max,
        record["lease_number"],
        _EVENT_ORDER.get(record["event"], 9),
        record["source_file"],
        record["source_record"],
    )


def lease_history(
    area_or_lease: str,
    block: int | str | None = None,
    *,
    source: BoemLeaseSource | str | Path,
) -> pd.DataFrame:
    """Ownership and assignment timeline of a lease, or of every lease on a block.

    Call as ``lease_history("MC", 252, source=root)`` for a block or
    ``lease_history("G28148", source=root)`` for one lease. ``source`` is a
    :class:`BoemLeaseSource` or a directory accepted by it. Rows are in date
    order; undated rows (current status) come last. Raises ``LookupError`` when
    no member mentions the block or lease.
    """
    src = source if isinstance(source, BoemLeaseSource) else BoemLeaseSource(source)
    if block is None:
        leases = [normalize_lease_number(area_or_lease)]
    else:
        leases = src.leases_on_block(area_or_lease, block)
        if not leases:
            raise LookupError(
                f"No lease found on {area_or_lease.upper()} {block} in {src.root}"
            )
    builder = _Builder(src)
    records = [record for lease in leases for record in builder.build(lease)]
    if not records:
        raise LookupError(f"No record found for lease {leases[0]} in {src.root}")
    records.sort(key=_sort_key)
    frame = pd.DataFrame.from_records(records, columns=COLUMNS)
    frame["block_number"] = frame["block_number"].astype("Int64")
    frame["share_pct"] = frame["share_pct"].astype("Float64")
    frame["source_record"] = frame["source_record"].astype("int64")
    return frame


def current_owners(history: pd.DataFrame) -> pd.DataFrame:
    """Rows of ``lease_owners_main`` still current (status ``C``, no end date)."""
    mask = (
        (history["event"] == "owner")
        & (history["source_file"] == "LeaseOwnerRawData/mv_lease_owners_main.txt")
        & (history["status"] == "C")
        & history["end_date"].isna()
    )
    return history.loc[mask].reset_index(drop=True)
