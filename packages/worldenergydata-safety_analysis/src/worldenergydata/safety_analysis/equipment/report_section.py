# ABOUTME: Fill the HSE and safety report appendix for one equipment class from the table.
# ABOUTME: Every number carries its source and retrieval date; causes are those the sources state.

"""HSE and safety report section.

``build_section`` assembles, for the equipment class of the report in hand:

1. the data used (source, records, period, retrieval date);
2. the incident history and the counts by failure mode and by stated cause;
3. two or three illustrative public cases, each cited to its investigation;
4. the lessons those investigations state, each tied to the part of the report
   that answers it.

``render_markdown`` prints it under the fixed subsection headings. The section
states only what the sources state. Where a data set gives no cause, the text
says so; it never supplies one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Optional, Sequence

from worldenergydata.safety_analysis.equipment.cases import PublicCase, cases_for
from worldenergydata.safety_analysis.equipment.classify import EquipmentFailureRow
from worldenergydata.safety_analysis.equipment.safety_alerts import (
    SafetyAlert,
    alerts_for,
)
from worldenergydata.safety_analysis.equipment.table import (
    SourceStats,
    query,
    summarise,
)
from worldenergydata.safety_analysis.equipment.taxonomy import (
    EQUIPMENT_CLASSES,
    FAILURE_MECHANISMS,
    FAILURE_MODES,
    NOT_STATED,
)

MAX_CASES = 3
UNASSIGNED = "not yet assigned"


@dataclass
class HseSection:
    equipment_class: str
    equipment_label: str
    letter: str
    summary: dict
    sources: list[SourceStats]
    records: list[EquipmentFailureRow]
    cases: list[PublicCase]
    lessons: list[dict]
    references: list[str]
    open_items: list[str] = field(default_factory=list)
    missing_data: str = ""
    alerts: list[SafetyAlert] = field(default_factory=list)
    left_out: int = 0

    def to_dict(self) -> dict:
        return {
            "equipment_class": self.equipment_class,
            "equipment_label": self.equipment_label,
            "summary": self.summary,
            "sources": [s.as_record() for s in self.sources],
            "records": [r.as_record() for r in self.records],
            "cases": [c.id for c in self.cases],
            "lessons": self.lessons,
            "references": self.references,
            "open_items": self.open_items,
            "missing_data": self.missing_data,
            "safety_alerts": [a.url for a in self.alerts],
            "onshore_records_left_out": self.left_out,
        }


def build_section(
    equipment_class: str,
    rows: Sequence[EquipmentFailureRow],
    stats: Sequence[SourceStats],
    cases: Sequence[PublicCase],
    *,
    design_links: Optional[Mapping[str, str]] = None,
    case_ids: Optional[Sequence[str]] = None,
    letter: str = "F",
    missing_data: str = "",
    alerts: Sequence[SafetyAlert] = (),
    left_out: int = 0,
) -> HseSection:
    """Assemble the section for ``equipment_class``.

    When the table holds no record for the class, every data set read is still
    listed (with zero records) and cited, and the text says what is not
    established. ``missing_data`` names the data that is missing and the issue
    raised for it; it is printed at the end of the incident history.

    ``alerts`` is the BSEE safety alert index; those whose title names the class
    are listed after the references.

    ``left_out`` is the number of onshore records of the class that an offshore
    table leaves out; the text states it.

    ``design_links`` maps ``"<case id>#<lesson number>"`` to the report section
    that answers that lesson. A lesson without a link is listed in
    ``open_items``; the section is not ready to issue until that list is empty.
    """
    if left_out < 0:
        # The text would state a negative number of records left out.
        raise ValueError(f"left_out must not be negative, got {left_out}")
    term = EQUIPMENT_CLASSES[equipment_class]
    picked = query(rows, equipment_class)
    used_sources = {r.source_id for r in picked} or {s.source_id for s in stats}
    class_cases = cases_for(list(cases), equipment_class)
    if case_ids is not None:
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("case ids must be distinct")
        by_id = {c.id: c for c in class_cases}
        unknown = [i for i in case_ids if i not in by_id]
        if unknown:
            raise ValueError(f"no case {unknown} for {equipment_class}")
        class_cases = [by_id[i] for i in case_ids]
    class_cases = class_cases[:MAX_CASES]
    links = dict(design_links or {})
    lessons, open_items = [], []
    for case in class_cases:
        for n, lesson in enumerate(case.lessons, start=1):
            key = f"{case.id}#{n}"
            answered = links.get(key)
            if not isinstance(answered, str) or not answered.strip():
                answered = UNASSIGNED
            answered = answered.strip()
            if answered == UNASSIGNED:
                open_items.append(f"lesson {key} has no design response")
            lessons.append(
                {
                    "key": key,
                    "case_id": case.id,
                    "lesson": lesson.statement,
                    "page": lesson.page,
                    "addressed_in": answered,
                }
            )
    for case in class_cases:
        if case.area_block and _case_match(case, picked) is None:
            open_items.append(
                f"case {case.id} not verified due to incomplete incident data"
            )
    if not picked:
        open_items.append("no records for this equipment class in the table")
    if len({c.id for c in class_cases}) < 2:
        open_items.append("fewer than two illustrative public cases on file")
    references = [
        f"{s.title or s.source_id}. {s.url} (read {s.retrieved})."
        for s in stats
        if s.source_id in used_sources
    ] + [c.reference() for c in class_cases]
    return HseSection(
        equipment_class=equipment_class,
        equipment_label=term.label,
        letter=letter,
        summary=summarise(picked),
        sources=[s for s in stats if s.source_id in used_sources],
        records=picked,
        cases=class_cases,
        lessons=lessons,
        references=references,
        open_items=open_items,
        missing_data=" ".join(missing_data.split()),
        alerts=alerts_for(alerts, equipment_class),
        left_out=left_out,
    )


def _table(header: Sequence[str], body: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]
    return lines


def _block(text: str) -> str:
    """Area block reduced to letters and digits, upper case."""
    return "".join(ch for ch in text.upper() if ch.isalnum())


def _case_match(
    case: PublicCase, records: Sequence[EquipmentFailureRow]
) -> Optional[bool]:
    """An incomplete incident can rule out a match only on its known fields."""
    block = _block(case.area_block)
    result: Optional[bool] = False
    for row in records:
        location = _block(row.location)
        if (row.date and row.date != case.date) or (location and location != block):
            continue
        if row.date and location:
            return True
        result = None
    return result


def _modes(joined: str) -> str:
    return "; ".join(FAILURE_MODES[m].label for m in joined.split(";"))


def render_markdown(section: HseSection, *, max_records: int = 12) -> str:
    """Render the appendix. Reference numbers [H1], [H2] ... are local to it."""
    s, L = section.summary, section.letter
    refs = {text: f"[H{i}]" for i, text in enumerate(section.references, start=1)}
    src_ref = {
        st.source_id: refs[
            f"{st.title or st.source_id}. {st.url} (read {st.retrieved})."
        ]
        for st in section.sources
    }
    out: list[str] = [f"## Appendix {L} HSE and safety", ""]
    out.append(
        "This appendix gives the public incident history for "
        f"{section.equipment_label.lower()}, the recorded failure modes and "
        "causes, and the lessons that apply to this design."
    )
    out += ["", f"### {L}.1 Data used", ""]
    out += _table(
        (
            "Source",
            "Records read",
            "Records for this equipment",
            "Period",
            "Read on",
            "Ref.",
        ),
        [
            (
                st.title or st.source_id,
                st.records_read,
                s["by_source"].get(st.source_id, 0),
                f"{st.first_date} to {st.last_date}",
                st.retrieved,
                src_ref[st.source_id],
            )
            for st in section.sources
        ],
    )
    out += [
        "",
        "The records are matched to the equipment by rules on the source's own "
        "fields. A cause is listed only where the source states it."
        + (
            f" This appendix counts offshore records only; {section.left_out:,} "
            "onshore records of the same sources are left out."
            if section.left_out
            else ""
        ),
        "",
        f"### {L}.2 Incident history",
        "",
    ]
    if s["records"]:
        all_refs = ", ".join(sorted(src_ref.values()))
        out.append(
            f"The data holds {s['records']} records whose event type names this "
            f"equipment, dated {s['first_date']} to {s['last_date']} {all_refs}. "
            f"Records with a fatality: {s['with_fatality']}; with an injury: "
            f"{s['with_injury']}; with pollution: {s['with_pollution']}."
        )
        matches = [
            _case_match(c, section.records) for c in section.cases if c.area_block
        ]
        outside = matches.count(False)
        unverified = len(section.cases) - len(matches)
        if outside:
            out.append(
                f"The count is a lower bound: {outside} of the "
                f"{len(section.cases)} cases in Section {L}.4 are not among these "
                "records by date and area block, because the event type recorded "
                "for them does not name this equipment or the data set does not "
                "hold them."
            )
        if None in matches:
            out.append(
                f"Membership is not verified for {matches.count(None)} of the "
                f"{len(section.cases)} cases because a possible matching record "
                "lacks a date or area block."
            )
        if unverified:
            out.append(
                f"For {unverified} of the {len(section.cases)} cases the area "
                "block is not on file, so whether the case is among these records "
                "is not verified."
            )
        if EQUIPMENT_CLASSES[section.equipment_class].note:
            out.append(EQUIPMENT_CLASSES[section.equipment_class].note)
        out += [""] + _table(("Decade", "Records"), list(s["by_decade"].items()))
        shown = sorted(section.records, key=lambda r: r.date, reverse=True)[
            :max_records
        ]
        out += ["", f"The {len(shown)} most recent records are listed below.", ""]
        out += _table(
            ("Date", "Location", "Event type as recorded", "Ref."),
            [
                (r.date, r.location or "not given", r.event_text, src_ref[r.source_id])
                for r in shown
            ],
        )
    else:
        out.append("The data sets read hold no record for this equipment.")
    if section.missing_data:
        out += ["", f"Missing data: {section.missing_data}"]
    out += ["", f"### {L}.3 Failure modes and stated causes", ""]
    if not s["records"]:
        out.append(
            "Not established: the data sets read hold no record for this equipment."
        )
    else:
        out += _modes_and_causes(section)
    out += _cases_lessons_references(section, refs)
    return "\n".join(out) + "\n"


def _modes_and_causes(section: HseSection) -> list[str]:
    s, L = section.summary, section.letter
    out: list[str] = []
    out.append(
        "A record with two event types counts under both, so the counts can "
        "add up to more than the number of records."
    )
    out += [""] + _table(
        ("Failure mode", "Records"),
        [(m["label"], m["records"]) for m in s["by_failure_mode"]],
    )
    out.append("")
    if s["cause_coded"]:
        out += _table(
            ("Cause as coded by the source", "Records"),
            [(m["label"], m["records"]) for m in s["by_coded_cause"]],
        )
        out.append("")
        out.append(
            f"The source codes a cause for {s['cause_coded']} of the "
            f"{s['records']} records; it codes {s['cause_coded_unknown']} of "
            "those as unknown."
        )
        out += _without_cause(s)
    else:
        parts = [f"None of the {s['records']} records states a cause."]
        parts += _without_cause(s)
        parts.append(
            "The causes on record are those in the investigation reports of "
            f"Section {L}.4."
        )
        out.append(" ".join(parts))
    return out


def _without_cause(s: dict) -> list[str]:
    """Say why records carry no cause: a blank field, or no cause field."""
    blank = s["cause_field_blank"]
    no_field = s["cause_not_coded"] - blank
    out = []
    if blank:
        out.append(
            f"Records with a blank cause field: {blank}. The data set has a "
            "cause field; the source left it blank for these records."
        )
    if no_field:
        out.append(
            f"Records from a data set that gives the event type only: {no_field}. "
            "That data set has no cause field."
        )
    return out


def _cases_lessons_references(section: HseSection, refs: dict) -> list[str]:
    L = section.letter
    out = ["", f"### {L}.4 Illustrative public cases", ""]
    for n, case in enumerate(section.cases, start=1):
        ref = refs[case.reference()]
        out.append(
            f"**Case {n}: {case.facility_type}, {case.location}, {case.date}** {ref}"
        )
        out.append("")
        out.append(f"- What failed: {case.what_failed.cite()};")
        out.append(
            "- Failure mode: "
            + "; ".join(FAILURE_MODES[m].label for m in case.failure_modes)
            + ";"
        )
        if case.cause_statements:
            for c in case.cause_statements:
                out.append(f"- Cause stated by the investigation: {c.cite()};")
        else:
            out.append("- Cause: the investigation does not state one;")
        for c in case.ruled_out:
            out.append(
                f"- Ruled out or found unlikely by the investigation: {c.cite()};"
            )
        if case.mechanism != NOT_STATED:
            out.append(
                f"- Mechanism as stated: {FAILURE_MECHANISMS[case.mechanism].label};"
            )
        for c in case.consequences:
            out.append(f"- Consequence: {c.cite()};")
        out.append("")
    if len(section.cases) < 2:
        out += [
            "Not established: fewer than two investigated public cases are on "
            "file for this equipment.",
            "",
        ]
    out += [f"### {L}.5 Lessons for this design", ""]
    if section.lessons:
        case_no = {c.id: i for i, c in enumerate(section.cases, start=1)}
        out += _table(
            (
                "Finding or recommendation stated by the investigation",
                "Case",
                "Addressed in",
            ),
            [
                (
                    f"{x['lesson']} (p. {x['page']})",
                    case_no[x["case_id"]],
                    x["addressed_in"],
                )
                for x in section.lessons
            ],
        )
    elif section.cases:
        out.append("The cited investigations state no recommendation.")
    else:
        out.append("Not established.")
    out += ["", f"### {L}.6 References for this appendix", ""]
    out += [f"- {tag} {text}" for text, tag in refs.items()]
    if section.alerts:
        out += [
            "",
            "BSEE safety alerts and bulletins whose title names this equipment: "
            f"{len(section.alerts)}. They are not counted in the incident history.",
            "",
        ]
        out += [f"- {alert.reference()}" for alert in section.alerts]
    return out
