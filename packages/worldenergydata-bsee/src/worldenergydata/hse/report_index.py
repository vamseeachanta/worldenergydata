# ABOUTME: Index BSEE district and panel investigation report links and match them to incident records.
# ABOUTME: Reads the stored listing links (links.json) and the incident investigation file; no network.

"""BSEE investigation report index.

The monthly HSE refresh stores, for each listing page, a ``links.json`` of
``{"url", "text"}`` pairs and a ``manifest.json`` with the retrieval time
(``docs/hse/monthly-refresh.md``). This module turns those links into an index
of reports and matches each report to the BSEE incident investigation file
(``mv_acc_investigations.txt``).

What is read from a link is only what its URL or visible text states: the
incident date, the area and block, an OCS lease number and a few incident
words (fire, fatality, ...). Report text is never downloaded. Operator,
contractor, vessel and facility names are not written to any output, even when
a URL contains them (``docs/hse/source-registry.md``).

Match rule, applied in order; the first rule that gives exactly one incident wins:

1. ``date+area_block`` - same incident date and same area and block number
   (platform suffixes such as ``A`` or ``CC`` are ignored). Confidence ``high``
   when the incident's PANEL_DISTRICT agrees with the report kind, else
   ``medium``. When several incidents share date and block, the one whose
   PANEL_DISTRICT agrees with the report kind is taken (``high``) if it is the
   only one.
2. ``date+lease`` - same date and same OCS lease number. Confidence ``high``.
3. ``area_block+date_1d`` - same area and block, date one day either side.
   Confidence ``low``.

A report that matches nothing, or several incidents equally, is listed as
unmatched with the reason and the candidate keys; it is never dropped.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.common.input_snapshot import freeze_inputs

DISTRICT_SOURCE = "bsee_district_reports_listing"
PANEL_SOURCE = "bsee_panel_reports_listing"
SOURCE_KINDS = {DISTRICT_SOURCE: "district", PANEL_SOURCE: "panel"}

INDEX_COLUMNS = (
    "report_id",
    "report_kind",
    "incident_date",
    "date_basis",
    "area_block",
    "lease",
    "incident_type",
    "url",
    "source_id",
    "listing_retrieved_utc",
)
MATCH_COLUMNS = (
    "incident_key",
    "incident_year",
    "incident_type",
    "report_id",
    "report_kind",
    "report_url",
    "match_basis",
    "confidence",
)
UNMATCHED_REPORT_COLUMNS = (
    "report_id",
    "report_kind",
    "incident_date",
    "area_block",
    "lease",
    "url",
    "reason",
    "candidates",
)
UNMATCHED_INCIDENT_COLUMNS = (
    "incident_key",
    "incident_year",
    "panel_district",
    "incident_type",
    "status",
)

# Gulf of America OCS protraction area codes (BOEM). A code counts only when a
# block number follows it, so operator words in a file name are not read as areas.
AREA_CODES = frozenset(
    "AC AT BA BS CA CI DC DD EB EC EI EW GA GB GC GI HI KC KN LL LU MC MI MO MP "
    "MU PB PE PI PL PN SA SE SM SP SS ST SX TB VK VN VR WC WD WR".split()
)
AREA_NAMES = {
    "alaminos canyon": "AC",
    "atwater valley": "AT",
    "brazos": "BA",
    "breton sound": "BS",
    "chandeleur": "CA",
    "destin dome": "DD",
    "desoto canyon": "DC",
    "de soto canyon": "DC",
    "east breaks": "EB",
    "east cameron": "EC",
    "eugene island": "EI",
    "ewing bank": "EW",
    "galveston": "GA",
    "garden banks": "GB",
    "green canyon": "GC",
    "grand isle": "GI",
    "high island": "HI",
    "keathley canyon": "KC",
    "lund": "LU",
    "mississippi canyon": "MC",
    "matagorda island": "MI",
    "mobile": "MO",
    "main pass": "MP",
    "mustang island": "MU",
    "south marsh island": "SM",
    "south pass": "SP",
    "ship shoal": "SS",
    "south timbalier": "ST",
    "viosca knoll": "VK",
    "vermilion": "VR",
    "west cameron": "WC",
    "west delta": "WD",
    "walker ridge": "WR",
}
# East and south additions ("HI A-334", "GA A244", "BA A-105") are written with
# and without the "A" in BSEE file names and listings, so the "A" is dropped.
# Matching always needs the date as well, so the merge does not join two incidents.
ADDITION_AREAS = frozenset({"BA", "GA", "HI", "MI", "MU"})

INCIDENT_WORDS = (  # controlled vocabulary read from a link; order is the output order
    ("fatality", r"fatal|death|killed"),
    ("injury", r"injur"),
    ("fire", r"fire"),
    ("explosion", r"explosion"),
    ("loss_of_well_control", r"well[- ]control|blowout"),
    ("gas_release", r"gas[- ]release|h2s"),
    ("pollution", r"pollution|spill|leak"),
    ("collision", r"collision|allision"),
    ("lifting", r"crane|lift|hoist|falling[- ]load|dropped"),
    ("mooring", r"mooring"),
    ("riser_jumper", r"riser|jumper|flowline"),
)
_INCIDENT_RX = [(k, re.compile(p, re.I)) for k, p in INCIDENT_WORDS]

_MONTHS = {
    m: i
    for i, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for m in names
}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_S = r"[-_ .,]*"
_DATE_PATTERNS = (  # (regex, group order) - day, month, year
    (re.compile(rf"(?<!\d)(\d{{1,2}}){_S}{_MON}{_S}(\d{{4}}|\d{{2}})(?!\d)", re.I), "dmy"),
    (re.compile(rf"(?<![a-z]){_MON}{_S}(\d{{1,2}}){_S}(\d{{4}}|\d{{2}})(?!\d)", re.I), "mdy"),
    (re.compile(r"(?<!\d)(\d{1,2})-(\d{1,2})-(\d{4})(?!\d)"), "nmdy"),
    (re.compile(r"(?<!\d)(\d{4})-?(\d{2})-?(\d{2})(?!\d)"), "iso"),
    (re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)"), "nmdy"),
    (re.compile(r"dated[-_ ]?(\d{2})(\d{2})(\d{2})(?!\d)", re.I), "nmdy"),
)
_LEASE_RX = re.compile(r"\bocs[-_ ]?(g|a|p|y)[-_ ]?(\d{4,5})\b|\b(g)[-_ ]?(\d{5})\b", re.I)


@dataclass(frozen=True)
class IndexRow:
    report_id: str
    report_kind: str
    incident_date: str
    date_basis: str
    area_block: str
    lease: str
    incident_type: str
    url: str
    source_id: str
    listing_retrieved_utc: str

    def as_record(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Incident:
    key: str
    date: str
    area_block: str
    lease: str
    panel_district: str
    incident_type: str
    status: str

    @property
    def year(self) -> str:
        return self.date[:4]


@dataclass
class MatchResult:
    matches: list[dict] = field(default_factory=list)
    unmatched_reports: list[dict] = field(default_factory=list)
    unmatched_incidents: list[dict] = field(default_factory=list)


# --- parsing a link ------------------------------------------------------------


def _year(text: str) -> int:
    y = int(text)
    return y + (2000 if y < 70 else 1900) if y < 100 else y


def parse_date(text: str) -> str:
    """First date stated in ``text`` as ISO ``YYYY-MM-DD``, or ``""``."""
    for rx, order in _DATE_PATTERNS:
        for m in rx.finditer(text):
            a, b, c = m.groups()
            try:
                if order == "dmy":
                    d = dt.date(_year(c), _MONTHS[b.lower()], int(a))
                elif order == "mdy":
                    d = dt.date(_year(c), _MONTHS[a.lower()], int(b))
                elif order == "nmdy":
                    d = dt.date(_year(c), int(a), int(b))
                else:
                    d = dt.date(int(a), int(b), int(c))
            except (ValueError, KeyError):
                continue
            if 1950 <= d.year <= 2100:
                return d.isoformat()
    return ""


def normalise_area_block(text: str) -> str:
    """``"MC 437"`` form of an area and block, platform suffix dropped; ``""`` if none.

    The ``A`` of an east or south addition is dropped: ``"HI A-334"`` gives ``"HI 334"``.
    """
    s = (text or "").upper()
    for m in re.finditer(r"(?<![A-Z])([A-Z]{2})[-_ ]{0,2}(A[-_ ]{0,2})?(\d{1,4})(?!\d)", s):
        area, addition, block = m.groups()
        if area not in AREA_CODES:
            continue
        if addition and area not in ADDITION_AREAS:
            continue
        return f"{area} {int(block)}"
    low = re.sub(r"[-_]+", " ", (text or "").lower())
    for name, code in sorted(AREA_NAMES.items(), key=lambda kv: -len(kv[0])):
        m = re.search(rf"\b{name}\b(?: area)?(?: block)?(?: no\.?)? (\d{{1,4}})\b", low)
        if m:
            return f"{code} {int(m.group(1))}"
    return ""


def parse_lease(text: str) -> str:
    m = _LEASE_RX.search(text or "")
    if not m:
        return ""
    letter, digits = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return f"{letter.upper()}{int(digits):05d}"


def incident_words(text: str) -> str:
    low = re.sub(r"[-_]+", " ", (text or "").lower())
    return ";".join(k for k, rx in _INCIDENT_RX if rx.search(low))


def _url_words(url: str) -> str:
    path = unquote(urlsplit(url).path)
    name = path.rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"\.pdf$", "", name, flags=re.I)
    return re.sub(r"_\d$", "", name)


def report_kind(url: str, source_id: str) -> str:
    if "panel-investigation" in url.lower() or "panel" in url.lower().rsplit("/", 1)[-1]:
        return "panel"
    return SOURCE_KINDS.get(source_id, "district")


def report_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def parse_link(url: str, text: str, *, source_id: str, retrieved_utc: str = "") -> IndexRow:
    """One index row from a stored link. The URL file name is read first, then the text."""
    name = _url_words(url)
    incident_date, basis = parse_date(name), "url"
    if not incident_date:
        incident_date, basis = parse_date(text or ""), "link_text"
    if not incident_date:
        basis = ""
    area_block = normalise_area_block(name) or normalise_area_block(text or "")
    lease = parse_lease(name) or parse_lease(text or "")
    return IndexRow(
        report_id=report_id(url),
        report_kind=report_kind(url, source_id),
        incident_date=incident_date,
        date_basis=basis,
        area_block=area_block,
        lease=lease,
        incident_type=incident_words(f"{name} {text or ''}"),
        url=url,
        source_id=source_id,
        listing_retrieved_utc=retrieved_utc,
    )


# --- reading the stored listings and the incident file -------------------------


def _listing_paths(root: Path, source_id: str) -> tuple[Path, Path]:
    """Locate ``latest.json`` and the ``links.json`` of the month it names.

    This discovery read only chooses paths; the build parses frozen bytes and
    refuses a ``latest.json`` whose month changed after discovery.
    """
    base = Path(root) / source_id
    latest_path = base / "latest.json"
    if not latest_path.is_file():
        raise FileNotFoundError(f"{source_id}: no latest.json under {base}")
    month = json.loads(latest_path.read_text(encoding="utf-8")).get("month", "")
    links_path = base / month / "links.json"
    if not month or not links_path.is_file():
        raise FileNotFoundError(f"{source_id}: no links.json for month {month!r}")
    return latest_path, links_path


def _parse_listing(
    source_id: str, latest_raw: bytes, links_raw: bytes, links_sha256: str, month: str
) -> tuple[list[IndexRow], dict]:
    """Index rows and provenance from frozen listing bytes."""
    latest = json.loads(latest_raw.decode("utf-8"))
    if latest.get("month", "") != month:
        raise ValueError(f"{source_id}: latest.json changed during the build")
    links = json.loads(links_raw.decode("utf-8"))
    retrieved = sorted(
        r.get("retrieved_utc", "") for r in latest.get("files", []) if r.get("retrieved_utc")
    )
    stamp = retrieved[-1] if retrieved else ""
    rows = [
        parse_link(item["url"], item.get("text", ""), source_id=source_id, retrieved_utc=stamp)
        for item in links
    ]
    provenance = {
        "source_id": source_id,
        "month": month,
        "listing_urls": [r.get("url", "") for r in latest.get("files", [])],
        "retrieved_utc": stamp,
        "links_sha256": links_sha256,
        "links": len(links),
    }
    return rows, provenance


def read_listing(root: Path, source_id: str) -> tuple[list[IndexRow], dict]:
    """Index rows from ``<root>/<source_id>/latest.json`` and its month's ``links.json``."""
    latest_path, links_path = _listing_paths(root, source_id)
    inputs = {"latest": latest_path, "links": links_path}
    with freeze_inputs(inputs) as frozen:
        return _parse_listing(
            source_id,
            frozen.bytes["latest"],
            frozen.bytes["links"],
            frozen.sha256["links"],
            links_path.parent.name,
        )


