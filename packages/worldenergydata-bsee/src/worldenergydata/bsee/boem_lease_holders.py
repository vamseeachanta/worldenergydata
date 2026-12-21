"""Dated lease holders, and the 100 % interest check, from the BOEM raw files.

Two source tables list owners:

* ``LeaseOwnerRawData/mv_lease_owners_main.txt`` lists only the present owners.
  Its termination date is blank on every record, so it says nothing about who
  held the lease before the assignment it shows.
* ``SerialRegRawData/mv_serreg_lease_owner_remarks.txt`` lists, for every
  assignment, the full set of owners after it, with effective and approval dates.

This module replays the second table in approval order to give the holders of a
lease on a date and the dates each one held its share. The first table is used
only to confirm the set that is still open at retrieval.

Nothing is inferred. Where the records do not settle the owners on a date, the
answer is ``not_determinable`` with the reason and no holder.

``python -m worldenergydata.bsee.boem_lease_holders <run folder>`` prints the
interest check over every lease in a retrieval run.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import groupby
from typing import Any

from worldenergydata.bsee.boem_lease_history import (
    BoemLeaseSource,
    SourceRow,
    _Builder,
    _clean,
    parse_date,
    parse_percent,
)

DATED_MEMBER = "SerialRegRawData/mv_serreg_lease_owner_remarks.txt"
PRESENT_MEMBER = "LeaseOwnerRawData/mv_lease_owners_main.txt"
STATUS_MEMBER = "LABRawData/mv_lease_area_block.txt"
REGISTER_MEMBER = "SerialRegRawData/mv_serreg_leases.txt"
HOLDER_MEMBERS = (DATED_MEMBER, PRESENT_MEMBER, STATUS_MEMBER, REGISTER_MEMBER)

# Shares are published to five decimals; 0.01 covers rounding over many owners.
SHARE_TOLERANCE = 0.01
WHOLE_LEASE = "1"
_ENDED = {"EXPIR", "TERMIN", "RELINQ", "CANCEL", "CONSOL"}
_NOT_ISSUED = {"REJECT", "NO-ISS", "NO-EXE"}


@dataclass(frozen=True)
class OwnerSet:
    """The owners of one portion of a lease after one assignment."""

    aliquot: str
    effective: date | None
    approved: datetime | None
    rows: tuple[SourceRow, ...]

    @property
    def total(self) -> float:
        return _total(self.rows)

    @property
    def description(self) -> str | None:
        return _clean(self.rows[0].values["OWNER_ALQT_DESC"])

    @property
    def wording(self) -> str:
        return re.sub(r"[^A-Z0-9]", "", (self.description or "").upper())


@dataclass
class _Interval:
    """A span of dates over which the recorded owners do not change."""

    start: date
    sets: list[OwnerSet] = field(default_factory=list)
    problem: str | None = None


def _total(rows: Any) -> float:
    return sum(parse_percent(r.values["ASSIGNMENT_PCT"]) or 0.0 for r in rows)


def _adds_up(total: float) -> bool:
    return abs(total - 100) <= SHARE_TOLERANCE


def _approval(raw: str) -> datetime | None:
    """Approval date with its time part, which orders same-day approvals."""
    day = parse_date(raw)
    if day is None:
        return None
    text = raw.strip()
    if " " not in text:
        return datetime(day.year, day.month, day.day)
    return datetime.strptime(text, "%m/%d/%Y %I:%M:%S %p")


def owner_sets(source: BoemLeaseSource, lease: str) -> list[OwnerSet]:
    """Every dated owner set of ``lease``, in approval order."""
    grouped: dict[tuple, list[SourceRow]] = defaultdict(list)
    for row in source.by_lease(DATED_MEMBER).get(lease, []):
        v = row.values
        key = (
            v["OWNER_ALIQUOT_CD"].strip(),
            parse_date(v["ASGN_EFF_DATE"]),
            _approval(v["ASGN_APRV_DATE"]),
        )
        grouped[key].append(row)
    sets = [OwnerSet(*key, tuple(rows)) for key, rows in grouped.items()]
    return sorted(
        sets,
        key=lambda s: (
            s.approved or datetime.min,
            s.effective or date.min,
            s.aliquot,
        ),
    )


def _sets_on(sets: list[OwnerSet], on: date) -> tuple[list[OwnerSet], str | None]:
    """Owner sets in force on ``on``, one per portion, or why they are unclear."""
    if not any(s.effective <= on for s in sets):
        first = min(s.effective for s in sets)
        return [], f"the first dated owner record is effective {first}"
    state: dict[str, OwnerSet] = {}
    seen: set[str] = set()
    problem = None
    for approved, group in groupby(sets, key=lambda s: s.approved.date()):
        batch = list(group)
        current = [s for s in batch if s.effective <= on]
        letters = {s.aliquot for s in batch} - {WHOLE_LEASE}
        before = {a: s for a, s in state.items() if a != WHOLE_LEASE}
        named = {s.aliquot for s in current}
        if current and (WHOLE_LEASE in named or named >= set(before)):
            problem = None  # this approval restates every portion
        if letters - seen and 0 < len(current) < len(batch):
            problem = (
                f"the division into portions approved {approved} takes effect "
                "on more than one date"
            )
        seen = letters | (set() if WHOLE_LEASE in {s.aliquot for s in batch} else seen)
        for time, same in groupby(current, key=lambda s: s.approved):
            codes = {s.aliquot for s in same}
            if WHOLE_LEASE in codes and len(codes) > 1:
                problem = (
                    f"the approval of {time.date()} lists owners both for the "
                    "whole lease and for a portion of it"
                )
        redrawn = any(
            s.aliquot in before and s.wording != before[s.aliquot].wording
            for s in current
        )
        if redrawn and WHOLE_LEASE not in named and not named >= set(before):
            problem = (
                f"the approval of {approved} redraws one portion and does not "
                "restate the others"
            )
        for s in current:
            if s.aliquot == WHOLE_LEASE:
                state = {WHOLE_LEASE: s}
            else:
                state.pop(WHOLE_LEASE, None)
                state[s.aliquot] = s
    if problem:
        return [], problem
    if len(state) == 1 and WHOLE_LEASE not in state:
        return [], (
            f"owners are listed for portion {next(iter(state))} only, not for the "
            "rest of the lease"
        )
    for chosen in state.values():
        for other in sets:
            same_ground = chosen.aliquot == other.aliquot or WHOLE_LEASE in (
                chosen.aliquot,
                other.aliquot,
            )
            if (
                same_ground
                and other.effective > on
                and other.approved < chosen.approved
            ):
                return [], (
                    f"the assignment effective {chosen.effective} was approved "
                    f"after the one effective {other.effective}, so the record "
                    "does not show the owners between those dates"
                )
    return [state[a] for a in sorted(state)], None


def _shares(rows: Any) -> set[tuple[str, float]]:
    return {
        (
            r.values["MMS_COMPANY_NUM"].strip(),
            round(parse_percent(r.values["ASSIGNMENT_PCT"]) or 0.0, 5),
        )
        for r in rows
    }


class LeaseHolders:
    """Holders over time of one lease, from the members in ``source``."""

    def __init__(self, source: BoemLeaseSource, lease: str) -> None:
        self.source = source
        self.lease = lease
        self._builder = _Builder(source)
        self.refusal: tuple[str, str] | None = None
        self.start: date | None = None
        self.end: date | None = None
        self.intervals: list[_Interval] = []
        self._build()

    def _refuse(self, status: str, message: str) -> None:
        self.refusal = (status, message)

    def _build(self) -> None:
        src, lease = self.source, self.lease
        absent = [m for m in HOLDER_MEMBERS if src.rows(m) is None]
        if absent:
            return self._refuse(
                "not_determinable", f"source file missing: {', '.join(absent)}"
            )
        lab = [r.values for r in src.by_lease(STATUS_MEMBER).get(lease, [])]
        register = [r.values for r in src.by_lease(REGISTER_MEMBER).get(lease, [])]
        status = {v["LEASE_STATUS_CD"].strip() for v in lab or register}
        if status and status <= _NOT_ISSUED:
            return self._refuse("not_in_force", "the lease was never issued")
        sets = owner_sets(src, lease)
        if not sets:
            return self._refuse(
                "not_determinable", f"{DATED_MEMBER} has no owner record"
            )
        if any(s.effective is None or s.approved is None for s in sets):
            return self._refuse(
                "not_determinable",
                "an owner record of this lease has no effective or approval date, "
                "so its place in the sequence is unknown",
            )
        starts = [parse_date(v["LEASE_EFF_DATE"]) for v in register or lab]
        self.start = min((d for d in starts if d), default=None)
        if self.start is None:
            return self._refuse(
                "not_determinable", "the source gives no lease effective date"
            )
        ended = bool(status) and status <= _ENDED
        if ended:
            ends = [parse_date(v["LEASE_EXPIR_DATE"]) for v in lab]
            self.end = max((d for d in ends if d), default=None)
        points = {self.start} | {s.effective for s in sets if s.effective > self.start}
        for point in sorted(points):
            if self.end is not None and point > self.end:
                break
            found, problem = _sets_on(sets, point)
            self.intervals.append(_Interval(point, found, problem))
        last = self.intervals[-1]
        if self.end is None and last.problem is None:
            last.problem = (
                "the lease has ended but the source gives no end date"
                if ended
                else self._present_mismatch(last.sets)
            )
            if last.problem:
                last.sets = []

    def _present_mismatch(self, sets: list[OwnerSet]) -> str | None:
        """Why the open owner sets disagree with the present-owner table."""
        present: dict[str, list[SourceRow]] = defaultdict(list)
        for row in self.source.by_lease(PRESENT_MEMBER).get(self.lease, []):
            if row.values["ASGN_STATUS_CODE"].strip() == "C":
                present[row.values["OWNER_ALIQUOT_CD"].strip()].append(row)
        if {s.aliquot: _shares(s.rows) for s in sets} == {
            a: _shares(rows) for a, rows in present.items()
        }:
            return None
        return (
            "the last dated owner record differs from the present-owner table, "
            "which lists no date for the change"
        )

    # -- answers --------------------------------------------------------------
    @staticmethod
    def _key(owners: OwnerSet, row: SourceRow) -> tuple:
        v = row.values
        share = round(parse_percent(v["ASSIGNMENT_PCT"]) or 0.0, 5)
        return owners.aliquot, owners.wording, v["MMS_COMPANY_NUM"].strip(), share

    def _keys(self, index: int) -> set[tuple]:
        return {self._key(s, r) for s in self.intervals[index].sets for r in s.rows}

    def _span(self, key: tuple, index: int) -> dict[str, Any]:
        first = last = index
        while first > 0 and key in self._keys(first - 1):
            first -= 1
        while last + 1 < len(self.intervals) and key in self._keys(last + 1):
            last += 1
        start: date | None = self.intervals[first].start
        start_basis = (
            "lease effective date" if first == 0 else "assignment effective date"
        )
        if first > 0 and self.intervals[first - 1].problem:
            opening = {s.effective for s in self.intervals[first].sets if _has(s, key)}
            if start not in opening:
                start, start_basis = None, "not determinable"
        end: date | None
        if last + 1 < len(self.intervals):
            if self.intervals[last + 1].problem:
                end, end_basis = None, "not determinable"
            else:
                end, end_basis = (
                    self.intervals[last + 1].start,
                    "next assignment effective date",
                )
        elif self.end is not None:
            end, end_basis = self.end, "lease ended"
        else:
            end, end_basis = None, "present owner at retrieval"
        return {
            "start_date": start and start.isoformat(),
            "start_basis": start_basis,
            "end_date": end and end.isoformat(),
            "end_basis": end_basis,
        }

    def _holder(self, owners: OwnerSet, row: SourceRow, index: int) -> dict[str, Any]:
        number = row.values["MMS_COMPANY_NUM"].strip()
        name, name_record = self._builder.company_name(number, owners.effective)
        return {
            "assignee": name,
            "company_number": number or None,
            "share_pct": parse_percent(row.values["ASSIGNMENT_PCT"]),
            "aliquot": owners.aliquot or None,
            "aliquot_description": owners.description,
            **self._span(self._key(owners, row), index),
            "effective_date": owners.effective.isoformat(),
            "approval_date": owners.approved.date().isoformat(),
            "source_file": row.member,
            "source_record": row.ordinal,
            "source_sha256": self.source.digest(row.member),
            "joined_records": name_record,
        }

    def on(self, when: date) -> dict[str, Any]:
        """The holders on ``when``, or a status and message that says why not."""
        if self.refusal:
            return self._answer(*self.refusal)
        if when < self.start:
            return self._answer(
                "not_in_force", f"the lease took effect on {self.start}"
            )
        if self.end is not None and when > self.end:
            return self._answer("not_in_force", f"the lease ended on {self.end}")
        index = max(i for i, v in enumerate(self.intervals) if v.start <= when)
        interval = self.intervals[index]
        if interval.problem:
            return self._answer("not_determinable", interval.problem)
        holders = [self._holder(s, row, index) for s in interval.sets for row in s.rows]
        wrong = [s for s in interval.sets if not _adds_up(s.total)]
        if wrong:
            totals = ", ".join(
                f"portion {s.aliquot}: {round(s.total, 5):g} %" for s in wrong
            )
            message = f"the listed shares do not add up to 100 % ({totals})"
            return self._answer("shares_do_not_add_up", message, holders)
        return self._answer("listed", None, holders)

    def _answer(
        self, status: str, message: str | None, holders: list | None = None
    ) -> dict[str, Any]:
        if status in ("not_determinable", "not_in_force"):
            message = f"No holder is given for {self.lease}: {message}."
        elif message:
            message = f"{self.lease}: {message}; this is not a full owner list."
        return {
            "lease_number": self.lease,
            "status": status,
            "message": message,
            "holders": holders or [],
        }

    def periods(self) -> dict[str, Any]:
        """Every recorded holding with its dates, and the spans left open."""
        if self.refusal:
            return {**self._answer(*self.refusal), "gaps": []}
        holders, gaps = [], []
        for index, interval in enumerate(self.intervals):
            if interval.problem:
                after = self.intervals[index + 1 : index + 2]
                stop = after[0].start if after else self.end
                gaps.append(
                    {
                        "start_date": interval.start.isoformat(),
                        "end_date": stop and stop.isoformat(),
                        "message": interval.problem,
                    }
                )
                continue
            earlier = self._keys(index - 1) if index else set()
            for owners in interval.sets:
                for row in owners.rows:
                    if self._key(owners, row) not in earlier:
                        holders.append(self._holder(owners, row, index))
        wrong = any(not _adds_up(s.total) for v in self.intervals for s in v.sets)
        status = "shares_do_not_add_up" if wrong else "listed"
        message = "on some dates the listed shares do not add up to 100 %"
        return {
            **self._answer(status, message if wrong else None, holders),
            "gaps": gaps,
        }


def _has(owners: OwnerSet, key: tuple) -> bool:
    return any(LeaseHolders._key(owners, row) == key for row in owners.rows)


def interest_failures(source: BoemLeaseSource, lease: str) -> list[dict[str, Any]]:
    """Owner lists of ``lease`` whose shares do not add up to 100 %, with why.

    Each portion (aliquot) of each dated owner set is checked, and each portion
    of the present-owner table.
    """
    out = []
    present: dict[str, list[SourceRow]] = defaultdict(list)
    for row in source.by_lease(PRESENT_MEMBER).get(lease, []):
        if row.values["ASGN_STATUS_CODE"].strip() == "C":
            present[row.values["OWNER_ALIQUOT_CD"].strip()].append(row)
    for aliquot, rows in sorted(present.items()):
        total = _total(rows)
        if _adds_up(total):
            continue
        unique = {tuple(r.values.values()): r for r in rows}.values()
        repeated = len(unique) < len(rows) and _adds_up(_total(unique))
        out.append(
            {
                "lease_number": lease,
                "source_file": PRESENT_MEMBER,
                "aliquot": aliquot,
                "effective_date": None,
                "approval_date": None,
                "total_pct": round(total, 5),
                "reason": (
                    "source repeats identical owner records"
                    if repeated
                    else "source shares do not add up"
                ),
            }
        )
    sets = owner_sets(source, lease)
    by_day: dict[tuple, list[OwnerSet]] = defaultdict(list)
    for s in sets:
        by_day[s.aliquot, s.approved and s.approved.date()].append(s)
    for s in sets:
        if _adds_up(s.total):
            continue
        parts = [
            p
            for p in by_day[s.aliquot, s.approved and s.approved.date()]
            if not _adds_up(p.total)
        ]
        split = len(parts) > 1 and _adds_up(sum(p.total for p in parts))
        out.append(
            {
                "lease_number": lease,
                "source_file": DATED_MEMBER,
                "aliquot": s.aliquot,
                "effective_date": s.effective and s.effective.isoformat(),
                "approval_date": s.approved and s.approved.date().isoformat(),
                "total_pct": round(s.total, 5),
                "reason": (
                    "source records one owner list in parts with different dates"
                    if split
                    else "source shares do not add up"
                ),
            }
        )
    return out


def interest_report(source: BoemLeaseSource) -> dict[str, Any]:
    """Run :func:`interest_failures` over every lease that has an owner record."""
    report: dict[str, Any] = {}
    failures = []
    for member in (PRESENT_MEMBER, DATED_MEMBER):
        # A record with no lease number is in no lease's check; count it.
        report[member] = {
            "leases_checked": len(source.by_lease(member)),
            "rows_without_lease_number": source.rows_without_lease(member),
        }
    leases = set(source.by_lease(PRESENT_MEMBER)) | set(source.by_lease(DATED_MEMBER))
    for lease in sorted(leases):
        failures.extend(interest_failures(source, lease))
    for member in (PRESENT_MEMBER, DATED_MEMBER):
        mine = [f for f in failures if f["source_file"] == member]
        pairs = {(f["lease_number"], f["reason"]) for f in mine}
        report[member]["leases_failing"] = len({f["lease_number"] for f in mine})
        report[member]["leases_by_reason"] = dict(Counter(r for _, r in pairs))
    return {
        "leases_checked": len(leases),
        "leases_failing": len({f["lease_number"] for f in failures}),
        "by_table": report,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(interest_report(BoemLeaseSource(sys.argv[1])), indent=2))
