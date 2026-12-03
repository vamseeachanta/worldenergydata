"""Build the HSE incident review tables, two interactive SVG charts and, optionally, the article page.

Usage:
    python build.py --raw DIR --out DIR [--cache records.json]
                    [--kit DIR] [--head FILE --code-commit SHA [--part1-url URL]]

``--raw`` holds the BSEE incident workbooks listed in ``data/sources.csv`` (FY2013 to FY2017,
CY2017 fourth quarter, CY2018 to CY2024), downloaded from the BSEE Offshore Incident Statistics
page. Nothing is downloaded here. Work hours (``data/work_hours.csv``), the hand review of fatal
incidents (``data/fatal_review.csv``) and the mechanism labels (``data/*_mechanism_labels.csv``)
are committed inputs.

``--kit`` is a folder holding the ix_toggle v2 legend-toggle script and styles
(``ix_toggle_v2.js``, ``ix_toggle_v2.css``); they are inlined into the preview and article pages.
Without it the pages carry static charts. ``--head`` is a house-style HTML head (everything
before ``<body``); with it, ``article.py`` writes ``src.html`` and ``post.txt`` from the outputs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from dataclasses import asdict
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from worldenergydata.hse import incident_review as ir

HERE = Path(__file__).resolve().parent
YEARS = tuple(range(2013, 2025))
RECENT = tuple(range(2015, 2025))  # the ten-year window
NAVY, TEAL, GREY, INK, RULE = "#0b3d5c", "#2BB2A6", "#9aa8b2", "#26323a", "#d7dde1"
MECH_LABEL = {
    "fall_slip_trip": "Fall, slip, trip or into water",
    "struck_by": "Struck by object or load",
    "caught_between": "Caught or crushed between",
    "overexertion": "Strain or overexertion",
    "burn_exposure": "Burn, exposure or energy release",
    "transport": "Personnel transfer or transport",
    "other_or_unstated": "Other or not stated",
}
LABEL_FILES = {"lost_time": "data/lost_time_mechanism_labels.csv",
               "other_injury": "data/other_recordable_mechanism_labels.csv"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def load_records(raw: Path, cache: Path | None) -> tuple[list[ir.IncidentRecord], list[dict]]:
    if cache and cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
    else:
        data = {"files": [], "records": []}
        for path in sorted(raw.glob("*.xlsx")):
            records, skipped = ir.read_incident_workbook(path)
            data["files"].append({
                "file": path.name, "rows": len(records), "skipped_rows": skipped,
                "first": str(min(r.date for r in records)), "last": str(max(r.date for r in records)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
            for r in records:
                row = asdict(r)
                row["date"] = str(r.date)
                data["records"].append(row)
        if cache:
            cache.write_text(json.dumps(data), encoding="utf-8")
    records = [ir.IncidentRecord(date=date.fromisoformat(r["date"]), summary=r["summary"],
                                 fatalities=r["fatalities"], lost_time=r["lost_time"],
                                 restricted=r["restricted"], other_injuries=r["other_injuries"],
                                 flags=r["flags"], causes=r["causes"]) for r in data["records"]]
    return records, data["files"]


def tables(records, out: Path) -> dict:
    hours = {int(r["year"]): float(r["total_million_hours"]) for r in read_csv(HERE / "data/work_hours.csv")}
    fatal = read_csv(HERE / "data/fatal_review.csv")
    deaths = {y: 0 for y in YEARS}
    deaths_all = {y: 0 for y in YEARS}
    for row in fatal:
        year = int(row["date"][:4])
        deaths_all[year] += int(row["persons"])
        if row["work_related"] == "yes":
            deaths[year] += int(row["persons"])
    annual = ir.annual_table(records, YEARS)
    for year in YEARS:  # the hand review must account for every reported death
        if annual[year]["fatalities"] != deaths_all[year]:
            raise ValueError(f"{year}: workbook fatalities {annual[year]['fatalities']} != review {deaths_all[year]}")
        annual[year]["work_related_deaths"] = deaths[year]
        annual[year]["injury_persons"] = (annual[year]["lost_time_persons"] + annual[year]["restricted_persons"]
                                          + annual[year]["other_injury_persons"])
    rates = ir.rates_per_million_hours(annual, hours)
    mean = ir.trailing_mean({y: rates[y]["injury_persons"] for y in YEARS})
    mean_lt = ir.trailing_mean({y: rates[y]["lost_time_persons"] for y in YEARS})
    fields = ["incidents", "work_related_deaths", "fatalities", "injury_persons", "lost_time_persons",
              "restricted_persons", "other_injury_persons", "incidents_lost_time", "type_lifting",
              "type_fire_or_explosion", "type_gas_release", "type_h2s_release", "type_muster",
              "type_collision", "type_well_control", "coded_cause"]
    write_csv(out / "annual_counts.csv", [dict(year=y, work_hours_million=hours[y], **{f: annual[y][f] for f in fields})
                                          for y in YEARS], ["year", "work_hours_million"] + fields)
    rate_rows = []
    for y in YEARS:
        rate_rows.append({
            "year": y,
            "injuries_per_million_hours": f"{rates[y]['injury_persons']:.3f}",
            "lost_time_per_million_hours": f"{rates[y]['lost_time_persons']:.3f}",
            "restricted_per_million_hours": f"{rates[y]['restricted_persons']:.3f}",
            "other_injury_per_million_hours": f"{rates[y]['other_injury_persons']:.3f}",
            "work_related_deaths_per_100_million_hours": f"{100 * deaths[y] / hours[y]:.3f}",
            "injuries_5yr_trailing_mean": f"{mean[y]:.3f}" if y in mean else "",
            "lost_time_5yr_trailing_mean": f"{mean_lt[y]:.3f}" if y in mean_lt else "",
        })
    write_csv(out / "rates.csv", rate_rows, list(rate_rows[0]))
    recent = [r for r in records if r.year in RECENT]
    shares, counts = [], []
    for outcome in ("all", "lost_time", "restricted", "other_injury", "no_injury"):
        group = recent if outcome == "all" else [r for r in recent if r.outcome == outcome]
        s = ir.coded_cause_shares(group)
        shares.append({"outcome": outcome, "incidents": len(group), **{k: f"{v:.3f}" for k, v in s.items()}})
        counts.append({"outcome": outcome, "incidents": len(group),
                       **{k: sum(r.causes[k] for r in group) for k in ir.CAUSE_FIELDS},
                       "multiple_causes": sum(sum(r.causes.values()) > 1 for r in group),
                       "no_coded_cause": sum(not r.coded_cause for r in group)})
    write_csv(out / "coded_cause_shares.csv", shares, list(shares[0]))
    write_csv(out / "coded_cause_counts.csv", counts, list(counts[0]))
    labels = {}
    for path in LABEL_FILES.values():
        labels.update({r["record_key"]: r["mechanism"] for r in read_csv(HERE / path)})
    matrix = ir.mechanism_by_outcome(recent, labels, outcomes=tuple(LABEL_FILES))
    death_mech = {m: 0 for m in ir.MECHANISM_NAMES}
    for row in fatal:
        if row["work_related"] == "yes" and int(row["date"][:4]) in RECENT:
            death_mech[row["mechanism"]] += int(row["persons"])
    matrix["work_related_deaths"] = death_mech
    mech_rows = [{"mechanism": m, "other_recordable_incidents": matrix["other_injury"][m],
                  "lost_time_incidents": matrix["lost_time"][m], "work_related_deaths": death_mech[m]}
                 for m in ir.MECHANISM_NAMES]
    write_csv(out / "mechanism_by_outcome.csv", mech_rows, list(mech_rows[0]))
    return {"annual": annual, "rates": rates, "mean": mean, "deaths": deaths, "deaths_all": deaths_all,
            "matrix": matrix, "hours": hours}


def c2(value: float) -> str:
    """The ix_toggle v2 kit's coordinate format: two decimals, exact ties to even, trailing zeros removed."""
    t = value * 1000
    if t == int(t) and abs(int(t)) % 10 == 5:
        h = math.floor(t / 10)
        if h % 2:
            h += 1
        text = f"{h / 100:.2f}"
    else:
        text = f"{value:.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def nice(vmax: float, cap: float | None = None, integer: bool = False) -> tuple[float, float]:
    """Axis top and step, mirroring the kit's nice() so a redraw with every series shown keeps the axis."""
    if not vmax > 0:
        return 1.0, 0.2
    k = math.floor(math.log10(vmax))
    for p in range(k - 1, k + 2):
        for c in (1, 2, 2.5, 5):
            step = c * 10.0 ** p
            m = math.ceil(vmax / step - 1e-9)
            if m <= 5:
                top = m * step
                if cap and top > cap:
                    top = cap
                if integer and step < 1:
                    return float(max(1, math.ceil(vmax))), 1.0
                return top, step
    return vmax, vmax / 5


