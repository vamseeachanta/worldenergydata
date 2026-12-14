"""Build four portable C6 HTML fragments and an offline r8 preview from study tables."""

import argparse
import json
import math
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from charts_r8_common import figure, footnotes, group, key, label, node, rows, span, tip
from charts_r8_units_cost import fig5, fig6
from charts_r8_yearly import fig3, fig4
from report_text import long_date

STUDY = Path(__file__).resolve().parent
DARK, LIGHT = "#245476", "#6588a6"  # Same two permit-chart blues as plot_life_cycle.py.
TYPES = ("development", "exploration")
STATUSES = ("permanently abandoned", "standing")
STAGES = (
    ("drilling", "Drilling (original hole)"),
    ("sidetrack or bypass", "Sidetrack or bypass"),
    ("light intervention", "Light intervention"),
    ("heavy intervention", "Heavy intervention"),
    ("intervention, light or heavy not established", "Intervention, unit not classified"),
    ("temporary abandonment", "Temporary abandonment"),
    ("permanent abandonment", "Permanent abandonment"),
)


def indexed(source, filename, fields):
    data = rows(source, filename)
    table = {tuple(row[field] for field in fields): row for row in data}
    if len(table) != len(data):
        raise ValueError(f"Duplicate {fields} in {filename}")
    return table


def c2(value):
    """Coordinate format used by the shared redraw routine."""
    return f"{value:.2f}".rstrip("0").rstrip(".") or "0"


def count_scale(peak):
    """The kit's nice(peak, null, true), for a nonempty well cohort."""
    if peak <= 0:
        return 1, 0.2
    order = math.floor(math.log10(peak))
    for exponent in range(order - 1, order + 2):
        for multiple in (1, 2, 2.5, 5):
            step = multiple * 10 ** exponent
            ticks = math.ceil(peak / step - 1e-9)
            if ticks <= 5:
                return (max(1, peak), 1) if step < 1 else (ticks * step, step)
    raise ValueError(f"Cannot select scale for {peak}")


def hatch(svg, identifier):
    pattern = node(node(svg, "defs"), "pattern", {
        "id": identifier, "width": 6, "height": 6, "patternUnits": "userSpaceOnUse",
    })
    node(pattern, "rect", {"width": 6, "height": 6, "fill": LIGHT})
    node(pattern, "path", {"d": "M-1,1 L1,-1 M0,6 L6,0 M5,7 L7,5",
                           "stroke": "white", "stroke-width": 0.9})
    return f"url(#{identifier})"