def _discover(
    root: Path, source_ids: Sequence[str]
) -> tuple[dict[str, tuple[Path, Path]], list[str]]:
    found, missing = {}, []
    for source_id in source_ids:
        try:
            found[source_id] = _listing_paths(root, source_id)
        except FileNotFoundError as exc:
            missing.append(str(exc))
    return found, missing


def _index_from(
    listings: Mapping[str, tuple[list[IndexRow], dict]], missing: list[str]
) -> tuple[list[IndexRow], list[dict], list[str]]:
    rows: dict[str, IndexRow] = {}
    provenance = []
    for got, prov in listings.values():
        provenance.append(prov)
        for row in got:
            rows.setdefault(row.url, row)
    if not rows:
        raise FileNotFoundError("no listing links found: " + "; ".join(missing))
    ordered = sorted(rows.values(), key=lambda r: (r.incident_date or "9999", r.url))
    return ordered, provenance, missing


def build_index(root: Path, source_ids: Sequence[str] = (DISTRICT_SOURCE, PANEL_SOURCE)):
    """Index of every available listing; a missing listing is reported, not fatal."""
    found, missing = _discover(root, source_ids)
    listings = {source_id: read_listing(root, source_id) for source_id in found}
    return _index_from(listings, missing)


def iso_date(text: str) -> str:
    text = (text or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M:%S"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def incident_key(record: Mapping[str, str]) -> str:
    """``date|time|lease|area block`` - the key used by the equipment failure table."""
    return "|".join(
        (
            iso_date(record.get("DATE_OCCURRED", "")),
            (record.get("MILITARY_TIME") or "").strip(),
            (record.get("LEASE_NUMBER") or "").strip(),
            (record.get("AREA_BLOCK") or "").strip(),
        )
    )


def _lease_of(text: str) -> str:
    text = (text or "").strip().upper()
    m = re.fullmatch(r"(?:OCS[- ]?)?([GAPY])[- ]?(\d{4,5})", text)
    return f"{m.group(1)}{int(m.group(2)):05d}" if m else ""


def read_incidents(path: Path) -> list[Incident]:
    """Records of ``mv_acc_investigations.txt``; tab, comma or pipe delimited."""
    return parse_incidents(Path(path).read_bytes(), Path(path).name)


def parse_incidents(data: bytes, name: str) -> list[Incident]:
    """Incident records from the bytes of an investigations file called ``name``."""
    raw = data.decode("utf-8-sig", errors="replace")
    header = raw.splitlines()[0] if raw else ""
    delimiter = max(("\t", ",", "|"), key=header.count)
    reader = csv.DictReader(io.StringIO(raw), delimiter=delimiter)
    names = {n.strip().upper() for n in reader.fieldnames or ()}
    needed = {"DATE_OCCURRED", "AREA_BLOCK", "PANEL_DISTRICT"}
    if not needed <= names:
        raise ValueError(f"{name} lacks column(s): {', '.join(sorted(needed - names))}")
    out = []
    for rec in reader:
        rec = {(k or "").strip().upper(): (v or "") for k, v in rec.items()}
        date = iso_date(rec.get("DATE_OCCURRED", ""))
        out.append(
            Incident(
                key=incident_key(rec),
                date=date,
                area_block=normalise_area_block(rec.get("AREA_BLOCK", "")),
                lease=_lease_of(rec.get("LEASE_NUMBER", "")),
                panel_district=rec.get("PANEL_DISTRICT", "").strip().upper(),
                incident_type=re.sub(r"\s+", " ", rec.get("ACCIDENT_TYPE", "")).strip(" -"),
                status=rec.get("STATUS", "").strip(),
            )
        )
    return out


# --- matching ------------------------------------------------------------------


def _shift(date: str, days: int) -> str:
    return (dt.date.fromisoformat(date) + dt.timedelta(days=days)).isoformat()


def _kind_agrees(incident: Incident, kind: str) -> bool:
    return incident.panel_district.lower() == kind


def match_report(row: IndexRow, by_date_block, by_date_lease) -> tuple[list[Incident], str, str, str]:
    """(incidents, basis, confidence, reason). One incident means a match."""
    if not row.incident_date:
        return [], "", "", "no_date"
    same_day: list[Incident] = []  # several same-day block candidates, kept for the report
    if row.area_block:
        cands = by_date_block.get((row.incident_date, row.area_block), [])
        if len(cands) == 1:
            conf = "high" if _kind_agrees(cands[0], row.report_kind) else "medium"
            return cands, "date+area_block", conf, ""
        if len(cands) > 1:
            agree = [c for c in cands if _kind_agrees(c, row.report_kind)]
            if len(agree) == 1:
                return agree, "date+area_block+kind", "high", ""
            same_day = cands
    if row.lease:
        cands = by_date_lease.get((row.incident_date, row.lease), [])
        if len(cands) == 1:
            return cands, "date+lease", "high", ""
        if len(cands) > 1:
            return cands, "", "", "ambiguous"
    if same_day:
        return same_day, "", "", "ambiguous"
    if row.area_block:
        cands = [
            c
            for d in (-1, 1)
            for c in by_date_block.get((_shift(row.incident_date, d), row.area_block), [])
        ]
        if len(cands) == 1:
            return cands, "area_block+date_1d", "low", ""
        if len(cands) > 1:
            return cands, "", "", "ambiguous"
        return [], "", "", "no_incident"
    return [], "", "", "no_area_block" if not row.lease else "no_incident"


def match(index: Iterable[IndexRow], incidents: Sequence[Incident]) -> MatchResult:
    by_date_block: dict[tuple[str, str], list[Incident]] = defaultdict(list)
    by_date_lease: dict[tuple[str, str], list[Incident]] = defaultdict(list)
    for inc in incidents:
        if inc.area_block:
            by_date_block[(inc.date, inc.area_block)].append(inc)
        if inc.lease:
            by_date_lease[(inc.date, inc.lease)].append(inc)
    result = MatchResult()
    matched_keys: set[str] = set()
    for row in index:
        cands, basis, conf, reason = match_report(row, by_date_block, by_date_lease)
        if basis:
            inc = cands[0]
            matched_keys.add(inc.key)
            result.matches.append(
                {
                    "incident_key": inc.key,
                    "incident_year": inc.year,
                    "incident_type": inc.incident_type,
                    "report_id": row.report_id,
                    "report_kind": row.report_kind,
                    "report_url": row.url,
                    "match_basis": basis,
                    "confidence": conf,
                }
            )
        else:
            result.unmatched_reports.append(
                {
                    "report_id": row.report_id,
                    "report_kind": row.report_kind,
                    "incident_date": row.incident_date,
                    "area_block": row.area_block,
                    "lease": row.lease,
                    "url": row.url,
                    "reason": reason,
                    "candidates": ";".join(c.key for c in cands),
                }
            )
    result.matches.sort(key=lambda m: (m["incident_key"], m["report_url"]))
    for inc in sorted(incidents, key=lambda i: i.key):
        if inc.key not in matched_keys:
            result.unmatched_incidents.append(
                {
                    "incident_key": inc.key,
                    "incident_year": inc.year,
                    "panel_district": inc.panel_district,
                    "incident_type": inc.incident_type,
                    "status": inc.status,
                }
            )
    return result


def counts_by_year(incidents: Sequence[Incident], result: MatchResult) -> list[dict]:
    """Per incident year: incidents, incidents with a report link, and the share."""
    linked = {m["incident_key"] for m in result.matches}
    total, with_link = Counter(), Counter()
    for inc in incidents:
        if not inc.year:
            continue
        total[inc.year] += 1
        with_link[inc.year] += inc.key in linked
    return [
        {
            "year": int(y),
            "incidents": total[y],
            "incidents_with_report": with_link[y],
            "share": round(with_link[y] / total[y], 4) if total[y] else 0.0,
        }
        for y in sorted(total)
    ]


def report_url_lookup(matches: Iterable[Mapping[str, str]]) -> dict[str, str]:
    """incident key -> report URL(s), ``" ; "``-joined when an incident has several."""
    urls: dict[str, list[str]] = defaultdict(list)
    for m in matches:
        if m["report_url"] not in urls[m["incident_key"]]:
            urls[m["incident_key"]].append(m["report_url"])
    return {k: " ; ".join(sorted(v)) for k, v in urls.items()}


# --- writing -------------------------------------------------------------------


OUTPUTS = (
    "report_index.csv",
    "report_matches.csv",
    "unmatched_reports.csv",
    "unmatched_incidents.csv",
    "report_counts.json",
)


def _csv_bytes(columns: Sequence[str], rows: Iterable[Mapping]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: row[c] for c in columns})
    return buffer.getvalue().encode("utf-8")


