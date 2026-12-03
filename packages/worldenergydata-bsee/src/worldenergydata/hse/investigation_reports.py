"""BSEE district investigation reports (Form BSEE-2010): coded causes against investigator findings.

A district investigation report repeats the incident workbook's cause check boxes (block 9) and
adds the investigator's own text: findings (block 17), probable causes (block 18) and
contributing causes (block 19). This module reads the text of one report, as produced by
``pdftotext -layout``, into those parts, so the coded boxes can be set beside what the
investigator wrote. It reads no PDF and fetches nothing.

Defence layers follow the Swiss cheese model used across the HSE series: ``individual`` (one
person's action, attention or protective equipment), ``team`` (crew communication, supervision
and coordination on site, the crew's own hazard analysis), ``company`` (procedures, planning,
training, management of change, contractor oversight, management systems) and ``equipment``
(failure, design, maintenance or condition of equipment). A report may name several layers or
none; the labels are readings of blocks 18 and 19 and are supplied by the caller.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

DEFENCE_LAYERS = ("individual", "team", "company", "equipment")

REPORT_CAUSES = {  # block 9 label -> incident workbook cause field
    "EQUIPMENT FAILURE": "equipment_failure",
    "HUMAN ERROR": "human_error",
    "EXTERNAL DAMAGE": "external_damage",
    "SLIP/TRIP/FALL": "slip_trip_fall",
    "WEATHER RELATED": "weather",
    "LEAK": "leak",
    "UPSET H2O TREATING": "upset_h2o",
    "OVERBOARD DRILLING FLUID": "overboard_fluid",
    "OTHER": "other_cause",
}

_NOISE = re.compile(
    r"^\s*(?:(?:MMS|BSEE) - FORM 2010.*|EV2010R.*|PAGE:\s*\d+\s+OF\s+\d+.*|For Public Release\s*"
    r"|\d{2}-[A-Z]{3}-\d{4}\s*)$"
)
_BLOCKS = (
    ("findings", r"17\.\s*INVESTIGATION FINDINGS:"),
    ("probable", r"18\.\s*LIST THE PROBABLE CAUSE\(S\) OF ACCIDENT:"),
    ("contributing", r"19\.\s*LIST THE CONTRIBUTING CAUSE\(S\) OF ACCIDENT:"),
    ("additional", r"20\.\s*LIST THE ADDITIONAL INFORMATION:"),
)


@dataclass(frozen=True)
class InvestigationReport:
    occurred: date
    time: str
    causes: frozenset[str] = field(default_factory=frozenset)
    findings: str = ""
    probable: str = ""
    contributing: str = ""

    @property
    def year(self) -> int:
        return self.occurred.year

    @property
    def cause_text(self) -> str:
        """Blocks 18 and 19: the text a defence-layer reading is made from."""
        return "\n".join(part for part in (self.probable, self.contributing) if part)


def _clean(text: str) -> str:
    lines = [line.rstrip() for line in text.splitlines() if not _NOISE.match(line)]
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _block_9(text: str) -> frozenset[str]:
    start = re.search(
        r"\b(?:8|9)\.\s*CAUSE:", text
    )  # block 8 on forms before 2018, block 9 after
    end = re.search(r"\b(?:9|10)\.\s*WATER DEPTH", text)
    if not start or not end or end.start() <= start.end():
        raise ValueError("No cause block (9) in report text")
    found = set()
    labels = "|".join(
        re.escape(k) for k in sorted(REPORT_CAUSES, key=len, reverse=True)
    )
    for line in text[start.end() : end.start()].splitlines():
        match = re.search(rf"\bX\s+({labels})\s*$", line)
        if match:
            found.add(REPORT_CAUSES[match.group(1)])
    return frozenset(found)


def parse_report_text(text: str) -> InvestigationReport:
    """Read one report's text into its date, block 9 causes and blocks 17 to 19.

    Raises ValueError when the date, the cause block or the findings block is missing, so a
    report that is not a Form BSEE-2010 cannot pass as one with no causes.
    """
    block_1 = re.search(
        r"1\.\s*OCCURRED(.{0,400})", text, re.DOTALL
    )  # the value may sit on the next line
    when = block_1 and re.search(r"(\d{1,2}-[A-Za-z]{3}-\d{4})", block_1.group(1))
    if not when:
        raise ValueError("No occurrence date in report text")
    occurred = datetime.strptime(when.group(1).title(), "%d-%b-%Y").date()
    hour = re.search(r"TIME:\s*(\d{3,4})", block_1.group(1))
    positions = []
    for name, pattern in _BLOCKS:
        match = re.search(pattern, text)
        if match:
            positions.append((match.start(), match.end(), name))
    if not any(name == "findings" for _, _, name in positions):
        raise ValueError("No findings block (17) in report text")
    positions.sort()
    parts = {}
    for i, (_, body_start, name) in enumerate(positions):
        body_end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        parts[name] = _clean(text[body_start:body_end])
    return InvestigationReport(
        occurred=occurred,
        time=hour.group(1) if hour else "",
        causes=_block_9(text),
        findings=parts.get("findings", ""),
        probable=parts.get("probable", ""),
        contributing=parts.get("contributing", ""),
    )


def layer_counts(
    keys: Iterable[str], labels: Mapping[str, Iterable[str]]
) -> dict[str, int]:
    """Reports naming each defence layer; a report naming several counts once in each.

    Every key must carry a label set (possibly empty); an unknown layer raises.
    """
    counts = {layer: 0 for layer in DEFENCE_LAYERS}
    counts["none_named"] = 0
    for key in keys:
        if key not in labels:
            raise KeyError(f"No defence-layer label for {key}")
        named = set(labels[key])
        unknown = named - set(DEFENCE_LAYERS)
        if unknown:
            raise ValueError(f"Unknown defence layer(s) {sorted(unknown)} for {key}")
        for layer in named:
            counts[layer] += 1
        if not named:
            counts["none_named"] += 1
    return counts


def silent_share_by_year(
    records: Iterable, years: Iterable[int]
) -> dict[int, dict[str, float]]:
    """Per year: incidents, incidents with no coded cause, and that share.

    ``records`` are incident workbook records with ``year`` and ``coded_cause``
    (``worldenergydata.hse.incident_review.IncidentRecord``).
    """
    table = {y: {"incidents": 0, "no_coded_cause": 0} for y in years}
    for record in records:
        if record.year in table:
            table[record.year]["incidents"] += 1
            table[record.year]["no_coded_cause"] += not record.coded_cause
    for row in table.values():
        if not row["incidents"]:
            raise ValueError("A year with no incidents has no share")
        row["share"] = row["no_coded_cause"] / row["incidents"]
    return table