def fig1(source):
    hist = indexed(source, "life_cycle_life_histogram.csv", ("well_type", "status", "bin_start_years"))
    life = indexed(source, "life_cycle_life_years.csv", ("group", "status"))
    summary = json.loads((source / "life_cycle_summary.json").read_text(encoding="utf-8"))
    snapshot = date.fromisoformat(summary["file_date"])
    as_of = f"{snapshot.day} {snapshot:%B %Y}"
    bins = sorted({int(i) for k, s, i in hist if k in TYPES and s in STATUSES})
    fig, svg = figure(1, "Well life from first spud", "Histograms of completed life and standing age "
                      "for development and exploration wells, with independent count scales.",
                      "stack", 1000, 404)
    fills = (DARK, hatch(svg, "c6-1-standing"))
    key(svg, STATUSES[0], "Permanently abandoned", 66, 64, fills[0])
    key(svg, STATUSES[1], "Still standing", 340, 64, fills[1])
    descriptions = []
    top, bottom, width = 112, 336, 400
    for column, kind in enumerate(TYPES):
        left = 68 + 494 * column
        records = [life[kind + " wells", s] for s in STATUSES]
        n = sum(int(r["wells"]) for r in records)
        missing = sum(int(r["life_not_established"]) for r in records)
        counts = [[int(hist[kind, s, str(edge)]["wells"]) for edge in bins] for s in STATUSES]
        if sum(map(sum, counts)) != n - missing:
            raise ValueError(f"Histogram and life-year totals disagree for {kind}")
        peak = max(map(sum, zip(*counts)))
        ymax, step = count_scale(peak)
        panel = node(svg, "g", {"class": "pn", "data-type": kind, "data-top": top,
                                "data-bottom": bottom, "data-int": "1", "data-fix": "0",
                                "data-unit": "", "data-cap": ""})
        label(panel, left, 98, kind.capitalize() + " wells", **{"font-size": 16, "font-weight": 600})
        axis = node(panel, "g", {"class": "ax"})
        for tick in range(round(ymax / step) + 1):
            value = tick * step
            y = bottom - (bottom - top) * value / ymax
            node(axis, "line", {"x1": left, "x2": left+width, "y1": c2(y), "y2": c2(y),
                                "stroke": "#d7dde1", "stroke-width": 0.7, "aria-hidden": "true"})
            label(axis, left-8, c2(y+3.5), f"{value:,.0f}", **{"text-anchor": "end", "font-size": 12})
        y_label = f"translate({left-52} {(top+bottom)/2}) rotate(-90)"
        label(panel, 0, 0, "Wells (count)", transform=y_label, **{"text-anchor": "middle"})
        slot = width / len(bins)
        groups = [group(panel, s) for s in STATUSES]
        for i, edge in enumerate(bins):
            x = left + slot * (i + .5)
            interval = f"{edge} to under {bins[i+1]} years" if i+1 < len(bins) else f"{edge} years or more"
            base = 0
            for category, (series, values) in enumerate(zip(groups, counts)):
                v = values[i]
                raw = hist[kind, STATUSES[category], str(edge)]["wells"]
                bar = node(series, "rect", {
                    "class": "b", "data-i": edge, "data-v": raw, "x": c2(x-slot*.43),
                    "y": c2(bottom - (bottom-top)*(base+v)/ymax), "width": c2(slot*.86),
                    "height": c2((bottom-top)*v/ymax), "fill": fills[category],
                })
                tip(bar, f"{kind.capitalize()}, {STATUSES[category]}, {interval}: {wells(int(raw))}")
                base += v
            # The strip below the baseline exposes tiny and zero cells at their true heights.
            cell = node(panel, "rect", {"x": c2(x-slot/2), "y": bottom, "width": c2(slot),
                                        "height": 26, "fill": "transparent"})
            tip(cell, f"{kind.capitalize()}, {interval}: {wells(counts[0][i])} permanently abandoned, "
                      f"{wells(counts[1][i])} standing")
            if i % 2 == 0:
                label(panel, c2(x), bottom+19, str(edge), **{"text-anchor": "middle", "font-size": 12,
                                                           "pointer-events": "none"})
        descriptions.append(f"{kind.capitalize()} wells total {n:,}. The histogram includes "
                            f"{n-missing:,} with known age or life. Median life at abandonment "
                            f"is {float(records[0]['median_years']):.1f} years.")
    label(svg, 500, 389, "Years from first spud (five-year bins, lower edge)", **{"text-anchor": "middle"})
    footnotes(fig,
              "Most development wells fall below 60 years. Most exploration wells fall below five years.",
              " ".join(descriptions),
              f"One well is one API10 (the 10-digit API well number). Life starts at the first non-cancelled bore spud. Life ends "
              f"when every non-superseded bore is permanently abandoned. Standing ages run to {as_of}. "
              "The original hole determines well type. Other and unstated types enter only the overall totals.",
              "The panels use independent count scales. The last bin includes all ages of 80 years or more. "
              "Both status counts for every bin, including zeros, are in life_cycle_life_histogram.csv.",
              f"Source: BSEE BoreholeRawData.zip and eWellAPMRawData.zip, {as_of}. "
              "Study tables: life_cycle_life_histogram.csv and life_cycle_life_years.csv.",
              hint="Select a status in the legend to hide or show it. The remaining bars restack and each panel "
                   "rescales, and at least one status stays shown.")
    return fig


def wells(n):
    return f"{n:,} well" + ("" if n == 1 else "s")


