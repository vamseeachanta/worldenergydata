"""Yearly Figures 3 and 4 of the r8 article set: approved permits to modify per year, and per 100 standing wells, by
water depth, with a five-year trailing trend (same form as the leasing article's annual charts).

Each depth band is a thin line with yearly markers (the partial final year hollow). Its five-year trend is a thick pale
line of the same colour, with its own legend key, so a reader can hide the trend and read the yearly values alone.
Five-year values use complete calendar years only: Figure 3 is the mean of the five yearly counts; Figure 4 is the
ratio of sums, approvals in the five years per 100 of the summed 1 January standing-well counts. The values ending 2009
and 2024 therefore equal the half-decade figures the article text quotes."""

import json
import math

from charts_r8_common import figure, footnotes, label, node, rows, tip
from report_text import long_date

BANDS = ["under 100 m", "100 to 500 m", "500 to 1500 m", "1500 m and deeper"]
NAMES = {"under 100 m": "Under 100 m", "100 to 500 m": "100 to 500 m", "500 to 1500 m": "500 to 1,500 m",
         "1500 m and deeper": "1,500 m and deeper"}
COLOURS = {"under 100 m": "#6588a6", "100 to 500 m": "#427298", "500 to 1500 m": "#245476", "1500 m and deeper": "#102e46"}
DASH = {"under 100 m": "none", "100 to 500 m": "5.5 2.4", "500 to 1500 m": "9.6 2.4 1.5 2.4", "1500 m and deeper": "1.5 2.4"}
FAMILIES = [("well work", "Well work"), ("abandonment", "Abandonment")]
LEFT, RIGHT = 96, 960
PANELS = {"well work": (150, 320), "abandonment": (385, 555)}  # plot top and bottom per panel
WIDTH, HEIGHT = 1000, 625
SUFFIX = {False: ", 5-year mean", True: ", 5-year rate"}  # Figure 4 pools a ratio of sums, so it is a rate


def trend_dash(band):
    """The band's own dash pattern, doubled for the thicker trend line, so crossing trends stay distinct."""
    return "none" if DASH[band] == "none" else " ".join(f"{2 * float(v):g}" for v in DASH[band].split())


def tint(colour):
    channels = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * 0.55):02x}" for c in channels)


def nice_top(value):
    step = 10 ** math.floor(math.log10(value / 4))
    for m in (1, 2, 2.5, 5, 10):
        if value / (m * step) <= 5:
            return m * step * math.ceil(value / (m * step)), m * step
    raise ValueError(value)


def table(source):
    rates = {}
    for r in rows(source, "rates.csv"):
        if r["band"] in BANDS:
            rates[(int(r["year"]), r["band"], r["family"])] = r
    years = sorted({k[0] for k in rates})
    partial = {k[0] for k, r in rates.items() if r["partial_year"] == "True"}
    if years != list(range(years[0], years[-1] + 1)) or partial != {years[-1]}:
        raise ValueError("rates.csv: years must be consecutive and only the final year partial")
    return rates, years, partial


def trend(rates, band, family, end, per_well):
    span = range(end - 4, end + 1)
    permits = sum(int(rates[(y, band, family)]["permits"]) for y in span)
    if not per_well:
        return permits / 5
    return 100 * permits / sum(int(rates[(y, band, family)]["standing_wells"]) for y in span)


def legend_key(svg, band, name, visible, x, y, colour, dash, width, marker):
    g = node(svg, "g", {"class": "lg", "data-band": band, "data-name": name})
    node(g, "line", {"x1": x, "x2": x + 26, "y1": y, "y2": y, "stroke": colour, "stroke-width": width,
                     "stroke-dasharray": dash, "stroke-linecap": "round" if marker else "butt"})
    if marker:
        node(g, "circle", {"cx": x + 13, "cy": y, "r": 3.5, "fill": colour})
    label(g, x + 34, y + 4, visible)
    return g