def stack_rects(values, top, bottom, ymax):
    """(data-v, y, height) per stacked band, computed from the written data-v exactly as the kit restacks."""
    out, base = [], 0.0

    def y_of(v):
        return bottom - (bottom - top) * v / ymax

    for value in values:
        v_text = f"{value:.4f}"
        v = float(v_text)
        out.append((v_text, c2(y_of(base + v)), c2(y_of(base) - y_of(base + v))))
        base += v
    return out


def node(parent, tag, attrs=None, text=None):
    element = ET.SubElement(parent, tag, {k: str(v) for k, v in (attrs or {}).items()})
    if text is not None:
        element.text = str(text)
    return element


def figure(number, title, description, kind, width, height):
    fig = ET.Element("figure", {"class": "fg", "id": f"figure-{number}"})
    frame = node(fig, "div", {"style": "overflow-x:auto"})
    svg = node(frame, "svg", {"xmlns": "http://www.w3.org/2000/svg", "class": "ix", "data-kind": kind,
                              "viewBox": f"0 0 {width} {height}", "role": "group",
                              "aria-labelledby": f"hse-{number}-title", "aria-describedby": f"hse-{number}-desc",
                              "style": "display:block;width:100%;min-width:640px;height:auto;background:white",
                              "font-family": "'Segoe UI',Helvetica,Arial,sans-serif", "font-size": 13,
                              "fill": INK})
    node(svg, "title", {"id": f"hse-{number}-title"}, f"Figure {number}. {title}")
    node(svg, "desc", {"id": f"hse-{number}-desc"}, description)
    return fig, svg


