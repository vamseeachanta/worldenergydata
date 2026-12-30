#!/usr/bin/env python3
"""ABOUTME: Generate per-well GRANULAR life-cycle timelines (the fractal well-level deep-dive).
ABOUTME: Reads _wells.json facts and stamps them into one shared well template (epic #754, issue #758).

Design mirrors the field life-cycle generator: a small per-well *facts* record →
a render-shaped ``WELL`` object stamped into ``well_lifecycle_template.html``
(``__WELL_JSON__`` placeholder). The geometry is computed in code:

  - Well construction band uses a **rig-day scale** (Drill days → Complete days),
    NOT calendar, because a well can be spudded years before it reaches TD
    (e.g. Big Foot A008: spud 2013, TD 2021, but only 118 rig-days).
  - Production life band uses a **calendar-year scale** from first oil, with
    workover markers and a "today" marker.

Each field also gets a well table (``<field_id>_wells.html``), and the
wells index groups the timelines by field (#758).

Usage
-----
    python scripts/lower_tertiary/build_well_timelines.py
    python scripts/lower_tertiary/build_well_timelines.py --tables-only
"""

from __future__ import annotations

import argparse
import json
import sys
from html import escape
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "packages/worldenergydata-bsee/src"))

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import site_nav  # noqa: E402  (nav-spine helper, issue #850)
from lower_tertiary.drilling_benchmark import (
    benchmark_well,
    load_benchmark_rows,
)

HERE = REPO / "reports/lower_tertiary/lifecycle/wells"
TEMPLATE = HERE / "well_lifecycle_template.html"
FACTS = HERE / "_wells.json"
DRILLING_CSV = REPO / "reports/lower_tertiary/lt_drilling_insights.csv"
# Non-dated stamp: 56 pages are regenerated on every content change, so a
# hardcoded date would go stale across the fleet (#948 review f9b).
GENERATED = "BSEE benchmark (production) + V30 workbook (native rig-days)"
TODAY_YEAR = 2026.5
# Exact normalized display labels; substrings do not establish abandonment.
ABANDONMENT_LABELS = frozenset({"Temporary abandonment", "Plug & abandon"})

MONTHS = [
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
]


def _year(v):
    """'YYYY-MM-DD' or 'YYYY-MM' → decimal year (mid-month)."""
    if v is None:
        return None
    p = str(v).split("-")
    y = int(p[0])
    m = int(p[1]) if len(p) > 1 else 6
    return y + (m - 0.5) / 12.0


def _pretty(v):
    if v is None:
        return "—"
    p = str(v).split("-")
    if len(p) >= 2:
        return f"{MONTHS[int(p[1]) - 1]} {p[0]}"
    return p[0]


# Issue 770: the well facts carry no filed P&A status and no sourced cost, so
# every Abandon card says liability is not evaluated and links the stage page.
# Href follows the published lifecycle/ layout in build_pages.py (wells/ and
# norms/ are siblings).
ABANDON_CONTEXT = [
    "Decommissioning liability is not evaluated.",
    '<a href="../norms/abandon.html">Plug &amp; abandonment context →</a>',
]


def _abandonment_card(events: list[dict]) -> dict:
    """Describe supplied observations without asserting authoritative status."""
    if not events:
        return {
            "t": "Abandon",
            "big": "—",
            "li": [
                "No abandonment milestone in the supplied history.",
                "Final well status is not established.",
            ]
            + ABANDON_CONTEXT,
        }
    count = len(events)
    return {
        "t": "Abandon",
        "big": f"{count} observed milestone" + ("s" if count != 1 else ""),
        "li": [f"{event['date']} · {event['type']}" for event in events]
        + ["Final well status is not established by these milestones."]
        + ABANDON_CONTEXT,
    }


