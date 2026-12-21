# ABOUTME: Index of BSEE safety alerts and bulletins, tagged with the equipment each title names.
# ABOUTME: Reads stored listing pages only; no alert text is read and nothing is fetched.

"""BSEE safety alert index (issue 1934).

``build_index`` reads the stored pages of BSEE's safety alert listing: number,
title, link, posted date and BSEE's own category. Equipment classes come from
rules on the title alone, in the vocabulary of ``taxonomy.py``; each row keeps
the rules that gave its classes and the words they matched.

BSEE reuses numbers. Alerts, bulletins and older Pacific Region notices each
count from 1, so the link, not the number, identifies a row. A page listed twice
under the same number and title is marked in ``repeat_of`` and not counted.

Titles that name an operator, contractor, vessel or facility are withheld
(``title_withheld``). The link stays as the citation, as in the investigation
report index.
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections import Counter
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable, Optional, Sequence
from urllib.parse import urljoin

from worldenergydata.safety_analysis.equipment.taxonomy import EQUIPMENT_CLASSES

LISTING_URL = (
    "https://www.bsee.gov/guidance-and-regulations/guidance/safety-alerts-program"
)
NO_DATE = "not given"

# Table cell ids of the listing, in column order (read 19 December 2026).
_CELLS = {
    "view-field-safety-alert-number-table-column": "number",
    "view-title-table-column": "title",
    "view-field-document-posted-date-table-column": "posted",
    "view-field-safety-category-table-column": "category",
}


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


# (class, rule name, pattern). Every rule that matches applies.
TITLE_RULES: tuple[tuple[str, str, re.Pattern], ...] = (
    ("riser", "riser", _rx(r"\brisers?\b|\bLMRP\b")),
    ("riser", "flowline_jumper", _rx(r"\bflowlines?\b|\bjumpers?\b")),
    ("mooring_line", "mooring", _rx(r"\bmooring|\banchor")),
    ("mooring_line", "station_keeping", _rx(r"dynamic positioning|station[- ]keep")),
    ("pipeline", "pipeline", _rx(r"\bpipelines?\b|\bpipelay\b")),
    ("pipeline", "pig", _rx(r"\bpig(s|ging)?\b")),
    ("jack_up", "jack_up_liftboat", _rx(r"\bjack-?up\b|\blift ?boats?\b")),
    ("lifting_rigging", "crane", _rx(r"crane|\bboom\b|two[- ]block|\bA2B\b")),
    (
        "lifting_rigging",
        "lift",
        # "Lifting techniques" is manual handling; a lift boat is a jack-up.
        _rx(r"\blift(s|ing)?\b(?! ?boat| techniques)|\bhoist|\bstinger hook\b"),
    ),
    (
        "lifting_rigging",
        "rigging",
        _rx(
            r"\brigging\b|\bslings?\b|\bshackles?\b|wire rope|\btag ?-?lines?\b"
            r"|overhaul ball|beam clamp"
        ),
    ),
    (
        "lifting_rigging",
        "rig_hoisting",
        _rx(r"\bdraw ?works?\b|travell?ing block|crown block|drill line"),
    ),
    ("lifting_rigging", "dropped_object", _rx(r"\bdropped\b|\bdrops\b|falling object")),
    (
        "wellhead_conductor",
        "wellhead_casing",
        _rx(r"\bwellhead\b|\bconductors?\b|\bcasing\b(?! jack)|tubing hanger"),
    ),
    (
        "wellhead_conductor",
        "well_control",
        _rx(
            r"(?<!stem )\bblow-?outs?\b|well[- ]control|\bkick\b|\bdiverter\b|shallow[- ]gas"
            r"|\bBOP\b|shear rams?"
        ),
    ),
    (
        "fpso_topsides",
        "process_equipment",
        _rx(
            r"(?<!air )\bcompressors?\b|\bglycol\b|heater[- ]treater"
            r"|\bfired vessel|\bfire tube|\bLACT\b|process (piping|explosion)"
            r"|production (header|vessel|safety system)|flame arrestor"
            r"|rupture dis[ck]|level safety high"
        ),
    ),
    ("fpso_topsides", "gas_release", _rx(r"\bgas release")),
)

# Titles that name an operator, contractor, vessel or facility. Company endings
# and "Platform E" catch new ones; the names are those found in the listing.
_NAMED = _rx(
    r"\bInc\b|\bL\.?L\.?C\b|\bCorporation\b|Company,? U\.?S\.?A|Platforms? [A-E]\b"
    r"|Helmerich|Exxon|Chevron|Texaco|\bUnocal|\bNuevo\b|\bTorch (Operating|Rig)"
    r"|\bVenoco|\bArguello\b|Dos Cuadras|Plains Exploration|Pool Offshore"
    r"|Dual Drilling|Shell (Western|California)|Sun Exploration|Santa Ynez"
    r"|Deepwater Horizon|\bKhamsin\b"
)


@dataclass(frozen=True)
class SafetyAlert:
    alert_id: str  # first 12 hex digits of the link's SHA-256
    series: str  # safety_alert or safety_bulletin
    number: int
    date_posted: str  # ISO date, blank where the listing gives none
    title: str  # blank when withheld
    title_withheld: str  # "yes" or blank
    equipment_classes: str  # joined with ";", blank when the title names none
    tag_rules: str  # class/rule=matched words, joined with ";"
    bsee_category: str
    url: str
    repeat_of: str
    retrieved_utc: str

    @property
    def year(self) -> str:
        return self.date_posted[:4] or NO_DATE

    def reference(self) -> str:
        kind = "Bulletin" if self.series == "safety_bulletin" else "Alert"
        title = f" {self.title}." if self.title else " (title withheld)."
        posted = f" Posted {self.date_posted}." if self.date_posted else ""
        return (
            f"BSEE Safety {kind} {self.number}.{title}{posted} {self.url} "
            f"(listing read {self.retrieved_utc[:10]})."
        )


COLUMNS = tuple(f.name for f in fields(SafetyAlert))


class _ListingParser(HTMLParser):
    """Rows, column ids and last page number of one listing page."""

    def __init__(self) -> None:
        super().__init__()
        self.columns: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.last_page = 0
        self._row: dict[str, str] = {}
        self._cell = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        given = {k: v or "" for k, v in attrs}
        if tag == "th" and given.get("id"):
            self.columns.append(given["id"])
        elif tag == "tr":
            self._row = {}
        elif tag == "td":
            self._cell = _CELLS.get(given.get("headers", ""), "")
        elif tag == "a":
            page = re.search(r"[?&]page=(\d+)$", given.get("href", ""))
            if page:
                self.last_page = max(self.last_page, int(page.group(1)))
            if self._cell == "title":
                self._row["href"] = given.get("href", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self._cell = ""
        elif tag == "tr" and self._row:
            self.rows.append({k: " ".join(v.split()) for k, v in self._row.items()})
            self._row = {}

    def handle_data(self, data: str) -> None:
        if self._cell:
            self._row[self._cell] = self._row.get(self._cell, "") + data


def last_page(page: str) -> int:
    """Number of the listing's last page; the first page is 0."""
    parser = _ListingParser()
    parser.feed(page)
    return parser.last_page