def key(svg, band, name, x, y, fill, line=False, opacity=None):
    g = node(svg, "g", {"class": "lg", "data-band": band})
    if line:
        node(g, "line", {"x1": x, "x2": x + 17, "y1": y, "y2": y, "stroke": fill, "stroke-width": 2.5,
                         "stroke-dasharray": "5 3"})
    else:
        attrs = {"x": x, "y": y - 6, "width": 17, "height": 12, "fill": fill}
        if opacity:
            attrs["fill-opacity"] = opacity
        node(g, "rect", attrs)
    node(g, "text", {"x": x + 24, "y": y + 4}, name)


def footnotes(fig, notes, hint=None):
    """One-line title, then every note as a footnote inside the figure; the kit shows the hint once armed."""
    caption = node(fig, "figcaption")
    node(caption, "p", {"class": "fig-title"}, fig.find("./div/svg/title").text)
    ol = node(fig, "ol", {"class": "fn"})
    for note in notes:
        node(ol, "li", {}, note)
    if hint:
        node(ol, "li", {"class": "ix-hint"}, hint)


def fig_rates(t) -> ET.Element:
    rates, mean, deaths, deaths_all = t["rates"], t["mean"], t["deaths"], t["deaths_all"]
    bands = (("lost_time_persons", "Lost-time injury", NAVY), ("restricted_persons", "Restricted-work injury", TEAL),
             ("other_injury_persons", "Other recordable injury", GREY))
    width, height, left, right, top, bottom = 960, 440, 130, 940, 70, 340
    values = {y: [float(f"{rates[y][b]:.4f}") for b, _, _ in bands] for y in YEARS}
    ymax, step = nice(max(sum(v) for v in values.values()))
    fig, svg = figure(1, "People injured per million work hours, US offshore, 2013 to 2024",
                      "Stacked bars of injured people per million work hours by severity, with the five-year "
                      "trailing mean of all injuries and the count of work-related deaths below each year.",
                      "stack", width, height)
    for i, (band, name, fill) in enumerate(bands):
        key(svg, band, name, left + 180 * i, 30, fill)
    key(svg, "mean", "Five-year trailing mean (all injuries)", left + 540, 30, INK, line=True)
    panel = node(svg, "g", {"class": "pn", "data-top": top, "data-bottom": bottom, "data-ymax": c2(ymax)})
    axis = node(panel, "g", {"class": "ax"})

    def y_of(v):
        return bottom - (bottom - top) * v / ymax

    for i in range(round(ymax / step) + 1):
        value = i * step
        y = y_of(value)
        node(axis, "line", {"x1": left, "y1": c2(y), "x2": right, "y2": c2(y), "stroke": RULE, "stroke-width": 0.7})
        node(axis, "text", {"x": left - 8, "y": c2(y + 3.5), "font-size": 12, "text-anchor": "end"},
             f"{value:.{max(0, -math.floor(math.log10(step)))}f}" if step < 1 else f"{value:.0f}")
    node(panel, "text", {"x": 0, "y": 0, "text-anchor": "middle",
                         "transform": f"translate({left - 44} {(top + bottom) / 2}) rotate(-90)"},
         "Injured people per million hours")
    slot = (right - left) / len(YEARS)
    groups = [node(panel, "g", {"class": "sr", "data-band": b}) for b, _, _ in bands]
    for i, year in enumerate(YEARS):
        x = left + slot * (i + 0.5)
        for k, (g, (band, name, fill)) in enumerate(zip(groups, bands)):
            v_text, y_text, h_text = stack_rects(values[year], top, bottom, ymax)[k]
            rect = node(g, "rect", {"class": "b", "data-i": i, "data-v": v_text, "x": c2(x - slot * 0.36),
                                    "y": y_text, "width": c2(slot * 0.72), "height": h_text, "fill": fill})
            node(rect, "title", {}, f"{year}, {name.lower()}: {rates[year][band]:.2f} per million hours "
                                    f"({t['annual'][year][band]} people)")
        node(panel, "text", {"x": c2(x), "y": bottom + 18, "text-anchor": "middle", "font-size": 12}, year)
        dead = node(panel, "text", {"x": c2(x), "y": bottom + 42, "text-anchor": "middle", "font-size": 12,
                                    "font-weight": 600, "fill": INK}, deaths[year])
        recorded = "" if deaths_all[year] == deaths[year] else f" ({deaths_all[year]} recorded in the BSEE workbook)"
        node(dead, "title", {}, f"{year}: {deaths[year]} work-related "
                                f"death{'' if deaths[year] == 1 else 's'}{recorded}")
    node(panel, "text", {"x": left - 8, "y": bottom + 42, "text-anchor": "end", "font-size": 11.5,
                         "font-weight": 600}, "Work-related deaths")
    line_group = node(panel, "g", {"class": "sr ix-mean", "data-band": "mean"})
    node(line_group, "polyline", {"points": " ".join(f"{c2(left + slot * (YEARS.index(y) + 0.5))},{c2(y_of(mean[y]))}"
                                                     for y in YEARS if y in mean),
                                  "fill": "none", "stroke": INK, "stroke-width": 2.5, "stroke-dasharray": "5 3"})
    for y in YEARS:
        if y in mean:
            dot = node(line_group, "circle", {"cx": c2(left + slot * (YEARS.index(y) + 0.5)),
                                              "cy": c2(y_of(mean[y])), "r": 3.5, "fill": INK})
            node(dot, "title", {}, f"Five-year trailing mean of all injuries to {y}: {mean[y]:.2f} per million hours")
    for i, year in enumerate(YEARS):  # totals where the kit places them after a redraw
        total = sum(values[year])
        node(panel, "text", {"class": "tot", "data-i": i, "x": c2(left + slot * (i + 0.5)), "y": c2(y_of(total) - 4),
                             "text-anchor": "middle", "font-size": 11.5, "stroke": "white", "stroke-width": 5,
                             "paint-order": "stroke"}, f"{total:.2f}")
    node(svg, "text", {"x": (left + right) / 2, "y": bottom + 74, "text-anchor": "middle"}, "Calendar year")
    first, last = YEARS[0], YEARS[-1]
    recorded_total, work_total = sum(deaths_all.values()), sum(deaths.values())
    footnotes(fig, [
        (f"The injury rate rose from {sum(rates[first][b] for b, _, _ in bands):.2f} per million hours in {first} "
         f"to {sum(rates[last][b] for b, _, _ in bands):.2f} in {last}; the dashed line, the unweighted mean of the "
         f"five annual all-injury rates to each year, rose from {mean[min(mean)]:.2f} ({min(mean)}) to "
         f"{mean[max(mean)]:.2f} ({max(mean)}). It is shown only while all three severities are shown."),
        ("Each injured person is counted once, under the most severe category reported for that person: lost-time "
         "(days away from work), restricted-work (restricted duty or job transfer), other recordable (medical "
         "treatment beyond first aid). The bars stack because the categories do not overlap."),
        ("Work hours are the totals operators report on Form BSEE-0131 (the operator performance-measures "
         "form); the incident workbooks cover every "
         "reported incident, so a rate is an approximation where an operator did not report hours."),
        (f"Work-related deaths exclude the medical and non-occupational deaths that the workbook fatality field "
         f"also counts: {recorded_total} deaths recorded against {work_total} work-related from {first} to {last}; "
         f"in 2021, {deaths_all[2021]} recorded against {deaths[2021]} (see Deaths: work-related and not)."),
        ("Source: BSEE Offshore Incident Statistics workbooks, fiscal year (FY) 2013 to calendar year (CY) 2024, "
         "and BSEE performance measures "
         "(work hours), read 3 Dec 2026."),
    ], "Select a legend item to hide or show that series; hover a bar or a death count for its value.")
    return fig