def run(sources_root: Path, incidents_path: Path, out_dir: Path) -> dict:
    """Build every output from frozen inputs, check them, then publish all five.

    Inputs are hashed before the first parse and again after rendering; outputs
    are staged and checked before any file under ``out_dir`` is replaced (#1048).
    """
    found, missing = _discover(sources_root, (DISTRICT_SOURCE, PANEL_SOURCE))
    inputs: dict[str, Path] = {"incidents": Path(incidents_path)}
    for source_id, (latest_path, links_path) in found.items():
        inputs[f"{source_id}/latest"] = latest_path
        inputs[f"{source_id}/links"] = links_path
    summary: dict = {}

    def render(frozen, stage) -> None:
        listings = {
            source_id: _parse_listing(
                source_id,
                frozen.bytes[f"{source_id}/latest"],
                frozen.bytes[f"{source_id}/links"],
                frozen.sha256[f"{source_id}/links"],
                links_path.parent.name,
            )
            for source_id, (_, links_path) in found.items()
        }
        index, provenance, missed = _index_from(listings, missing)
        incidents = parse_incidents(frozen.bytes["incidents"], Path(incidents_path).name)
        result = match(index, incidents)
        stage.write(
            "report_index.csv", _csv_bytes(INDEX_COLUMNS, (r.as_record() for r in index))
        )
        stage.write("report_matches.csv", _csv_bytes(MATCH_COLUMNS, result.matches))
        stage.write(
            "unmatched_reports.csv",
            _csv_bytes(UNMATCHED_REPORT_COLUMNS, result.unmatched_reports),
        )
        stage.write(
            "unmatched_incidents.csv",
            _csv_bytes(UNMATCHED_INCIDENT_COLUMNS, result.unmatched_incidents),
        )
        summary.update(
            {
                "listings": provenance,
                "missing_listings": missed,
                "incident_file": {
                    "path_name": Path(incidents_path).name,
                    "sha256": frozen.sha256["incidents"],
                    "records": len(incidents),
                },
                "reports_indexed": len(index),
                "reports_matched": len(result.matches),
                "reports_unmatched": dict(
                    Counter(r["reason"] for r in result.unmatched_reports)
                ),
                "matches_by_confidence": dict(
                    Counter(m["confidence"] for m in result.matches)
                ),
                "unmatched_incidents": len(result.unmatched_incidents),
                "unmatched_investigated_incidents": sum(
                    row["panel_district"] in {"DISTRICT", "PANEL"}
                    for row in result.unmatched_incidents
                ),
                "undated_incidents": sum(not inc.date for inc in incidents),
                "by_year": counts_by_year(incidents, result),
            }
        )
        stage.write(
            "report_counts.json", (json.dumps(summary, indent=2) + "\n").encode("utf-8")
        )

    snapshot = build_artifacts(inputs, OUTPUTS, render)
    out_dir = Path(out_dir)
    publish_artifacts(snapshot, {name: out_dir / name for name in OUTPUTS})
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m worldenergydata.hse.report_index",
        description="Index BSEE investigation report links and match them to incident records",
    )
    parser.add_argument("--sources-root", required=True, type=Path, help="HSE refresh output root")
    parser.add_argument(
        "--incidents", required=True, type=Path, help="mv_acc_investigations.txt (extracted)"
    )
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        summary = run(args.sources_root, args.incidents, args.out_dir)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"reports {summary['reports_indexed']}, matched {summary['reports_matched']}, "
        f"unmatched {sum(summary['reports_unmatched'].values())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
