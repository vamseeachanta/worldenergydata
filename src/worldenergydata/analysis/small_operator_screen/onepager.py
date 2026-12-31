"""One page per operator from the small-operator screen on BSEE OGOR-A data.

The page shows, for one operator of record:

* summary counts and oil volumes at the cutoff month;
* monthly oil rate per well against wells of other operators in the same
  BOEM fields (the production trend versus peers);
* idle wells (zero oil at the cutoff after earlier production);
* the top ranked wells from the screen with every input behind each score;
* a "What this data cannot tell you" section, which no option removes;
* the data sources with file digests and dates.

Missing values are printed as ``not captured``; nothing is filled in. Method:
docs/data-sources/onshore/operator-onepager.md.
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from datetime import date
from html import escape
from pathlib import Path
from statistics import median

from pandas.api.types import is_integer

from .ogor_input import OGOR_SOURCE, read_ogor_csv, screen_data_from_ogor
from .screen import _integer, _number, _text, run_screen
from .validation import unique_object

GAP = "not captured"
OGOR_URL = "https://www.data.bsee.gov/Main/OGOR-A.aspx"
METHOD_DOC = "docs/data-sources/onshore/operator-onepager.md"
SIGNAL_LABELS = (
    ("underperformance", "Rate deficit vs peers"),
    ("decline", "Decline excess"),
    ("step_change", "Step-change excess"),
    ("erratic", "CV excess"),
    ("idle", "Idle months"),
)
# Fixed statements; they appear on every page in addition to the screen's
# own limitations and cannot be switched off.
CANNOT_TELL = (
    "Whether any work on a well would raise its rate, by how much, or at what "
    "cost. The screen predicts no uplift and contains no economics.",
    "Reservoir pressure, water cut trend, artificial-lift type or well "
    "condition. OGOR-A lift codes are not decoded in this repository.",
    "Whether two operator numbers are one company. Mergers and name changes "
    "are not reconciled.",
    "The operator's full portfolio. Counts cover wells in the supplied extract only.",
    "How well the ranking finds wells that were later reworked. The "
    "validation gate needs documented cases; recall and false-positive rate "
    "are not claimed unless the validation gate in the summary reads PASS.",
)
MAX_IDLE_ROWS = 5
MAX_FIELDS = 4
# Display limits that keep the page to one printed sheet (US letter); the
# one-page test covers a page filled to every limit.
MAX_TOP = 5
MAX_TREND_MONTHS = 12


def _days(month: str) -> int:
    year, number = (int(part) for part in month.split("-"))
    return calendar.monthrange(year, number)[1]


def _shift(month: str, offset: int) -> str:
    year, number = (int(part) for part in month.split("-"))
    index = year * 12 + number - 1 + offset
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _rates(well: dict) -> dict[str, float | None]:
    """Calendar-day oil rate (bopd) per reported month; None if volume blank."""
    # Wells excluded for missing metadata still contribute reported volumes.
    rates = {}
    for row in well["production"]:
        month, volume = row["month"], row["oil_bbl"]
        if month in rates:
            raise ValueError("duplicate production month")
        rates[month] = (
            None if volume is None else _number(volume, "oil_bbl") / _days(month)
        )
    return rates


def file_source(path: Path) -> dict:
    """Name, SHA-256 and reported month range of one OGOR-A extract file."""
    frame = read_ogor_csv(path)
    months = sorted(
        {str(value).replace('"', "").strip() for value in frame["PRODUCTION_DATE"]}
    )
    return {
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "rows": len(frame),
        "first_month": f"{months[0][:4]}-{months[0][4:]}" if months else None,
        "last_month": f"{months[-1][:4]}-{months[-1][4:]}" if months else None,
    }


def _trend(wells: list[dict], operator_no: str, months: list[str]) -> dict:
    own = [well for well in wells if well["operator_no"] == operator_no]
    fields = {well["field_key"] for well in own if well.get("field_key")}
    peers = [
        well
        for well in wells
        if well["operator_no"] != operator_no and well.get("field_key") in fields
    ]
    own_rates = [_rates(well) for well in own]
    peer_rates = [_rates(well) for well in peers]
    rows = []
    for month in months:
        mine = [rates[month] for rates in own_rates if rates.get(month) is not None]
        theirs = [rates[month] for rates in peer_rates if rates.get(month) is not None]
        rows.append(
            {
                "month": month,
                "operator_bopd": sum(mine) if mine else None,
                "operator_wells": len(mine),
                "operator_median_bopd": median(mine) if mine else None,
                "peer_median_bopd": median(theirs) if theirs else None,
                "peer_wells": len(theirs),
            }
        )
    return {
        "fields": sorted(fields),
        "peer_operators": len({well["operator_no"] for well in peers}),
        "peer_wells": len(peers),
        "rows": rows,
    }


def _idle(
    wells: list[dict], screened: dict, as_of: str
) -> tuple[list[dict], list[str]]:
    """Wells with zero oil at the cutoff after earlier production, and wells
    whose cutoff month is unreported or blank (unknown, not zero).

    The zero run is counted only while months are reported as zero. If a
    missing or blank month interrupts it before a positive month, the last
    positive month is still shown but the run length is unknown.
    """
    idle, unreported = [], []
    for well in wells:
        rates = _rates(well)
        if rates.get(as_of) is None:
            unreported.append(well["well_key"])
            continue
        if rates[as_of] != 0:
            continue
        cursor = as_of
        while rates.get(cursor) == 0:
            cursor = _shift(cursor, -1)
        contiguous = (rates.get(cursor) or 0) > 0
        earlier = [
            month
            for month, rate in rates.items()
            if month < as_of and rate and rate > 0
        ]
        last = max(earlier) if earlier else None
        row = screened.get(well["well_key"])
        signal = row["signals"]["idle"] if row else None
        if signal is None:
            status = None
        elif signal["status"] != "EVALUATED":
            status = "not evaluated"
        elif signal["prior_rate_bopd"] < signal["min_prior_rate_bopd"]:
            status = "prior rate below minimum"
        else:
            status = "triggered" if signal["triggered"] else "below threshold"
        idle.append(
            {
                "well_key": well["well_key"],
                "field_key": well.get("field_key"),
                "last_positive_month": last,
                "prior_rate_bopd": rates[last] if last else None,
                "zero_months": _months_between(cursor, as_of) if contiguous else None,
                "gap_before_zeros": bool(last) and not contiguous,
                "signal": status,
            }
        )
    idle.sort(key=lambda row: (-(row["prior_rate_bopd"] or 0), row["well_key"]))
    return idle, sorted(unreported)


def _months_between(start: str, end: str) -> int:
    first = [int(part) for part in start.split("-")]
    last = [int(part) for part in end.split("-")]
    return (last[0] - first[0]) * 12 + last[1] - first[1]


def build_page(
    data: dict,
    result: dict,
    operator_no: str,
    sources: list[dict],
    top: int = 5,
    retrieved: str | None = None,
) -> dict:
    """Collect every figure for one operator's page from screen inputs and output.

    ``data`` is the screen input (``registry`` and ``wells``) and ``result`` the
    :func:`run_screen` output for the same data. Supply a nonblank registry
    operator number, a list of :func:`file_source` records, an integer top
    count from 1 to 5 and an optional YYYY-MM-DD retrieval date. Each field
    key is nonblank text or missing. Missing keys share the gap label.
    Coverage includes every month in the lookback for each operator well
    with production_basis="well". Absent rows and None volumes are gaps.
    Reported zeros count toward coverage.
    """
    if not isinstance(data, dict) or not isinstance(result, dict):
        raise TypeError("data and result must be screen dictionaries")
    _text(operator_no, "operator_no")
    if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
        raise TypeError("sources must be a list of file source records")
    if retrieved is not None:
        try:
            if (
                date.fromisoformat(_text(retrieved, "retrieved")).isoformat()
                != retrieved
            ):
                raise ValueError
        except ValueError as exc:
            raise ValueError("retrieved must use YYYY-MM-DD") from exc
    if not is_integer(top):
        raise TypeError("top must be an integer")
    top = _integer(int(top), "top")
    if top > MAX_TOP:
        raise ValueError(f"top must be 1 to {MAX_TOP} wells to fit one page")
    registry = {row["operator_no"]: row for row in data["registry"]}
    if operator_no not in registry:
        raise KeyError(f"operator {operator_no!r} is not in the registry")
    config = result["config"]
    as_of = config["as_of"]
    months = [_shift(as_of, -offset) for offset in range(config["history_months"])][
        ::-1
    ]
    # Every operator well counts toward the inventory and the exclusion list;
    # only well-basis production feeds the rate, volume, idle and trend figures.
    inventory = [well for well in data["wells"] if well["operator_no"] == operator_no]
    keys = {well["well_key"] for well in inventory}
    attributed = [
        well for well in data["wells"] if well.get("production_basis") == "well"
    ]
    wells = [well for well in attributed if well["operator_no"] == operator_no]
    screened = {
        row["well_key"]: row for row in result["wells"] if row["well_key"] in keys
    }
    ranked = sorted(screened.values(), key=lambda row: row["rank"])
    operator = next(
        (row for row in result["operators"] if row["operator_no"] == operator_no), None
    )
    vintage = {well["well_key"]: well.get("first_production_year") for well in wells}
    excluded = [row for row in result["excluded"] if row["well_key"] in keys]
    idle, unreported = _idle(wells, screened, as_of)
    at_cutoff = [_rates(well).get(as_of) for well in wells]
    reported = [rate for rate in at_cutoff if rate is not None]
    window_bbl = [
        row["oil_bbl"]
        for well in wells
        for row in well["production"]
        if row["month"] in months and row["oil_bbl"] is not None
    ]
    fields: dict[str, int] = {}
    for well in inventory:
        key = well.get("field_key")
        field = GAP if key is None else _text(key, "field_key")
        fields[field] = fields.get(field, 0) + 1
    return {
        "operator_no": operator_no,
        "operator_name": registry[operator_no].get("operator_name"),
        "as_of": as_of,
        "months": months,
        "policy_source": config["policy_source"],
        "summary": {
            "wells_in_extract": len(inventory),
            "well_basis_count": len(wells),
            "well_months_missing": len(wells) * len(months) - len(window_bbl),
            "wells_screened": len(screened),
            "wells_excluded": len(excluded),
            "candidate_wells": sum(
                any(signal["triggered"] for signal in row["signals"].values())
                for row in ranked
            ),
            "fields": sorted(fields.items(), key=lambda item: (-item[1], item[0])),
            "oil_bopd_at_cutoff": sum(reported) if reported else None,
            "wells_reporting_at_cutoff": len(reported),
            "wells_producing_at_cutoff": sum(rate > 0 for rate in reported),
            "oil_bbl_window": sum(window_bbl) if window_bbl else None,
            "rank": operator["rank"] if operator else None,
            "in_size_band": operator is not None,
            "operators_ranked": sum(
                row["rank"] is not None for row in result["operators"]
            ),
            "score": operator["score"] if operator else None,
            "field_hhi": operator["concentration"]["hhi"] if operator else None,
            "size_band": (config["min_operator_wells"], config["max_operator_wells"]),
        },
        "trend": _trend(attributed, operator_no, months[-MAX_TREND_MONTHS:]),
        "idle": idle,
        "unreported": unreported,
        "candidates": [
            {**row, "first_production_year": vintage.get(row["well_key"])}
            for row in ranked[:top]
        ],
        "candidates_total": len(ranked),
        "excluded": excluded,
        "thresholds": config["thresholds"],
        "validation_status": result["validation"]["status"],
        "limits": list(result["limitations"]),
        "sources": sources,
        "retrieved": retrieved,
        "input_sha256": result.get("input_sha256"),
    }


# --- formatting -------------------------------------------------------------


def _num(value: float | int | None, digits: int = 1, unit: str = "") -> str:
    if value is None:
        return GAP
    text = f"{value:,.{digits}f}" if isinstance(value, float) else f"{value:,}"
    return f"{text} {unit}".rstrip()


def _float(value: float | int | None) -> float | None:
    return None if value is None else float(value)


def _signal_text(
    signal: dict, name: str, current: float | None, zero_months: int | None
) -> tuple[str, str]:
    """(result, inputs) for one signal: value vs threshold, then its inputs."""
    if signal["status"] != "EVALUATED" or (name == "idle" and zero_months is None):
        if name == "idle":
            if current is None:
                return "not evaluated", "cutoff oil unknown"
            if current == 0:
                return "not evaluated", "zero at cutoff, duration unknown"
            return "not evaluated", "not idle at cutoff"
        return "not evaluated", f"{_count(signal['peer_count'], 'peer')}"
    threshold = signal["threshold"]
    if name == "idle":
        # The screen zeros its scoring input when the prior rate is too low.
        mark = "≥" if zero_months >= threshold else "<"
        prior, minimum = signal["prior_rate_bopd"], signal["min_prior_rate_bopd"]
        inputs = f"prior {prior:.1f}"
        if prior < minimum:
            inputs += f" < {minimum:.1f}"
        return f"{zero_months} {mark} {threshold}", f"{inputs} bopd"
    mark = "≥" if signal["triggered"] else "<"
    if signal["value"] == threshold == 0:
        mark = "="
    result = f"{signal['value']:.2f} {mark} {threshold:.2f}"
    if mark == "=":
        result += " (positive excess required)"
    digits = 1 if name == "underperformance" else 2
    inputs = (
        f"{_num(_float(signal['observed']), digits)} vs "
        f"{_num(_float(signal['peer_median']), digits)}, n={signal['peer_count']}"
    )
    return result, inputs


def _summary_rows(page: dict) -> list[tuple[str, str]]:
    """Format totals and coverage from a page returned by build_page."""
    summary = page["summary"]
    wells = summary["well_basis_count"]
    reporting = summary["wells_reporting_at_cutoff"]
    rate = _num(summary["oil_bopd_at_cutoff"], 1, "bopd")
    if reporting:
        rate += (
            f" from {_count(reporting, 'reporting well')}, "
            f"{summary['wells_producing_at_cutoff']} above zero"
        )
        if reporting < wells:
            rate += f", {wells - reporting} missing"
    elif wells:
        rate += f" ({_count(wells, 'well')} without data)"
    volume = _num(summary["oil_bbl_window"], 0, "bbl")
    missing = summary["well_months_missing"]
    if missing:
        volume += f" ({missing} of {wells * len(page['months'])} well-months missing)"
    low, high = summary["size_band"]
    if summary["rank"] is not None:
        rank = (
            f"{summary['rank']} of {summary['operators_ranked']} "
            f"(score {_num(summary['score'], 2)}, field HHI {_num(summary['field_hhi'], 2)})"
        )
    elif summary["in_size_band"]:
        rank = "not ranked: no evaluated wells"
    else:
        rank = (
            f"not ranked: outside the {low}–{high} well size band of the screen policy"
        )
    fields = summary["fields"][:MAX_FIELDS]
    more = len(summary["fields"]) - len(fields)
    field_text = ", ".join(
        f"{name} ({_count(count, 'well')})" for name, count in fields
    )
    if more:
        field_text += f", and {more} more"
    return [
        ("Oil wells in extract", str(summary["wells_in_extract"])),
        (
            "Wells screened / excluded",
            f"{summary['wells_screened']} / {summary['wells_excluded']}",
        ),
        ("Wells at or over a threshold", str(summary["candidate_wells"])),
        ("BOEM fields", field_text or GAP),
        (f"Oil rate at {page['as_of']}", rate),
        (f"Oil, {page['months'][0]} to {page['months'][-1]}", volume),
        ("Operator rank in screen", rank),
        ("Validation gate", page["validation_status"]),
    ]


def _source_lines(page: dict, compact: bool) -> list[str]:
    """Source and date lines. With ``compact`` (HTML) and more than two
    extract files, the files are summarised on one line; the Markdown copy
    always lists each file with its full digest."""
    lines = [
        f"{OGOR_SOURCE}, {OGOR_URL}. Retrieved: {page['retrieved'] or GAP}.",
    ]
    files = [
        f"{source['file']}: {source['rows']} rows, production months "
        f"{source['first_month'] or GAP} to {source['last_month'] or GAP}, "
        f"SHA-256 {source['sha256']}"
        for source in page["sources"]
    ]
    sources = page["sources"]
    if compact and len(files) > 2:
        firsts = [row["first_month"] for row in sources if row["first_month"]]
        lasts = [row["last_month"] for row in sources if row["last_month"]]
        lines.append(
            f"{len(sources)} extract files, {sources[0]['file']} to "
            f"{sources[-1]['file']}: {sum(row['rows'] for row in sources):,} rows, "
            f"production months {min(firsts) if firsts else GAP} to "
            f"{max(lasts) if lasts else GAP}. Per-file SHA-256 digests are in the "
            "Markdown copy of this page."
        )
    else:
        lines += files
    lines.append(
        f"Screen cutoff {page['as_of']}, lookback {len(page['months'])} months. "
        f"Policy: {page['policy_source']}."
    )
    lines.append(
        f"Method: {METHOD_DOC}. Screen input SHA-256 (policy and extracts): "
        f"{page['input_sha256'] or GAP}"
    )
    return lines


def _idle_rows(page: dict) -> list[list[str]]:
    return [
        [
            row["well_key"],
            row["field_key"] or GAP,
            row["last_positive_month"] or "no earlier production in extract",
            _num(row["prior_rate_bopd"], 1, "bopd"),
            (
                f"{GAP}: unreported or blank month before the zeros"
                if row.get("gap_before_zeros")
                else _num(row["zero_months"], 0)
            ),
            row["signal"] or "well not screened",
        ]
        for row in page["idle"][:MAX_IDLE_ROWS]
    ]


def _candidate_rows(page: dict) -> list[list[str]]:
    rows = []
    durations = {well["well_key"]: well["zero_months"] for well in page["idle"]}
    for row in page["candidates"]:
        current = row["signals"]["underperformance"]["observed"]
        cells = [
            str(row["rank"]),
            row["well_key"],
            row["field_key"],
            str(row["first_production_year"]) if row["first_production_year"] else GAP,
            _num(_float(current), 1, "bopd"),
            _num(float(row["score"]), 1),
        ]
        for name, _ in SIGNAL_LABELS:
            result, inputs = _signal_text(
                row["signals"][name], name, current, durations.get(row["well_key"])
            )
            cells.append(f"{result}; {inputs}")
        rows.append(cells)
    return rows


IDLE_HEAD = [
    "Well (API)",
    "Field",
    "Last month with oil",
    "Rate that month",
    "Zero months to cutoff",
    "Idle signal",
]
CANDIDATE_HEAD = [
    "Rank",
    "Well (API)",
    "Field",
    "First prod. year",
    "Rate at cutoff",
    "Score",
    *(label for _, label in SIGNAL_LABELS),
]
CANDIDATE_NOTE = (
    "Each signal cell reads: value ≥/< threshold; own value vs peer median, "
    "n = peers (rates in bopd, other metrics are fractions). Idle reads: zero "
    "months ≥/< threshold months; rate before the zero run."
)
TREND_ROWS = (
    ("operator_bopd", "Operator total, bopd"),
    ("operator_wells", "Operator wells reporting"),
    ("operator_median_bopd", "Operator median per well, bopd"),
    ("peer_median_bopd", "Peer median per well, bopd"),
    ("peer_wells", "Peer wells reporting"),
)


def _trend_head(page: dict) -> list[str]:
    return ["Month", *(row["month"] for row in page["trend"]["rows"])]


def _trend_rows(page: dict) -> list[list[str]]:
    """Format each displayed month of a build_page result, including gaps."""
    rows = []
    wells = page["summary"]["well_basis_count"]
    for key, label in TREND_ROWS:
        values = [row[key] for row in page["trend"]["rows"]]
        rows.append([label, *(_num(value, 1) for value in values)])
        if key == "operator_wells" and any(count < wells for count in values):
            rows.append(["Operator wells missing", *(str(wells - n) for n in values)])
    return rows


def _peer_text(page: dict) -> str:
    trend = page["trend"]
    fields = ", ".join(trend["fields"][:MAX_FIELDS]) or GAP
    if len(trend["fields"]) > MAX_FIELDS:
        fields += f" and {len(trend['fields']) - MAX_FIELDS} more"
    text = (
        f"Peers: {_count(trend['peer_wells'], 'oil well')} of "
        f"{_count(trend['peer_operators'], 'other operator')} in the same fields "
        f"({fields}). Each well's history is assigned to its operator of record "
        "at the cutoff. Rates are calendar-day oil rates from monthly volumes."
    )
    if len(page["months"]) > len(trend["rows"]):
        text += (
            f" Shown: last {len(trend['rows'])} of the "
            f"{len(page['months'])}-month lookback."
        )
    return text


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _limits(page: dict) -> list[str]:
    """Fixed statements first, then the screen's own; the fixed ones are added
    here, at render time, so no page content or option can drop them."""
    return [
        *CANNOT_TELL,
        *(text for text in page.get("limits", []) if text not in CANNOT_TELL),
    ]


def _title(page: dict) -> str:
    name = page["operator_name"] or "name not captured"
    return f"Operator {page['operator_no']} ({name}): well screen, {page['as_of']}"


# --- Markdown ---------------------------------------------------------------


def _md_table(head: list[str], rows: list[list[str]]) -> list[str]:
    def clean(cell: str) -> str:
        return cell.replace("|", "/")

    return [
        "| " + " | ".join(head) + " |",
        "| " + " | ".join("---" for _ in head) + " |",
        *(
            "| "
            + " | ".join(clean(cell) for cell in [*row, *[""] * (len(head) - len(row))])
            + " |"
            for row in rows
        ),
    ]


def render_markdown(page: dict) -> str:
    lines = [f"# {_title(page)}", ""]
    lines += [
        "Descriptive screen of public monthly production. It ranks wells; it",
        "predicts no production gain.",
        "",
        "## Summary",
        "",
    ]
    lines += _md_table(["Item", "Value"], [list(row) for row in _summary_rows(page)])
    lines += ["", "## Production trend vs peers", "", _peer_text(page), ""]
    lines += _md_table(_trend_head(page), _trend_rows(page))
    lines += ["", "## Idle wells", ""]
    if page["idle"]:
        lines += _md_table(IDLE_HEAD, _idle_rows(page))
        hidden = len(page["idle"]) - MAX_IDLE_ROWS
        if hidden > 0:
            lines += ["", f"{hidden} more idle wells are not shown."]
    else:
        lines.append(f"No well reported zero oil at {page['as_of']}.")
    if page["unreported"]:
        lines += [
            "",
            f"No report or blank volume for {page['as_of']} (unknown, not zero): "
            + ", ".join(page["unreported"])
            + ".",
        ]
    lines += ["", "## Top wells in the screen", ""]
    if page["candidates"]:
        lines.append(
            f"Showing {len(page['candidates'])} of {page['candidates_total']} "
            f"screened wells. {CANDIDATE_NOTE}"
        )
        lines.append("")
        lines += _md_table(CANDIDATE_HEAD, _candidate_rows(page))
    else:
        lines.append("No well of this operator was screened.")
    if page["excluded"]:
        lines += [
            "",
            "Excluded from the screen: "
            + "; ".join(
                f"{row['well_key']} ({row['reason']})" for row in page["excluded"]
            )
            + ".",
        ]
    lines += ["", "## What this data cannot tell you", ""]
    lines += [f"- {text}" for text in _limits(page)]
    lines += ["", "## Data sources and dates", ""]
    lines += [f"- {text}" for text in _source_lines(page, compact=False)]
    return "\n".join(lines) + "\n"


# --- HTML -------------------------------------------------------------------

INTRO = (
    "Descriptive screen of public monthly production. "
    "It ranks wells; it predicts no production gain."
)
STYLE = """
@page { size: letter; margin: 9mm; }
* { box-sizing: border-box; }
body { margin: 0; font: 7.6pt/1.25 "Helvetica Neue", Arial, sans-serif; color: #1b2a33;
  background: #fff; }
main { max-width: 196mm; margin: 0 auto; }
h1 { font-size: 11pt; margin: 0 0 1mm; }
h2 { font-size: 9pt; margin: 2.5mm 0 1mm; border-bottom: 0.3mm solid #7a8a94; }
p { margin: 0 0 1mm; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 0.2mm solid #b8c2c8; padding: 0.6mm 1mm; text-align: left;
  vertical-align: top; }
th { background: #eef2f4; font-weight: 600; }
td.n { text-align: right; white-space: nowrap; }
.cols { display: grid; grid-template-columns: 1.15fr 1fr; gap: 3mm; }
.small { font-size: 6.8pt; }
ul { margin: 0; padding-left: 4mm; }
li { margin: 0; }
svg { width: 100%; height: auto; }
footer { font-size: 6.5pt; color: #44525b; overflow-wrap: anywhere; }
.summary td:first-child { white-space: nowrap; width: 1%; }
#cannot-tell ul { columns: 2; column-gap: 6mm; }
#cannot-tell li { break-inside: avoid; }
.trend table { table-layout: fixed; }
.trend th:first-child { width: 30mm; }
.trend td, .trend th { padding: 0.4mm 0.6mm; font-size: 6.5pt; }
"""


def _html_table(
    head: list[str], rows: list[list[str]], numeric: set[int] = frozenset()
) -> str:
    out = ["<table><tr>", *(f"<th>{escape(cell)}</th>" for cell in head), "</tr>"]
    for row in rows:
        out.append("<tr>")
        for index, cell in enumerate(row):
            klass = ' class="n"' if index in numeric else ""
            if index == len(row) - 1 and len(row) < len(head):
                # A short row spans the remaining columns.
                klass = f' colspan="{len(head) - index}"'
            out.append(f"<td{klass}>{escape(cell)}</td>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def _chart(page: dict) -> str:
    """Inline SVG: operator and peer median per-well oil rate by month."""
    rows = page["trend"]["rows"]
    series = (
        ("operator_median_bopd", "#1f5f8b", "Operator median per well"),
        ("peer_median_bopd", "#b0602a", "Peer median per well"),
    )
    values = [row[key] for row in rows for key, _, _ in series if row[key] is not None]
    if not values:
        return f"<p>Chart: {GAP} (no reported rates in the lookback window).</p>"
    # Plot geometry is presentation only; the table carries the numbers.
    width, height, left, right, top, bottom = 360, 96, 44, 8, 8, 22
    top_value = max(values) or 1.0
    span = max(len(rows) - 1, 1)

    def x(index: int) -> float:
        return left + (width - left - right) * index / span

    def y(value: float) -> float:
        return top + (height - top - bottom) * (1 - value / top_value)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'role="img" aria-label="Median oil rate per well, operator and peers, bopd">',
        f'<line x1="{left}" y1="{y(0):.1f}" x2="{width - right}" y2="{y(0):.1f}" '
        'stroke="#7a8a94" stroke-width="0.6"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{y(0):.1f}" '
        'stroke="#7a8a94" stroke-width="0.6"/>',
        f'<text x="{left - 3}" y="{top + 3}" font-size="7" text-anchor="end">'
        f"{top_value:,.1f}</text>",
        f'<text x="{left - 3}" y="{y(0):.1f}" font-size="7" text-anchor="end">0</text>',
        f'<text x="4" y="{(height - bottom) / 2:.1f}" font-size="7">bopd</text>',
        f'<text x="{left}" y="{height - 10}" font-size="7">{rows[0]["month"]}</text>',
        f'<text x="{width - right}" y="{height - 10}" font-size="7" text-anchor="end">'
        f"{rows[-1]['month']}</text>",
    ]
    for number, (key, color, label) in enumerate(series):
        segment: list[str] = []
        segments = []
        for index, row in enumerate(rows):
            if row[key] is None:
                if segment:
                    segments.append(segment)
                segment = []
                continue
            segment.append(f"{x(index):.1f},{y(row[key]):.1f}")
        if segment:
            segments.append(segment)
        for points in segments:
            parts.append(
                f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" '
                'stroke-width="1.4"/>'
            )
            parts += [
                f'<circle cx="{point.split(",")[0]}" cy="{point.split(",")[1]}" r="1.6" '
                f'fill="{color}"/>'
                for point in points
            ]
        legend_x = left + 4 + number * 130
        parts.append(
            f'<rect x="{legend_x}" y="{height - 7}" width="8" height="3" fill="{color}"/>'
            f'<text x="{legend_x + 11}" y="{height - 4}" font-size="7">{label}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def render_html(page: dict) -> str:
    """Self-contained HTML (inline CSS and SVG, no external requests)."""
    title = escape(_title(page))
    summary = _html_table(["Item", "Value"], [list(row) for row in _summary_rows(page)])
    months = len(page["trend"]["rows"])
    trend = _html_table(_trend_head(page), _trend_rows(page), set(range(1, months + 1)))
    if page["idle"]:
        idle = _html_table(IDLE_HEAD, _idle_rows(page), {3, 4})
        hidden = len(page["idle"]) - MAX_IDLE_ROWS
        if hidden > 0:
            idle += f"<p>{hidden} more idle wells are not shown.</p>"
    else:
        idle = f"<p>No well reported zero oil at {escape(page['as_of'])}.</p>"
    if page["unreported"]:
        idle += (
            f"<p>No report or blank volume for {escape(page['as_of'])} (unknown, not zero): "
            f"{escape(', '.join(page['unreported']))}.</p>"
        )
    if page["candidates"]:
        candidates = (
            f"<p>Showing {len(page['candidates'])} of {page['candidates_total']} "
            f"screened wells. {escape(CANDIDATE_NOTE)}</p>"
            + _html_table(CANDIDATE_HEAD, _candidate_rows(page), {0, 3, 4, 5})
        )
    else:
        candidates = "<p>No well of this operator was screened.</p>"
    if page["excluded"]:
        candidates += (
            "<p>Excluded from the screen: "
            + escape(
                "; ".join(
                    f"{row['well_key']} ({row['reason']})" for row in page["excluded"]
                )
            )
            + ".</p>"
        )
    limits = "".join(f"<li>{escape(text)}</li>" for text in _limits(page))
    cannot_tell = (
        '<section id="cannot-tell"><h2>What this data cannot tell you</h2>'
        f'<ul class="small">{limits}</ul></section>'
    )
    sources = "".join(
        f"<li>{escape(text)}</li>" for text in _source_lines(page, compact=True)
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{STYLE}</style></head>
<body><main>
<h1>{title}</h1>
<p>{INTRO}</p>
<div class="cols"><section class="summary"><h2>Summary</h2>{summary}</section>
<section><h2>Production trend vs peers</h2><p class="small">{escape(_peer_text(page))}</p>
{_chart(page)}</section></div>
<section class="trend">{trend}</section>
<section><h2>Idle wells</h2>{idle}</section>
<section class="small"><h2>Top wells in the screen</h2>{candidates}</section>
{cannot_tell}
<footer><h2>Data sources and dates</h2><ul>{sources}</ul></footer>
</main></body></html>
"""


# --- PDF --------------------------------------------------------------------


def find_chrome() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    return None


def render_pdf(html_path: Path, pdf_path: Path, chrome: str | None = None) -> int:
    """Print the HTML with headless Chrome and return the PDF page count.

    ``--no-pdf-header-footer`` stops Chrome stamping the date and file path.
    """
    chrome = chrome or find_chrome()
    if chrome is None:
        raise FileNotFoundError("no Chrome or Chromium executable on PATH")
    with ExitStack() as stack:
        profile = stack.enter_context(tempfile.TemporaryDirectory())
        env = None
        # Chrome binds SingletonSocket below TMPDIR. A long runner path can
        # exceed Linux's 108-byte sockaddr_un.sun_path and abort the browser.
        # Keep the same private scratch space reachable by a short name for
        # the lifetime of this print, including Chrome's child processes.
        socket_name = ".com.google.Chrome.scoped_dir.XXXXXX/SingletonSocket"
        socket_path = Path(profile).parent / socket_name
        if len(os.fsencode(socket_path)) >= 108 and Path("/proc/self/fd").is_dir():
            fd = os.open(profile, os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            env = dict(os.environ, TMPDIR=f"/proc/{os.getpid()}/fd/{fd}")
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={profile}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.resolve().as_uri(),
            ],
            check=True,
            env=env,
            stdout=subprocess.PIPE,
            timeout=120,
        )
    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        return len(pdf.pages)


# --- command line -----------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True, help="screen policy JSON")
    parser.add_argument("--ogor-csv", type=Path, nargs="+", required=True)
    parser.add_argument("--operator", required=True, help="BSEE operator number")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--top", type=int, default=MAX_TOP, choices=range(1, MAX_TOP + 1)
    )
    parser.add_argument(
        "--retrieved", default=None, help="date the extract was downloaded"
    )
    parser.add_argument("--pdf", action="store_true", help="also print a one-page PDF")
    args = parser.parse_args(argv)
    payload = json.loads(args.input.read_bytes(), object_pairs_hook=unique_object)
    data = dict(payload.get("data", {}))
    data.update(
        screen_data_from_ogor(
            read_ogor_csv(args.ogor_csv),
            payload["config"]["as_of"],
            well_first_production_dates=data.get("well_first_production_dates"),
        )
    )
    result = run_screen(data, payload["config"])
    digest = hashlib.sha256()
    for path in [args.input, *args.ogor_csv]:
        digest.update(path.read_bytes())
    result["input_sha256"] = digest.hexdigest()
    page = build_page(
        data,
        result,
        args.operator,
        [file_source(path) for path in args.ogor_csv],
        top=args.top,
        retrieved=args.retrieved,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.out_dir / f"operator-{args.operator}"
    stem.with_suffix(".md").write_text(render_markdown(page), encoding="utf-8")
    html_path = stem.with_suffix(".html")
    html_path.write_text(render_html(page), encoding="utf-8")
    if args.pdf:
        pages = render_pdf(html_path, stem.with_suffix(".pdf"))
        if pages != 1:
            print(f"PDF has {pages} pages; the page must fit on one")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