REREAD = {"reread": 218, "moved": 52}  # data/mechanism_rubric.md


def unstated_range(low: int, total: int, high: int | None) -> str:
    """The lost-time other-or-not-stated count, or its range while disputed moves are unresolved."""
    if high is None or high == low:
        return f"{low}"
    return f"{low} to {high} ({low / total * 100:.0f} % to {high / total * 100:.0f} %)"


def unclassified_deaths() -> str:
    """Describe the work-related deaths without a named mechanism from the hand review."""
    rows = [r for r in read_csv(HERE / "data/fatal_review.csv")
            if r["work_related"] == "yes" and r["mechanism"] == "other_or_unstated" and int(r["date"][:4]) in RECENT]
    by_year = {}
    for r in rows:
        by_year[r["date"][:4]] = by_year.get(r["date"][:4], 0) + int(r["persons"])
    expected = {"2020": 4, "2018": 1, "2024": 1}
    if by_year != expected:
        raise ValueError(f"unclassified deaths changed: {by_year}; update the description")
    return ("four in 2020 whose public release gives no detail, one in 2018 whose summary names the activity "
            "(firewater piping and support removal) but not the mechanism, and a diver in 2024 with whom "
            "communication was lost during jetting")


def fig_mechanisms(t) -> ET.Element:
    matrix = t["matrix"]
    panels = (("other_injury", "Other recordable", GREY, "share"),
              ("lost_time", "Lost-time incidents", NAVY, "share"),
              ("work_related_deaths", "Work-related deaths", INK, "count"))
    totals = {band: sum(matrix[band].values()) for band, _, _, _ in panels}
    named = sorted((m for m in ir.MECHANISM_NAMES if m != "other_or_unstated"),
                   key=lambda m: (-matrix["lost_time"][m], -matrix["work_related_deaths"][m], m))
    order = named + ["other_or_unstated"]
    width, label_x, top, rowh, gap = 960, 250, 78, 34, 14
    spans = ((268, 458), (508, 698), (748, 928))
    rows_y = [top + rowh * r + (gap if m == "other_or_unstated" else 0) for r, m in enumerate(order)]
    plot_bottom = rows_y[-1] + rowh
    height = plot_bottom + 62
    share_max = nice(max(matrix[b][m] / totals[b] for b, _, _, k in panels if k == "share" for m in order))[0]
    count_max, count_step = nice(max(matrix["work_related_deaths"].values()), integer=True)
    fig, svg = figure(2, "How people were hurt by outcome, US offshore, 2015 to 2024",
                      "Three aligned panels on one mechanism axis: share of other recordable and of lost-time "
                      "injury incidents in each mechanism, and the number of work-related deaths in each.",
                      "panels", width, height)
    for (band, name, fill, _), (x0, _x1) in zip(panels, spans):
        key(svg, band, f"{name} (n = {totals[band]})", x0, 30, fill)
    for r, mech in enumerate(order):
        node(svg, "text", {"x": label_x, "y": c2(rows_y[r] + rowh / 2 + 4), "text-anchor": "end",
                           "fill": INK if mech != "other_or_unstated" else "#5a6b76"}, MECH_LABEL[mech])
    node(svg, "line", {"x1": 20, "x2": spans[-1][1], "y1": c2(rows_y[-1] - gap / 2), "y2": c2(rows_y[-1] - gap / 2),
                       "stroke": "#b8c4cc", "stroke-width": 0.8, "class": "ix-deco"})
    for (band, name, fill, kind), (x0, x1) in zip(panels, spans):
        vmax, step = (share_max, share_max / round(share_max / 0.1)) if kind == "share" else (count_max, count_step)
        if kind == "share" and round(share_max / 0.1) < 2:
            step = share_max / 2
        panel = node(svg, "g", {"class": "pn", "data-top": top, "data-bottom": plot_bottom, "data-fix": 1})
        axis = node(panel, "g", {"class": "ax"})
        for i in range(round(vmax / step) + 1):
            value = i * step
            x = x0 + (x1 - x0) * value / vmax
            node(axis, "line", {"x1": c2(x), "x2": c2(x), "y1": top - 6, "y2": c2(plot_bottom), "stroke": RULE,
                                "stroke-width": 0.7})
            node(axis, "text", {"x": c2(x), "y": c2(plot_bottom + 16), "text-anchor": "middle", "font-size": 12},
                 f"{value * 100:.0f} %" if kind == "share" else f"{value:.0f}")
        node(panel, "text", {"x": (x0 + x1) / 2, "y": c2(plot_bottom + 38), "text-anchor": "middle",
                             "font-size": 12, "fill": "#5a6b76"},
             "Share of incidents" if kind == "share" else "People")
        group = node(panel, "g", {"class": "sr", "data-band": band})
        for r, mech in enumerate(order):
            n = matrix[band][mech]
            share = n / totals[band]
            value = share if kind == "share" else n
            bar_w = (x1 - x0) * value / vmax
            y = rows_y[r] + (rowh - 18) / 2
            attrs = {"x": x0, "y": c2(y), "width": c2(bar_w), "height": 18, "fill": fill}
            if mech == "other_or_unstated":
                attrs["fill-opacity"] = 0.45
            bar = node(group, "rect", attrs)
            unit = "incidents" if kind == "share" else ("person" if n == 1 else "people")
            node(bar, "title", {}, f"{name}, {MECH_LABEL[mech].lower()}: {n} {unit}"
                                   + (f" of {totals[band]} ({share * 100:.0f} %)" if kind == "share" else
                                      f" of {totals[band]}") + ", 2015 to 2024")
            node(group, "text", {"x": c2(x0 + bar_w + 5), "y": c2(y + 13.5), "font-size": 11.5},
                 f"{share * 100:.0f} % ({n})" if kind == "share" else n)
    lt, dd, orc = matrix["lost_time"], matrix["work_related_deaths"], matrix["other_injury"]
    pct = {b: {m: matrix[b][m] / totals[b] * 100 for m in order} for b in ("lost_time", "other_injury")}
    footnotes(fig, [
        (f"Falls ({pct['lost_time']['fall_slip_trip']:.0f} %) and struck-by injuries "
         f"({pct['lost_time']['struck_by']:.0f} %) lead the {totals['lost_time']} lost-time incidents; among the "
         f"{totals['work_related_deaths']} work-related deaths they lead the named mechanisms "
         f"({dd['fall_slip_trip']} and {dd['struck_by']}; {dd['other_or_unstated']} are other or not stated). "
         f"Strain or overexertion takes {pct['lost_time']['overexertion']:.0f} % of lost-time incidents and no "
         f"death; personnel transfer or transport takes {pct['lost_time']['transport']:.0f} % "
         f"({lt['transport']}) and {dd['transport']} deaths."),
        (f"Classification method: BSEE records no injury mechanism. One model first labelled all "
         f"{totals['lost_time']} lost-time summaries blind against six fixed definitions (no transport class); "
         f"the {REREAD['reread']} first classed as fall or other or not stated were re-read blind against all seven "
         f"definitions ({REREAD['moved']} moved), and the other {totals['lost_time'] - REREAD['reread']} keep their "
         f"first-reading labels. All {totals['other_injury']} other recordable summaries were labelled blind once "
         f"against the seven definitions. A second model, labelling samples blind, agreed on 25 of a random 30 "
         f"first-reading lost-time labels (Cohen's kappa 0.79, agreement adjusted for chance), 27 of a random 30 "
         f"other recordable labels (kappa 0.87), all 17 moves to transport and 9 of the 31 moves from other or not "
         f"stated to a named mechanism. Deaths are a hand review of each fatal summary."),
        ("Lost-time and other recordable incidents are counted once each; deaths are counted per person. "
         "Restricted-work incidents (restricted duty or job transfer) are not classified here. Work-related deaths "
         "exclude the medical and non-occupational deaths recorded in the workbooks (see Deaths: work-related and "
         "not)."),
        (f"Other or not stated, shown paler below the rule, covers summaries that state no mechanism or fall "
         f"outside the six named classes ({orc['other_or_unstated']} other recordable, "
         f"{unstated_range(lt['other_or_unstated'], totals['lost_time'], t.get('lt_unstated_max'))} lost-time) and "
         f"{dd['other_or_unstated']} deaths: {unclassified_deaths()}."),
        "Source: BSEE Offshore Incident Statistics workbooks, 2015 to 2024 incidents, read 3 Dec 2026.",
    ], "Select a legend item to hide or show that panel's bars; hover a bar for its count.")
    return fig