def tag_title(title: str) -> tuple[str, str]:
    """Equipment classes named by ``title`` and the rules that gave them."""
    classes: list[str] = []
    rules: list[str] = []
    for equipment, rule, pattern in TITLE_RULES:
        match = pattern.search(title)
        if match:
            if equipment not in classes:
                classes.append(equipment)
            rules.append(f"{equipment}/{rule}={match.group(0).lower()}")
    return ";".join(classes), ";".join(rules)


def _alert(row: dict[str, str], retrieved_utc: str) -> SafetyAlert:
    title, posted = row.get("title", ""), row.get("posted", "")
    if not title or not row.get("href") or not row.get("number", "").isdigit():
        raise ValueError(f"Listing row without a number, title or link: {row}")
    # Raises ValueError when the date is not MM/DD/YYYY.
    date = datetime.strptime(posted, "%m/%d/%Y").date().isoformat() if posted else ""
    url = urljoin(LISTING_URL, row["href"])
    classes, rules = tag_title(title)
    withheld = bool(_NAMED.search(title))
    return SafetyAlert(
        alert_id=hashlib.sha256(url.encode("utf-8")).hexdigest()[:12],
        series="safety_bulletin" if "Safety Bulletin" in title else "safety_alert",
        number=int(row["number"]),
        date_posted=date,
        title="" if withheld else title,
        title_withheld="yes" if withheld else "",
        equipment_classes=classes,
        tag_rules=rules,
        bsee_category=row.get("category", ""),
        url=url,
        repeat_of="",
        retrieved_utc=retrieved_utc,
    )