def facts_to_well(w: dict, field: dict, *, drilling_rows=()) -> dict:
    drill = w.get("drilling_rig_days") or 0
    compl = w.get("completion_rig_days") or 0
    total = drill + compl
    fo = _year(w["first_oil"])

    # --- construction band: rig-day scale ---
    end_c = total if total else 1
    step = 50 if end_c <= 250 else 100
    ticks_c = [{"v": t, "t": str(t)} for t in range(0, end_c + 1, step)]
    if ticks_c[-1]["v"] != end_c:
        ticks_c.append({"v": end_c, "t": str(end_c)})
    c_gates = [{"x": 0, "lab": "Spud", "dt": _pretty(w["spud_date"]), "kind": ""}]
    if drill:
        c_gates.append(
            {
                "x": drill,
                "lab": "TD reached",
                "dt": _pretty(w.get("td_date")),
                "kind": "",
            }
        )
    c_gates.append(
        {"x": end_c, "lab": "Completed", "dt": _pretty(w["first_oil"]), "kind": "now"}
    )
    c_spans = []
    if drill:
        c_spans.append({"from": 0, "to": drill, "txt": f"Drill · {drill:g} rig-days"})
    if compl:
        c_spans.append(
            {"from": drill, "to": total, "txt": f"Complete · {compl:g} rig-days"}
        )

    # --- production band: calendar years ---
    start_p = int(fo)
    end_p = start_p + 20
    end_p += (5 - end_p % 5) % 5
    start_p -= start_p % 5 if start_p % 5 <= 2 else 0
    ticks_p = [
        {"v": t, "t": str(t)} for t in range(((start_p + 4) // 5) * 5, end_p + 1, 5)
    ]
    p_gates = [
        {"x": fo, "lab": "First oil", "dt": _pretty(w["first_oil"]), "kind": "now"}
    ]
    for wo in w.get("workovers", []):
        p_gates.append(
            {
                "x": _year(wo["date"]),
                "lab": wo["type"],
                "dt": _pretty(wo["date"]),
                "kind": "sec",
            }
        )
    if fo < TODAY_YEAR < end_p:
        p_gates.append(
            {"x": TODAY_YEAR, "lab": "Today", "dt": "2026", "kind": "nowmark"}
        )
    cum = w.get("cum_oil_mmbbl")
    up = w.get("uptime_pct")
    prod_txt = "Producing"
    if cum is not None:
        prod_txt += f" · {cum:g} MMbbl"
    if up is not None:
        prod_txt += f" · {up:g}% uptime"
    p_spans = [{"from": fo, "to": end_p - 2, "txt": prod_txt}]

    metrics = [
        {"k": "Drilling", "v": f"{drill:g}", "u": "rig-days"},
        {"k": "Completion", "v": f"{compl:g}", "u": "rig-days"},
    ]
    if w.get("max_tvd_ft") is not None:
        metrics.append({"k": "Max TVD", "v": f"{w['max_tvd_ft']:,}", "u": "ft"})
    if w.get("mud_weight_ppg") is not None:
        metrics.append({"k": "Mud weight", "v": f"{w['mud_weight_ppg']:g}", "u": "ppg"})
    if cum is not None:
        metrics.append({"k": "Cum oil", "v": f"{cum:g}", "u": "MMbbl"})
    if up is not None:
        metrics.append({"k": "Uptime", "v": f"{up:g}", "u": "%"})

    workovers = []
    abandonments = []
    for event in w.get("workovers", []):
        if event["type"] in ABANDONMENT_LABELS:
            abandonments.append(event)
        else:
            workovers.append(event)
    wo_n = len(workovers)
    # Drill-card facts: omit TD / mud when the source has no value (the V30
    # extract carries NaNs, sanitised to None upstream; ``.get(k, default)``
    # would print "None" for a present-but-null key — #948 review f9).
    drill_li = []
    if w.get("max_tvd_ft") is not None:
        drill_li.append(f"TD {w['max_tvd_ft']:,} ft")
    if w.get("mud_weight_ppg") is not None:
        drill_li.append(f"{w['mud_weight_ppg']:g} ppg mud")
    drill_li.append(f"spud {_pretty(w['spud_date'])}")
    benchmark = benchmark_well(w, drilling_rows)
    calendar = benchmark["duration_basis"] == "spud_to_td_calendar_days"
    benchmark_label = "Calendar days vs depth" if calendar else "Days vs depth"
    day_unit = "calendar days" if calendar else "days"
    if benchmark["status"] == "EVALUATED":
        ratio = f"{benchmark['observed_to_fitted']:#.3g}".removesuffix(".")
        badge = f"{benchmark_label} · {ratio}× fitted"
        fitted = benchmark["fitted_days"]
        days = f"{fitted:.1f}" if fitted >= 10 else f"{fitted:.3g}"
        drill_li.append(
            f"Fitted {days} {day_unit}; "
            f"{benchmark['peer_count']} other API wellbores"
        )
    else:
        badge = f"{benchmark_label} · NOT_EVALUATED"
        drill_li.append(benchmark["reason"])
    drill_li.append(benchmark["limitation"])
    cards = [
        {
            "t": "Drill · done",
            "big": f"{drill:g} rig-days",
            "li": drill_li,
            "badge": badge,
        },
        {
            "t": "Complete · done",
            "big": f"{compl:g} rig-days",
            "li": [f"first oil {_pretty(w['first_oil'])}", field.get("play", "")],
        },
        {
            "t": "Produce · now",
            "big": (f"{cum:g} MMbbl" if cum is not None else "producing"),
            "li": ([f"{up:g}% uptime"] if up is not None else [])
            + [f"{field['display_name']} · {field.get('host', '')}"],
            "cur": True,
        },
        {
            "t": "Workover",
            "big": (f"{wo_n} event" + ("s" if wo_n != 1 else "")),
            "li": [f"{_pretty(wo['date'])} · {wo['type']}" for wo in workovers]
            or ["none to date"],
        },
        _abandonment_card(abandonments),
    ]
    # Issue 778: the brief is a GoM overview, not a per-well access assessment.
    # Href follows the published lifecycle/wells/ layout in build_pages.py.
    next(card for card in cards if card["t"] == "Workover")["li"].append(
        '<a href="../../intervention-db/intervention-stats-brief.html#serviceability">'
        "GoM subsea serviceability overview →</a>"
    )

    fid = w["field_id"]
    return {
        "title": f"{field['display_name']} · {w['slot']}",
        "sub": (
            f"API {w['api']} · {field.get('block', '')} · {field.get('operator', '')} · "
            f"{field.get('play', '')} — nested under the "
            f'<a href="../{fid}_lifecycle.html">{field["display_name"]} field life-cycle</a>'
        ),
        "statusLabel": "Producing",
        "generated": GENERATED,
        "phases": [
            {"k": "spud", "n": "Spud"},
            {"k": "drill", "n": "Drill"},
            {"k": "complete", "n": "Complete"},
            {"k": "produce", "n": "Produce"},
            {"k": "abandon", "n": "Abandon"},
        ],
        "current": "produce",
        "metrics": metrics,
        "cAxis": {"start": 0, "end": end_c, "ticks": ticks_c},
        "cGates": c_gates,
        "cSpans": c_spans,
        "pAxis": {"start": int(fo) - (int(fo) % 5), "end": end_p, "ticks": ticks_p},
        "pGates": p_gates,
        "pSpans": p_spans,
        "cards": cards,
        "drilling_benchmark": benchmark,
    }


def render(well: dict) -> str:
    return TEMPLATE.read_text(encoding="utf-8").replace(
        "__WELL_JSON__", json.dumps(well, indent=2, ensure_ascii=False)
    )


_PAGE_CSS = """
  body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#eef2f6;color:#0c1a28}}
  @media (prefers-color-scheme:dark){{body{{background:#0a141f;color:#e8eef4}}}}
  .w{{max-width:{width}px;margin:0 auto;padding:40px 16px}} h1{{font-size:26px;letter-spacing:-.02em;margin:0 0 4px}}
  h2{{font-size:18px;margin:28px 0 8px;display:flex;justify-content:space-between;gap:12px;align-items:baseline;flex-wrap:wrap}}
  h2 a.tbl{{font-size:13px;font-weight:600;color:#1f6fb2}}
  p.sub,p.note{{color:#5a6b7b;margin:0 0 24px}} p.note{{font-size:12px;margin:16px 0 0}}
  ul{{list-style:none;padding:0;margin:0;display:grid;gap:8px}}
  li{{display:grid;grid-template-columns:1fr auto;gap:16px;align-items:center;background:#fff;border:1px solid #d6e0ea;border-radius:10px;padding:14px 18px}}
  @media (prefers-color-scheme:dark){{li{{background:#10202f;border-color:#24384b}} h2 a.tbl{{color:#7cb8ea}}}}
  a{{font-weight:700;text-decoration:none;color:inherit}} li a{{font-size:16px}} li span{{font-family:ui-monospace,monospace;font-size:12px;color:#5a6b7b}}
  nav.jump{{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:13px;margin:0 0 8px}} nav.jump a{{font-weight:600;color:#1f6fb2}}
  @media (prefers-color-scheme:dark){{nav.jump a{{color:#7cb8ea}}}}
  .scroll{{overflow-x:auto;background:#fff;border:1px solid #d6e0ea;border-radius:10px}}
  @media (prefers-color-scheme:dark){{.scroll{{background:#10202f;border-color:#24384b}}}}
  table{{border-collapse:collapse;width:100%;font-size:13px}}
  th,td{{padding:8px 10px;border-bottom:1px solid #d6e0ea;text-align:left;white-space:nowrap}}
  @media (prefers-color-scheme:dark){{th,td{{border-color:#24384b}}}}
  th{{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#5a6b7b}}
  td.n,th.n{{text-align:right;font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums}}
  td a{{color:#1f6fb2}} @media (prefers-color-scheme:dark){{td a{{color:#7cb8ea}}}}
"""

# (header, facts key, numeric?) for the per-field well table.
TABLE_COLUMNS = (
    ("Well", "slot", False),
    ("API", "api", False),
    ("Spud", "spud_date", False),
    ("TD", "td_date", False),
    ("Drill rig-days", "drilling_rig_days", True),
    ("Complete rig-days", "completion_rig_days", True),
    ("First oil", "first_oil", False),
    ("Cum oil (MMbbl)", "cum_oil_mmbbl", True),
    ("Workovers", "workovers", True),
    ("Status", "status", False),
)
MISSING = "\u2014"


def well_file(w: dict) -> str:
    return f"{w['field_id']}_{w['slot']}_well.html"


def field_table_file(field_id: str) -> str:
    return f"{field_id}_wells.html"


def wells_by_field(data: dict) -> dict[str, list[dict]]:
    """Group the facts wells by field, in field display-name order.

    Fails closed on a well whose field is not in the facts ``fields`` map.
    """
    fields = data["fields"]
    grouped: dict[str, list[dict]] = {}
    for w in data["wells"]:
        if w["field_id"] not in fields:
            raise ValueError(f"well {w.get('api')} has unknown field {w['field_id']!r}")
        grouped.setdefault(w["field_id"], []).append(w)
    order = sorted(grouped, key=lambda fid: fields[fid]["display_name"].casefold())
    return {fid: grouped[fid] for fid in order}


def table_cell(w: dict, key: str) -> str:
    """Display text for one table cell; absent values show as a dash, never 0.

    Rig-days of 0 are shown as a dash, the same rule the well page applies;
    in the facts every zero comes with no TD date, so it is a gap, not a
    zero-day well (#1062).
    """
    value = w.get(key)
    if key == "workovers":
        # Same split as the Workover card: abandonment labels are not workovers.
        events = value or []
        return str(sum(e.get("type") not in ABANDONMENT_LABELS for e in events))
    if key in ("drilling_rig_days", "completion_rig_days"):
        return f"{value:,g}" if value else MISSING
    if value is None or value == "":
        return MISSING
    if key in ("spud_date", "td_date", "first_oil"):
        return escape(_pretty(value))
    if isinstance(value, (int, float)):
        return f"{value:,g}"
    return escape(str(value))


def build_field_table(field_id: str, field: dict, wells: list[dict]) -> str:
    """Per-field well table: one row per well, linked to its timeline page."""
    name = escape(field["display_name"])
    rows = sorted(wells, key=lambda w: (w.get("spud_date") or "9999", w["slot"]))
    head = "".join(
        f"<th{' class=n' if num else ''}>{escape(h)}</th>"
        for h, _k, num in TABLE_COLUMNS
    )
    body = []
    for w in rows:
        cells = []
        for _h, key, num in TABLE_COLUMNS:
            text = table_cell(w, key)
            if key == "slot":
                text = f'<a href="{escape(well_file(w))}">{text}</a>'
            cells.append(f"<td{' class=n' if num else ''}>{text}</td>")
        body.append("      <tr>" + "".join(cells) + "</tr>")
    meta = " \u00b7 ".join(
        escape(str(field[k]))
        for k in ("block", "operator", "host", "play")
        if field.get(k)
    )
    crumb = site_nav.crumb_for(
        "field_wells", {"field_id": field_id, "field_name": field["display_name"]}
    )
    return f"""<meta charset="utf-8">
<title>{name} wells</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>{_PAGE_CSS.format(width=1040)}</style>
<div class="w">{crumb}<h1>{name} wells</h1>
<p class="sub">{len(rows)} wells \u00b7 {meta} \u00b7 sorted by spud date \u00b7 <a href="index.html">all fields</a></p>
<div class="scroll"><table>
    <thead><tr>{head}</tr></thead>
    <tbody>
{chr(10).join(body)}
    </tbody>
</table></div>
<p class="note">Sources: {escape(GENERATED)}. Rig-days are the workbook\u2019s drilling and completion days, not calendar spans. {MISSING} means the source has no value. Zero rig-days also show as {MISSING}, as on the well pages: in these facts every zero comes with no TD date (#1062). Workovers counts the same events as each well page\u2019s Workover card; temporary abandonment and plug and abandon are not counted.</p>
</div>
"""


def build_index(data: dict) -> str:
    """Wells index grouped by field, each group linking to its field table."""
    fields = data["fields"]
    groups = wells_by_field(data)
    jump = " ".join(
        f'<a href="#{escape(fid)}">{escape(fields[fid]["display_name"])}</a>'
        for fid in groups
    )
    sections = []
    for fid, wells in groups.items():
        name = escape(fields[fid]["display_name"])
        items = "\n".join(
            f'      <li><a href="{escape(well_file(w))}">{name} \u00b7 {escape(w["slot"])}</a>'
            f"<span>{(w.get('cum_oil_mmbbl') or 0):g} MMbbl</span></li>"
            for w in sorted(wells, key=lambda w: -(w.get("cum_oil_mmbbl") or 0))
        )
        sections.append(
            f'<h2 id="{escape(fid)}"><span>{name} \u00b7 {len(wells)} wells</span>'
            f'<a class="tbl" href="{escape(field_table_file(fid))}">Well table \u2192</a></h2>\n'
            f"<ul>\n{items}\n</ul>"
        )
    return f"""<meta charset="utf-8">
<title>Well Life-Cycle Timelines</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>{_PAGE_CSS.format(width=640)}</style>
<div class="w">{site_nav.crumb_for("wells_index")}<h1>Well life-cycle timelines</h1>
<p class="sub">Per-well granular deep-dives \u00b7 {len(data["wells"])} wells in {len(groups)} fields \u00b7 grouped by field, sorted by cumulative oil</p>
<nav class="jump">{jump}</nav>
{chr(10).join(sections)}
</div>
"""


def write_tables(data: dict) -> None:
    """Write the wells index and one well table per field from the facts."""
    for fid, wells in wells_by_field(data).items():
        name = field_table_file(fid)
        (HERE / name).write_text(
            build_field_table(fid, data["fields"][fid], wells), encoding="utf-8"
        )
        print(f"  wrote {name}  ({len(wells)} wells)")
    (HERE / "index.html").write_text(build_index(data), encoding="utf-8")
    print(f"  wrote index.html  ({len(data['wells'])} wells)")


def _economics_context():
    """Load the #849 economics substrate once (config, rates, revenue, norms)."""
    import yaml

    from worldenergydata.bsee.analysis.cost.regional_loader import RegionalCostLoader
    from worldenergydata.field_development import well_economics as we

    cfg = yaml.safe_load(
        (REPO / "config/well_economics.yml").read_text(encoding="utf-8")
    )
    src = cfg["sources"]
    rates_dir = REPO / src["rates_dir"]
    loader = RegionalCostLoader(config_dir=rates_dir)  # explicit, not parents[7]
    revenue_map = we.load_revenue_map(REPO / src["benchmark_csv"])
    field_facts = {
        f["id"]: f
        for f in json.loads((REPO / src["facts_json"]).read_text(encoding="utf-8"))
    }
    norms_path = REPO / src["norms_json"]
    return we, cfg, loader, rates_dir, revenue_map, field_facts, norms_path


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--tables-only",
        action="store_true",
        help="write only the wells index and per-field tables, not the well pages",
    )
    args = parser.parse_args([] if argv is None else argv)
    data = json.loads(FACTS.read_text(encoding="utf-8"))
    if args.tables_only:
        write_tables(data)
        return
    fields = data["fields"]
    drilling_rows = load_benchmark_rows(DRILLING_CSV)
    we, econ_cfg, loader, rates_dir, revenue_map, field_facts, norms_path = (
        _economics_context()
    )
    for w in data["wells"]:
        field = fields[w["field_id"]]
        well = facts_to_well(w, field, drilling_rows=drilling_rows)
        # --- economics card payload (issue #849) ---
        ff = field_facts.get(w["field_id"], {})
        econ = we.compute_well_economics(
            w,
            {"id": w["field_id"], "water_depth_ft": ff.get("water_depth_ft")},
            revenue=revenue_map.get(w["api"]),
            loader=loader,
            rates_dir=rates_dir,
            cfg=econ_cfg,
        )
        payload = econ.to_json()
        payload["field_id"] = w["field_id"]
        payload["norms"] = we.norms_comparison(w, w["field_id"], norms_path)
        payload["display"] = econ_cfg["display"]
        well["economics"] = payload
        fname = well_file(w)
        html = site_nav.inject_for(
            render(well),
            "well",
            {
                "field_id": w["field_id"],
                "slot": w["slot"],
                "field_name": field["display_name"],
            },
        )
        (HERE / fname).write_text(html, encoding="utf-8")
        print(
            f"  wrote {fname}  (drill {w.get('drilling_rig_days')}/compl {w.get('completion_rig_days')} rig-days)"
        )
    write_tables(data)


if __name__ == "__main__":
    main(sys.argv[1:])