MEAN_SCRIPT = """(function(){document.querySelectorAll('svg.ix[data-kind="stack"]').forEach(function(s){
var m=s.querySelector('g.sr.ix-mean');if(!m)return;var b=[].filter.call(s.querySelectorAll('g.sr'),function(g){
return g.querySelector('rect.b');});function sync(){m.style.visibility=b.every(function(g){
return g.style.display!=='none';})?'':'hidden';}var o=new MutationObserver(sync);b.forEach(function(g){
o.observe(g,{attributes:true,attributeFilter:['style']});});sync();});})();"""

STYLE = """.fg{margin:1.5rem 0}.fg .fig-title{font-family:'Segoe UI',Helvetica,Arial,sans-serif;font-weight:600;
margin:.5rem 0 .25rem}.fg ol.fn{font-size:13px;color:#5a6b76;margin:.25rem 0 0 1.2rem;padding:0}"""


def kit_assets(kit: Path | None) -> tuple[str, str]:
    """(style, script) to inline: the kit's files plus the trailing-mean companion, or nothing."""
    if not kit:
        return STYLE, ""
    css = (kit / "ix_toggle_v2.css").read_text(encoding="utf-8")
    js = (kit / "ix_toggle_v2.js").read_text(encoding="utf-8")
    if "ix_toggle v2." not in js.splitlines()[0]:
        raise ValueError(f"{kit}: ix_toggle_v2.js is not an ix_toggle v2 kit")
    return STYLE + "\n" + css, js + "\n" + MEAN_SCRIPT


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--kit", type=Path, help="folder with ix_toggle_v2.js and ix_toggle_v2.css")
    parser.add_argument("--head", type=Path, help="house-style HTML head; writes src.html and post.txt")
    parser.add_argument("--code-commit", help="commit the article's code link is pinned to")
    parser.add_argument("--part1-url", help="link to Part 1 of the series, once published")
    parser.add_argument("--lost-time-unstated-max", type=int,
                        help="upper count of lost-time other-or-not-stated while disputed re-read moves are open")
    args = parser.parse_args(argv)
    if args.head and not args.code_commit:
        parser.error("--head needs --code-commit, so the article's code link is pinned")
    args.out.mkdir(parents=True, exist_ok=True)
    records, files = load_records(args.raw, args.cache)
    write_csv(args.out / "sources.csv", files, ["file", "rows", "skipped_rows", "first", "last", "sha256"])
    t = tables(records, args.out)
    t["lt_unstated_max"] = args.lost_time_unstated_max
    figures = [fig_rates(t), fig_mechanisms(t)]
    html = [ET.tostring(f, encoding="unicode", method="html") for f in figures]
    for number, text in enumerate(html, 1):
        (args.out / f"figure-{number}.html").write_text(text, encoding="utf-8")
    style, script = kit_assets(args.kit)
    (args.out / "preview.html").write_text(
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
        f"content='width=device-width,initial-scale=1'><title>HSE incident charts</title><style>{style}"
        f"body{{max-width:960px;margin:2rem auto;padding:0 16px;font-family:Georgia,serif;color:#26323a;"
        f"background:#fff}}</style></head><body>{''.join(html)}"
        + (f"<script>{script}</script>" if script else "") + "</body></html>",
        encoding="utf-8")
    if args.head:
        import article  # the article builder beside this script

        article.write(args.out, args.head.read_text(encoding="utf-8"), html, style, script,
                      args.code_commit, args.part1_url, args.lost_time_unstated_max)
    print(f"{len(records)} incidents; outputs in {args.out}")


if __name__ == "__main__":
    main()