def build_index(pages: Sequence[str], retrieved_utc: str) -> list[SafetyAlert]:
    """Index of every alert on the stored listing ``pages``, newest number first.

    Raises ``ValueError`` if a page is missing, a column moved, a page before the
    last is short, or a link appears twice (the listing moved during the run).
    """
    if not pages:
        raise ValueError("No listing pages")
    alerts: list[SafetyAlert] = []
    first_seen: dict[tuple[int, str], str] = {}
    size = 0
    for number, page in enumerate(pages):
        parser = _ListingParser()
        parser.feed(page)
        if parser.columns != list(_CELLS):
            raise ValueError(f"Page {number}: listing columns are {parser.columns}")
        if number == 0:
            size = len(parser.rows)
            if len(pages) != parser.last_page + 1:
                raise ValueError(
                    f"{len(pages)} pages stored; the listing has {parser.last_page + 1}"
                )
        is_last = number == len(pages) - 1
        if not parser.rows or (len(parser.rows) != size and not is_last):
            raise ValueError(f"Page {number}: {len(parser.rows)} rows, expected {size}")
        for row in parser.rows:
            alert = _alert(row, retrieved_utc)
            key = (alert.number, row["title"].casefold())
            original = first_seen.setdefault(key, alert.alert_id)
            if original != alert.alert_id:
                alert = SafetyAlert(**{**asdict(alert), "repeat_of": original})
            alerts.append(alert)
    links = Counter(a.url for a in alerts)
    twice = [url for url, n in links.items() if n > 1]
    if twice:
        raise ValueError(f"Links listed twice: {twice[:3]}")
    return sorted(alerts, key=lambda a: (-a.number, a.series, a.url))


def counts(alerts: Iterable[SafetyAlert]) -> dict[str, object]:
    """Distinct alerts by equipment class and by posted year; repeats left out."""
    distinct = [a for a in alerts if not a.repeat_of]
    by_class = Counter(c for a in distinct for c in a.equipment_classes.split(";") if c)
    by_year = Counter(a.year for a in distinct)
    return {
        "alerts": len(distinct),
        "without_equipment_class": sum(not a.equipment_classes for a in distinct),
        "by_equipment_class": {c: by_class.get(c, 0) for c in EQUIPMENT_CLASSES},
        "by_year_posted": dict(sorted(by_year.items())),
    }


def alerts_for(
    alerts: Iterable[SafetyAlert], equipment_class: str
) -> list[SafetyAlert]:
    """Distinct alerts whose title names ``equipment_class``."""
    if equipment_class not in EQUIPMENT_CLASSES:
        raise KeyError(equipment_class)
    return [
        a
        for a in alerts
        if not a.repeat_of and equipment_class in a.equipment_classes.split(";")
    ]


def write_index(alerts: Sequence[SafetyAlert], path: Path) -> None:
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(asdict(a) for a in alerts)


def read_index(path: Path) -> list[SafetyAlert]:
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path}: not a safety alert index")
        return [SafetyAlert(**{**r, "number": int(r["number"])}) for r in reader]
