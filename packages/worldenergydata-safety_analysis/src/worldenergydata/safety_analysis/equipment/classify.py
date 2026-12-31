# ABOUTME: Rule-based mapping of incident records to equipment class, failure mode and mechanism.
# ABOUTME: Rules read source fields only; a mechanism comes from a coded cause, never inference.

"""Classify incident records against the equipment failure taxonomy.

Two public record layouts are supported:

* BSEE incident investigations (``mv_acc_investigations.txt``): the
  ``ACCIDENT_TYPE`` field is an event type. It gives equipment class and failure
  mode. It gives **no cause**, so the mechanism is always ``not_stated``.
* PHMSA pipeline incident reports (hazardous liquid, gas transmission and
  gathering, gas distribution, LNG): the agency codes a cause category and
  subcategory. The mechanism is mapped from that coded cause and the source text
  is kept beside it. The item involved is recorded where the report codes it.

Every rule is a regular expression over a named source field, so a reader can
trace each row of the table to the source text that produced it. A record can
belong to more than one equipment class and carry more than one failure mode.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass
from functools import partial
from typing import Iterable, Mapping, Optional

from worldenergydata.safety_analysis.equipment.taxonomy import (
    BASIS_NONE,
    BASIS_SOURCE_CODED,
    ITEM_OTHER,
    NOT_STATED,
    UNKNOWN,
)

COLUMNS = (
    "equipment_class",
    "equipment_subclass",
    "source_id",
    "source_record_id",
    "date",
    "location",
    "event_text",
    "failure_modes",
    "mechanism",
    "mechanism_basis",
    "mechanism_source_text",
    "fatality",
    "injury",
    "pollution",
    "classification_rule",
    "source_url",
    "retrieved",
    "item_involved",
    "item_source_text",
    "report_url",
)


@dataclass
class EquipmentFailureRow:
    """One (incident, equipment class) row of the equipment failure table."""

    equipment_class: str
    equipment_subclass: str
    source_id: str
    source_record_id: str
    date: str
    location: str
    event_text: str
    failure_modes: str  # ";"-joined, sorted
    mechanism: str = NOT_STATED
    mechanism_basis: str = BASIS_NONE
    mechanism_source_text: str = ""
    fatality: bool = False
    injury: bool = False
    pollution: bool = False
    classification_rule: str = ""
    source_url: str = ""
    retrieved: str = ""
    item_involved: str = NOT_STATED
    item_source_text: str = ""
    report_url: str = ""  # BSEE investigation report(s), from the report index

    def as_record(self) -> dict:
        return asdict(self)


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


# --- BSEE incident investigations --------------------------------------------
# Equipment class <- ACCIDENT_TYPE. Order is not a precedence: all matches apply.
BSEE_EQUIPMENT_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("riser", _rx(r"\brisers?\b|\bflowline\b|\bjumper\b|\bSCR\b|\bSLWR\b")),
    (
        "mooring_line",
        _rx(
            r"\bmoor|\banchor|loss of station|drift[- ]?off|station[- ]keep"
            r"|\btendon"
        ),
    ),
    ("pipeline", _rx(r"\bpipeline\b|subsea leak")),
    (
        "jack_up",
        _rx(r"jack-?up|lift ?boat|punch[- ]?through"),
    ),
    (
        "lifting_rigging",
        _rx(
            r"\bcrane|lifting device|\bhoist|\brigging\b|dropped|falling object"
            r"|lost overboard|unplanned descent"
        ),
    ),
    (
        "wellhead_conductor",
        _rx(
            r"wellhead|\bconductor|\bcasing\b|\btree\b|blowout|well control"
            r"|loss of well|\bkick\b|diverter"
        ),
    ),
    (
        "fpso_topsides",
        # A fire, explosion or release alone does not locate the event.
        _rx(
            r"^(?=.*(?:\bfire\b|explosion|gas release|pressure release|chemical release))"
            r"(?=.*\b(?:topsides? process|process (?:fire|explosion|piping|equipment)"
            r"|gas compressor|heater[- ]treater|atmospheric tank|production separator)\b)"
        ),
    ),
)

BSEE_RISER_SUBCLASS_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("slwr", _rx(r"lazy[- ]wave|\bSLWR\b")),
    ("scr", _rx(r"\bSCR\b|steel catenary")),
    ("flexible", _rx(r"flexible")),
    ("drilling_riser", _rx(r"marine riser|drilling riser|riser/BOP|\bLMRP\b")),
    ("production_riser", _rx(r"prod(\.|uction)? riser")),
    ("flowline_jumper", _rx(r"\bflowline\b|\bjumper\b")),
)

BSEE_MODE_RULES: tuple[tuple[str, re.Pattern], ...] = (
    (
        "loss_of_well_control",
        _rx(r"blowout|well control|loss of well|\bkick\b|diverter"),
    ),
    ("fire", _rx(r"\bfire\b|ignit|\bflash\b")),
    ("explosion", _rx(r"explosion")),
    (
        "loss_of_containment",
        _rx(
            r"pollution|\bspill|\bleak|gas release|pressure release"
            r"|chemical release|ruptur"
        ),
    ),
    (
        "structural_damage",
        _rx(r"structural damage|collapse|toppled|capsiz|parted|\bburst|weld failure"),
    ),
    ("collision", _rx(r"collision|allision|\bcontact\b")),
    ("lifting_event", _rx(r"\bcrane|lifting device|\bhoist|\bboom\b")),
    (
        "dropped_object",
        _rx(r"dropped|falling object|lost overboard|unplanned descent"),
    ),
    (
        "loss_of_station",
        _rx(
            r"loss of station|drift[- ]?off|anchor drag|mooring failure"
            r"|mooring line"
        ),
    ),
    ("unplanned_disconnect", _rx(r"disconnect|\bEDS\b")),
)

# A fracture is structural only when the text names a fractured component.
# Hydraulic fracturing is a well-stimulation operation, not a failure, so the
# operation wording is removed first. A body part next to the fracture marks a
# worker's broken bone, unless equipment owns the part ("crane arm", "arm of
# the crane", "port leg"). On a named jack-up or liftboat a leg is the unit's
# leg in either word order, unless a person owns it ("his leg", "worker").
_BODY_PART = (
    r"(?:leg|arm|hand|finger|thumb|wrist|ankle|foot|feet|toe|rib|hip|knee"
    r"|skull|jaw|nose|shoulder|elbow|back|collarbone|clavicle|pelvis|bone"
    r"|spine|vertebra|neck|heel|shin|tibia|fibula|femur)s?"
)
_BODY_FRACTURE = _rx(
    rf"\b{_BODY_PART}\s+fractur\w*"
    rf"|\bfractur\w*\s+(?:(?:of\s+)?(?:the|a|an|his|her|their|left|right)\s+)*"
    rf"{_BODY_PART}\b"
)
_FRACTURING_OPERATION = _rx(
    r"\b(?:hydraulic(?:ally)?\s+)?fracturing\b|\bfrac(?:k?ing|king)?\b"
    r"|\bfractur\w*\s+(?:stimulation|treatment|gradient|job|pack|operation)s?\b"
    r"|\bformation\s+fractur\w*"
)
_EQUIPMENT_OWNER = (
    r"(?:crane|boom|davit|winch|hoist|derrick|jib|robot(?:ic)?|loader"
    r"|pipe[- ]handler|handler|manipulator|racking|tower|platform|vessel"
    r"|unit|jack-?up|lift ?boat|spud|port|starboard|bow|stern|aft|forward|fwd"
    r"|support|mooring)"
)
_EQUIPMENT_PART = _rx(
    rf"\b{_EQUIPMENT_OWNER}(?:'s)?\s+{_BODY_PART}\b"
    rf"|\b{_BODY_PART}\s+of\s+(?:the\s+|a\s+|an\s+)?{_EQUIPMENT_OWNER}\b"
)
_UNIT = _rx(r"jack-?up|lift ?boat")
_PERSON = _rx(
    r"\b(?:his|her|their|left|right|worker|employee|crew|crewman|crewmember"
    r"|person|personnel|operator|rigger|roustabout|individual|IP)\b"
)
_LEG = _rx(r"\blegs?\b")
_FRACTURE = _rx(r"fractur")


def _structural_fracture(text: str) -> bool:
    """True when ``text`` reports a fracture of equipment, not of a person.

    Accepts any string; an empty string is False.
    """
    text = _FRACTURING_OPERATION.sub(" ", text)
    text = _EQUIPMENT_PART.sub(" component ", text)
    if _UNIT.search(text) and not _PERSON.search(text):
        text = _LEG.sub("component", text)
    return bool(_FRACTURE.search(_BODY_FRACTURE.sub(" ", text)))


_BSEE_FATALITY = _rx(r"fatalit")
_BSEE_INJURY = _rx(r"injury|\bLTA\b|RW/JT")
_BSEE_POLLUTION = _rx(r"pollution|\bspill")


def _field(value: object) -> str:
    text = str(value).strip()
    return (
        "" if text.casefold() in {"nan", "na", "n/a", "null", "none", "<na>"} else text
    )


def _clean(text: Optional[str]) -> str:
    text = _field(text).replace("\x96", "-").replace("�", "-")
    return re.sub(r"\s+", " ", text).strip(" -")


def iso_date(text: str) -> str:
    text = _field(text)
    for fmt in (
        "%m/%d/%Y",
        "%Y-%m-%d",
        "%m/%d/%Y %I:%M %p",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %I:%M:%S %p",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def bsee_record_id(record: Mapping[str, str]) -> str:
    """Composite key used across the HSE module: date|time|lease|area block."""
    return "|".join(
        (
            iso_date(record.get("DATE_OCCURRED", "")),
            _field(record.get("MILITARY_TIME")),
            _field(record.get("LEASE_NUMBER")),
            _field(record.get("AREA_BLOCK")),
        )
    )


def classify_bsee(
    record: Mapping[str, str], *, source_url: str = "", retrieved: str = ""
) -> list[EquipmentFailureRow]:
    """Rows for one BSEE incident-investigation record (may be empty)."""
    text = _clean(record.get("ACCIDENT_TYPE"))
    if not text:
        return []
    classes = [(k, rx) for k, rx in BSEE_EQUIPMENT_RULES if rx.search(text)]
    if not classes:
        return []
    found = {k for k, rx in BSEE_MODE_RULES if rx.search(text)}
    if _structural_fracture(text):
        found.add("structural_damage")
    modes = sorted(found)
    area = _field(record.get("AREA_BLOCK"))
    rows = []
    for key, rx in classes:
        sub = NOT_STATED
        if key == "riser":
            sub = next(
                (s for s, srx in BSEE_RISER_SUBCLASS_RULES if srx.search(text)),
                NOT_STATED,
            )
        rows.append(
            EquipmentFailureRow(
                equipment_class=key,
                equipment_subclass=sub,
                source_id="bsee_incident_investigations",
                source_record_id=bsee_record_id(record),
                date=iso_date(record.get("DATE_OCCURRED", "")),
                location="" if area == "Not Applicable" else area,
                event_text=text,
                failure_modes=";".join(modes) or "not_classified",
                fatality=bool(_BSEE_FATALITY.search(text)),
                injury=bool(_BSEE_INJURY.search(text)),
                pollution=bool(_BSEE_POLLUTION.search(text)),
                classification_rule=f"ACCIDENT_TYPE ~ /{rx.pattern}/",
                source_url=source_url,
                retrieved=retrieved,
            )
        )
    return rows


# --- PHMSA pipeline incident reports -------------------------------------------
# Column names: the agency files first (2010 to present; LNG from 2011), then the
# curated hazardous liquid export held in
# data/modules/pipeline_safety/raw/kaggle_usdot_pipeline/. The state column has a
# different name in each system. Gas distribution and LNG files have no
# ON_OFF_SHORE column, so their rows carry no onshore or offshore subclass.
_PHMSA_FIELDS = {
    "id": ("REPORT_NUMBER", "Report Number"),
    "date": ("LOCAL_DATETIME", "Accident Date/Time"),
    "on_off": ("ON_OFF_SHORE", "Pipeline Location"),
    "state": (
        "ONSHORE_STATE_ABBREVIATION",
        "LOCATION_STATE_ABBREVIATION",
        "FACILITY_STATE",
        "Accident State",
    ),
    "cause": ("CAUSE", "Cause Category"),
    "cause_detail": ("CAUSE_DETAILS", "Cause Subcategory"),
    "ignite": ("IGNITE_IND", "Liquid Ignition"),
    "explode": ("EXPLODE_IND", "Liquid Explosion"),
    "fatal": ("FATAL", "All Fatalities"),
    "injure": ("INJURE", "All Injuries"),
    "system_part": ("SYSTEM_PART_INVOLVED",),
    "item": ("ITEM_INVOLVED",),
    "offshore_area": ("OFF_AREA_ACCIDENT_TYPE",),
    "released": ("UNINTENTIONAL_RELEASE",),
}

# source id -> (event text, True when every report of the system is a release).
# A gas or LNG incident can be reportable without a release (for example an
# emergency shutdown), so a release is recorded only from the reported volume.
_PHMSA_EVENTS = {
    "phmsa_hazardous_liquid": ("Hazardous liquid pipeline accident report", True),
    "phmsa_gas_transmission_gathering": (
        "Gas transmission, gathering or storage incident report",
        False,
    ),
    "phmsa_gas_distribution": ("Gas distribution incident report", False),
    "phmsa_lng": ("LNG facility incident report", False),
}

# Words of the agency's cause categories. A category with none of them is kept as
# "other" and listed in the summary, so a new agency term cannot pass unseen.
_PHMSA_KNOWN_CAUSE = _rx(
    r"CORROSION|MATERIAL|WELD|EQUIP|INCORRECT OPERATION|NATURAL FORCE"
    r"|EXCAVATION|OUTSIDE FORCE|OTHER|UNKNOWN"
)
_RISER = _rx(r"\brisers?\b")
_ITEM_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("weld", _rx(r"\bweld")),
    ("valve", _rx(r"\bvalve")),
    ("pipe", _rx(r"^pipe\b")),
)


def phmsa_field(record: Mapping[str, str], name: str) -> str:
    for column in _PHMSA_FIELDS[name]:
        value = _field(record.get(column))
        if value:
            return value
    return ""


def phmsa_mechanism(cause: str, detail: str) -> str:
    """Map the PHMSA coded cause to a mechanism term. No text inference."""
    c, d = cause.upper(), detail.upper()
    if "CORROSION" in c:
        if "EXTERNAL" in d:
            return "corrosion_external"
        if "INTERNAL" in d:
            return "corrosion_internal"
        return "corrosion"
    if "MATERIAL" in c or "WELD" in c or "EQUIP" in c:
        if "ENVIRONMENTAL CRACKING" in d:
            return "environmental_cracking"
        if "CONSTRUCTION" in d or "INSTALLATION" in d or "FABRICATION" in d:
            return "installation_or_fabrication_error"
        if "MANUFACTURING" in d:
            return "manufacturing_defect"
        return "material_weld_or_equipment_failure"
    if "INCORRECT OPERATION" in c:
        return "incorrect_operation"
    if "NATURAL FORCE" in c:
        return "natural_force"
    if "EXCAVATION" in c or "OUTSIDE FORCE" in c:
        return "outside_force"
    if "UNKNOWN" in c or "UNKNOWN" in d:
        return UNKNOWN
    if c:
        return "other"
    return NOT_STATED


def phmsa_cause_is_known(cause: str) -> bool:
    """False for a coded cause category the mechanism map does not name."""
    return not cause or bool(_PHMSA_KNOWN_CAUSE.search(cause))


def phmsa_item(record: Mapping[str, str], source_id: str) -> tuple[str, str]:
    """Item involved and the source text it comes from.

    A riser is recorded from the item, or from the offshore area of the incident
    (for example the splash zone of a riser). The system part is kept in the
    text but never makes a riser, because the agency's offshore pipeline category
    covers line pipe and risers together. Gas distribution reports code a system
    part only; a service riser there is not an offshore pipeline riser.
    """
    part, item, area = (
        phmsa_field(record, name) for name in ("system_part", "item", "offshore_area")
    )
    text = " / ".join(x for x in (part, item, area) if x)
    if source_id == "phmsa_gas_distribution":
        if not part:
            return NOT_STATED, text
        return ("service_riser" if _RISER.search(part) else ITEM_OTHER), text
    if _RISER.search(item) or _RISER.search(area):
        return "riser", text
    if not item:
        return NOT_STATED, text
    return next((key for key, rx in _ITEM_RULES if rx.search(item)), ITEM_OTHER), text


def _truthy(value: str) -> bool:
    return value.strip().upper() in {"YES", "Y", "TRUE", "1"}


def _positive(value: str) -> bool:
    try:
        return float(value.replace(",", "")) > 0
    except ValueError:
        return False


def classify_phmsa(
    record: Mapping[str, str],
    *,
    source_url: str = "",
    retrieved: str = "",
    source_id: str = "phmsa_hazardous_liquid",
) -> list[EquipmentFailureRow]:
    """Row for one PHMSA incident report of any system (always pipeline).

    ``pollution`` marks a hazardous liquid release. The gas files have no
    pollution field, so their rows leave it false.
    """
    event_text, always_release = _PHMSA_EVENTS[source_id]
    rid = phmsa_field(record, "id")
    if not rid:
        return []
    cause, detail = phmsa_field(record, "cause"), phmsa_field(record, "cause_detail")
    mechanism = phmsa_mechanism(cause, detail)
    modes = set()
    if always_release or _positive(phmsa_field(record, "released")):
        modes.add("loss_of_containment")
    if _truthy(phmsa_field(record, "ignite")):
        modes.add("fire")
    if _truthy(phmsa_field(record, "explode")):
        modes.add("explosion")
    on_off = phmsa_field(record, "on_off").upper()
    sub = on_off.lower() if on_off in {"ONSHORE", "OFFSHORE"} else NOT_STATED
    coded = " / ".join(x for x in (cause, detail) if x)
    item, item_text = phmsa_item(record, source_id)
    return [
        EquipmentFailureRow(
            equipment_class="pipeline",
            equipment_subclass=sub,
            source_id=source_id,
            source_record_id=rid,
            date=iso_date(phmsa_field(record, "date")),
            location="offshore" if sub == "offshore" else phmsa_field(record, "state"),
            event_text=event_text,
            failure_modes=";".join(sorted(modes)) or "not_classified",
            mechanism=mechanism,
            mechanism_basis=(
                BASIS_SOURCE_CODED if mechanism != NOT_STATED else BASIS_NONE
            ),
            mechanism_source_text=coded,
            fatality=_positive(phmsa_field(record, "fatal")),
            injury=_positive(phmsa_field(record, "injure")),
            pollution=always_release,
            classification_rule="PHMSA accident report; cause from coded field",
            source_url=source_url,
            retrieved=retrieved,
            item_involved=item,
            item_source_text=item_text,
        )
    ]


CLASSIFIERS = {
    "bsee_incident_investigations": classify_bsee,
    **{key: partial(classify_phmsa, source_id=key) for key in _PHMSA_EVENTS},
}


def classify_records(
    source_id: str,
    records: Iterable[Mapping[str, str]],
    *,
    source_url: str = "",
    retrieved: str = "",
) -> list[EquipmentFailureRow]:
    """Classify every record of a supported source."""
    try:
        classifier = CLASSIFIERS[source_id]
    except KeyError:
        raise KeyError(
            f"unsupported source {source_id!r}; known: {sorted(CLASSIFIERS)}"
        ) from None
    record_id = (
        bsee_record_id
        if source_id == "bsee_incident_investigations"
        else partial(phmsa_field, name="id")
    )
    rows: list[EquipmentFailureRow] = []
    seen = set()
    for record in records:
        classified = classifier(record, source_url=source_url, retrieved=retrieved)
        # Every identified record counts, so a repeat stops the build even
        # when one copy names no equipment class.
        incident = record_id(record)
        if classified or incident.strip("|"):
            if incident in seen:
                raise ValueError(f"{source_id}: duplicate incident {incident}")
            seen.add(incident)
        rows.extend(classified)
    return rows