def yearly(source, number, per_well):
    rates, years, partial = table(source)
    summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    as_of = long_date(summary["file_date"])
    last_full = int(summary["last_full_year"])
    field = "per_100_standing_wells" if per_well else "permits"
    unit = "approvals per 100 standing wells" if per_well else "approvals"
    suffix, word = SUFFIX[per_well], ("rate" if per_well else "mean")
    title = ("Approvals per 100 standing wells per year, by water depth" if per_well
             else "Approved permits to modify per year, by water depth")
    chart, svg = figure(number, title,
                        "Two panels, well work and abandonment. Thin lines with markers give each year by water depth; "
                        "thick pale lines give the five-year trend.", "fixed", WIDTH, HEIGHT)
    label(svg, 26, 68, "Yearly", **{"font-weight": "bold"})
    label(svg, 26, 93, "5-year", **{"font-weight": "bold"})
    for i, band in enumerate(BANDS):
        x = 110 + 215 * i
        legend_key(svg, band, NAMES[band], NAMES[band], x, 64, COLOURS[band], DASH[band], 1.8, True)
        legend_key(svg, band + suffix, NAMES[band] + suffix, NAMES[band], x, 89, tint(COLOURS[band]), trend_dash(band), 5, False)
    step_x = (RIGHT - LEFT) / (len(years) - 1)
    xpos = {y: round(LEFT + step_x * i, 2) for i, y in enumerate(years)}
    grid = node(svg, "g", {"aria-hidden": "true"})
    for y in years:
        if y % 5 == 0 or y == years[-1]:
            label(grid, xpos[y], PANELS["abandonment"][1] + 22, str(y), **{"text-anchor": "middle"})
    label(grid, (LEFT + RIGHT) / 2, PANELS["abandonment"][1] + 48,
          f"Year ({years[-1]} runs to {as_of}, hollow markers)", **{"text-anchor": "middle"})
    scale = {}
    for family, heading in FAMILIES:
        top, bottom = PANELS[family]
        peak = max(float(rates[(y, b, family)][field]) for y in years for b in BANDS)
        ymax, ystep = nice_top(peak)
        scale[family] = (top, bottom, ymax)
        label(grid, LEFT, top - 12, f"{heading} ({unit} per year)", **{"font-weight": "bold"})
        value = 0
        while value <= ymax + 1e-9:
            yy = round(bottom - (bottom - top) * value / ymax, 2)
            node(grid, "line", {"x1": LEFT, "x2": RIGHT, "y1": yy, "y2": yy, "stroke": "#d7dde1", "stroke-width": 0.7})
            label(grid, LEFT - 8, yy + 4, f"{value:,.0f}" if ystep >= 1 else f"{value:g}", **{"text-anchor": "end"})
            value += ystep

    def ypos(family, v):
        top, bottom, ymax = scale[family]
        return round(bottom - (bottom - top) * v / ymax, 2)

    for band in BANDS:  # trends first, so the yearly lines and markers sit on top
        g = node(svg, "g", {"class": "sr", "data-band": band + suffix})
        dashed = trend_dash(band) != "none"
        for family, heading in FAMILIES:
            span = [y for y in years if 2009 <= y <= last_full]
            pts = [f"{xpos[y]},{ypos(family, trend(rates, band, family, y, per_well))}" for y in span]
            line = node(g, "polyline", {"points": " ".join(pts), "fill": "none", "stroke": tint(COLOURS[band]),
                                        "stroke-width": 5, "stroke-dasharray": trend_dash(band),
                                        "stroke-linecap": "butt" if dashed else "round", "stroke-linejoin": "round"})
            tip(line, f"{NAMES[band]}, {family}, five-year {word}")
            for y in span:  # an invisible hit target per year keeps each five-year value readable with the yearly lines hidden
                t = trend(rates, band, family, y, per_well)
                shown = f"{t:.1f} per 100 standing wells" if per_well else f"{t:,.0f} approvals"
                dot = node(g, "circle", {"cx": xpos[y], "cy": ypos(family, t), "r": 5, "fill": tint(COLOURS[band]),
                                         "fill-opacity": 0})
                tip(dot, f"{NAMES[band]}, {family}, five-year {word} ending {y}: {shown}.")
    for band in BANDS:
        g = node(svg, "g", {"class": "sr", "data-band": band})
        for family, heading in FAMILIES:
            pts = [f"{xpos[y]},{ypos(family, float(rates[(y, band, family)][field]))}" for y in years]
            node(g, "polyline", {"points": " ".join(pts), "fill": "none", "stroke": COLOURS[band], "stroke-width": 1.8,
                                 "stroke-dasharray": DASH[band]})
            for y in years:
                v = float(rates[(y, band, family)][field])
                dot = node(g, "circle", {"cx": xpos[y], "cy": ypos(family, v), "r": 3.5, "stroke": COLOURS[band],
                                         "stroke-width": 1.3, "fill": "#ffffff" if y in partial else COLOURS[band]})
                shown = f"{v:.1f}" if per_well else f"{int(v):,}"
                when = f"{y} (partial, to {as_of})" if y in partial else str(y)
                if 2009 <= y <= last_full:
                    t = trend(rates, band, family, y, per_well)
                    tail = f"Five-year {'rate' if per_well else 'mean'} {t:.1f}." if per_well else f"Five-year mean {t:,.0f}."
                else:
                    tail = "No five-year value."
                tip(dot, f"{NAMES[band]}, {family}, {when}: {shown} {unit}. {tail}")
    first, last = years[0], last_full
    deep, shallow = "1500 m and deeper", "under 100 m"
    if per_well:
        finding = (f"In the five years to 2024 the well-work rate was {trend(rates, deep, 'well work', 2024, True):.1f} "
                   f"approvals per 100 standing wells a year at 1,500 m and deeper, against "
                   f"{trend(rates, shallow, 'well work', 2024, True):.1f} under 100 m.")
        method = ("Each point is one calendar year's approvals per 100 wells standing on 1 January of that year. The "
                  "thick pale line is the five-year rate from 2009: approvals in the five complete years ending that year, "
                  "per 100 of the five 1 January standing-well counts summed. The five-year values ending 2009 and 2024 equal "
                  "the half-decade figures quoted in the text.")
        partial_note = (f"{years[-1]} runs to {as_of} against the full 1 January count, so it reads low; it is shown "
                        "hollow and left out of the five-year values. Approvals include wells drilled after 1 January.")
        source_note = (f"Source: BSEE BoreholeRawData.zip and eWellAPMRawData.zip, {as_of}. "
                       "Study tables: rates.csv and standing_wells.csv.")
    else:
        v = lambda b, y: int(rates[(y, b, "well work")]["permits"])
        finding = (f"Under 100 m, well-work approvals were {v(shallow, first):,} in {first} and {v(shallow, last):,} in "
                   f"{last}. At 1,500 m and deeper they were {v(deep, first):,} and {v(deep, last):,}.")
        method = ("Each point is one calendar year of approved permits to modify. The thick pale line is the mean of the "
                  "five complete years ending that year, from 2009. The five-year values ending 2009 and 2024 equal "
                  "the half-decade figures quoted in the text. The scales stay fixed so shallow and deep counts compare "
                  "directly; Figure 4 shows the deeper bands per standing well.")
        partial_note = (f"{years[-1]} runs to {as_of}; it is shown hollow and left out of the five-year values. "
                        "Initial completions and new-hole preparation are left out; abandonment of unstated type is "
                        "kept. Wells with no recorded water depth are left off the chart.")
        source_note = (f"Source: BSEE BoreholeRawData.zip and eWellAPMRawData.zip, {as_of}. Study table: rates.csv.")
    footnotes(chart, finding, method, partial_note, source_note,
              hint="Select a water depth or its five-year line in the legend to hide or show it. The scales stay "
                   "fixed, and at least one line stays shown.")
    return chart


def fig3(source):
    return yearly(source, 3, per_well=False)


def fig4(source):
    return yearly(source, 4, per_well=True)