def horizontal_axis(panel, identifier, start, per_unit, ticks, suffix):
    axis = node(panel, "g", {"class": "ax", "id": identifier})
    for tick in ticks:
        x = start + tick * per_unit
        node(axis, "line", {"x1": x, "x2": x, "y1": 114, "y2": 494,
                            "stroke": "#d7dde1", "aria-hidden": "true"})
        label(axis, x, 514, f"{tick}{suffix}", **{"font-size": 12, "text-anchor": "middle"})


def fig2(source):
    reach = indexed(source, "life_cycle_stage_reach.csv", ("group", "stage"))
    ages = indexed(source, "life_cycle_event_ages.csv", ("well_type", "stage"))
    summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    first, last = summary["first_full_year"], summary["last_full_year"]
    period = f"{first}-{last}"
    windows = {r["event_window"] for r in ages.values()}
    if len(windows) != 1:
        raise ValueError("Mixed event-age windows")
    window = windows.pop()
    fig, svg = figure(2, "Well stages and age at each event", "Left: cohort share with at least one "
                      "event. Right: median age and middle half of event ages across wells of all ages.",
                      "range", 1000, 568)
    pattern = hatch(svg, "c6-2-exploration")
    panels = [node(svg, "g", {"class": "pn", "data-fix": "1"}) for _ in range(2)]
    left, right = panels
    # The age axis runs to the next 5 years above the largest upper quartile, so every range sits on it.
    plotted = {stage for stage, _ in STAGES if stage != "drilling"}
    top_age = 5 * math.ceil(max(float(r["q75_years"]) for (kind, stage), r in ages.items()
                                if kind in TYPES and stage in plotted) / 5)
    share_start, age_start, per_pct, per_year = 229, 590, 2.6, 330 / top_age
    for panel, start, title in ((left, share_start, "Wells reaching the stage"),
                                (right, age_start, "Age at event")):
        label(panel, start, 98, title, **{"font-size": 16, "font-weight": 600})
    horizontal_axis(left, "c6-2-reach-axis", share_start, per_pct, range(0, 101, 25), "%")
    horizontal_axis(right, "c6-2-age-axis", age_start, per_year, range(0, top_age + 1, 5), "")
    cohort_counts = []
    for idx, kind in enumerate(TYPES):
        fill = (DARK, pattern)[idx]
        colour = (DARK, LIGHT)[idx]
        cohort = f"{kind} wells first drilled {period}"
        n = int(reach[cohort, "drilling"]["wells"])
        cohort_counts.append(f"{n:,} {kind} wells")  # cohort keys keep the table's own wording
        key(svg, kind, f"{kind.capitalize()} wells", 40+idx*260, 64, fill)
        share_series, age_series = group(left, kind), group(right, kind)
        for row, (stage, name) in enumerate(STAGES):
            center = 138 + row*55
            y = center + (-9, 9)[idx]
            if idx == 0:
                label(left, share_start-13, center+4, name, **{"text-anchor": "end"})
            r = reach[cohort, stage]
            pct = r["share_percent"]
            width = per_pct * float(pct)
            bar = node(share_series, "rect", {"x": share_start, "y": y-7, "width": c2(width),
                                              "height": 14, "fill": fill, "data-type": kind,
                                              "data-stage": stage})
            tip(bar, f"{kind.capitalize()}, {name}: {int(r['wells_reaching']):,} of {wells(int(r['wells']))} "
                     f"({float(pct):.1f}%), {int(r['events']):,} events")
            label(share_series, c2(share_start+width+5), y+4, f"{float(pct):.0f}%", **{"font-size": 12})
            mark = node(age_series, "g", {"class": "age", "data-stage": stage, "data-type": kind})
            if stage == "drilling":
                median_x = age_start
                tip(mark, f"{kind.capitalize()}: 0 years at first spud (age origin)")
            else:
                a = ages[kind, stage]
                q1, median, q3 = [a[field] for field in ("q25_years", "median_years", "q75_years")]
                tip(mark, f"{kind.capitalize()}, {name}: lower quartile {float(q1):.1f} years, median "
                          f"{float(median):.1f} years, upper quartile {float(q3):.1f} years")
                lo, median_x, hi = [age_start+float(v)*per_year for v in (q1, median, q3)]
                node(mark, "line", {"x1": c2(lo), "x2": c2(hi), "y1": y, "y2": y,
                                    "stroke": colour, "stroke-width": 5, "stroke-linecap": "round"})
                label(mark, c2(hi+9), y+4, f"{float(median):.1f}", **{"font-size": 12})
            node(mark, "circle", {"cx": c2(median_x), "cy": y, "r": 4.7, "fill": colour,
                                  "stroke": "#23323b", "stroke-width": .7})
    label(left, 369, 549, "Share of cohort wells (%)", **{"text-anchor": "middle"})
    label(right, 760, 549, "Years from first spud", **{"text-anchor": "middle"})
    footnotes(fig,
              "For development wells, sidetracks and heavy interventions occurred earlier at the "
              "median than light interventions.",
              f"The reach panel counts {cohort_counts[0]} and {cohort_counts[1]} first drilled in "
              f"{span(period)}. A well counts once per stage reached. Drilling uses dated bores. Intervention "
              "and abandonment stages use approved permits to modify.",
              f"The age panel counts events in {span(window)} across wells of all ages, through "
              f"{long_date(summary['file_date'])}. Dots show the median, and the number to the right of each line gives that "
              "median in years. Lines cover the 25th to 75th percentiles. "
              "Drilling sets the age origin at zero. Older wells contribute only events inside the window.",
              "Light units include wireline, coiled tubing, intervention vessels, liftboats and non-rig "
              "units. Heavy units include platform rigs, hydraulic workover or snubbing units, jack-ups, "
              "drillships and semisubmersibles. Unclassified interventions have their own row.",
              f"Source: BSEE BoreholeRawData.zip and eWellAPMRawData.zip, {long_date(summary['file_date'])}. "
              "Study tables: life_cycle_stage_reach.csv and life_cycle_event_ages.csv.",
              hint="Select a well type in the legend to hide or show it. The scales stay fixed, and at least one "
                   "type stays shown.")
    return fig


def fragments(source):
    return {n: ET.tostring(build(source), encoding="unicode") + "\n"
            for n, build in ((1, fig1), (2, fig2), (3, fig3), (4, fig4), (5, fig5), (6, fig6))}


def build_preview(source, kit, out):
    charts = fragments(source)
    css = (kit / "ix_toggle_v2.css").read_text(encoding="utf-8")
    js = (kit / "ix_toggle_v2.js").read_text(encoding="utf-8")
    page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>C6 | Gulf of America well interventions</title>
<style>
body{margin:0;background:#f5f6f6;color:#172b38;font:16px/1.5 'Segoe UI',Arial,sans-serif}
main{max-width:1050px;margin:32px auto;padding:0 12px}
h1{font-size:clamp(24px,4vw,34px);margin:0 0 20px}
figure{margin:0 0 28px;background:white;border:1px solid #d5dde0}
figcaption{border-top:1px solid #d5dde0;padding:10px 22px;color:#334754;font-size:14px}
figcaption p{margin:6px 0} @media print{body{background:white}figure{break-inside:avoid}}
""" + css + "</style></head><body><main><h1>Gulf of America well interventions</h1>\n"
    page += "\n".join(charts.values()) + "</main>\n<script>\n" + js + "</script>\n</body></html>\n"
    out.mkdir(parents=True, exist_ok=True)
    for number, fragment in charts.items():
        (out / f"fig{number}.html").write_text(fragment, encoding="utf-8", newline="\n")
    (out / "preview.html").write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=STUDY / "output")
    parser.add_argument("--kit", type=Path, required=True, help="Directory holding the shared ix_toggle_v2.js and ix_toggle_v2.css")
    parser.add_argument("--out", type=Path, default=Path(".c6svg"))
    args = parser.parse_args()
    build_preview(args.source, args.kit, args.out)
