"""Build the HSE incident review tables and two interactive SVG charts from BSEE public workbooks.

Usage:
    python build.py --raw DIR --out DIR [--cache records.json]

``--raw`` holds the BSEE incident workbooks listed in ``data/sources.csv`` (FY2013 to FY2017,
CY2017 fourth quarter, CY2018 to CY2024), downloaded from the BSEE Offshore Incident Statistics
page. Nothing is downloaded here. Work hours (``data/work_hours.csv``) and the hand review of
fatal incidents (``data/fatal_review.csv``) are committed inputs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from worldenergydata.hse import incident_review as ir

HERE = Path(__file__).resolve().parent
YEARS = tuple(range(2013, 2025))
RECENT = tuple(range(2015, 2025))  # the ten-year window
NAVY, TEAL, GREY, INK = "#0b3d5c", "#2BB2A6", "#9aa8b2", "#26323a"
MECH_LABEL = {
    "fall_slip_trip": "Fall, slip, trip or into water",
    "struck_by": "Struck by object or load",
    "caught_between": "Caught or crushed between",
    "overexertion": "Strain or overexertion",
    "burn_exposure": "Burn, exposure or energy release",
    "transport": "Helicopter or vessel transport",
    "other_or_unstated": "Other or not stated",
}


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
    shares = []
    for outcome in ("all", "lost_time", "restricted", "other_injury", "no_injury"):
        group = recent if outcome == "all" else [r for r in recent if r.outcome == outcome]
        s = ir.coded_cause_shares(group)
        shares.append({"outcome": outcome, "incidents": len(group), **{k: f"{v:.3f}" for k, v in s.items()}})
    write_csv(out / "coded_cause_shares.csv", shares, list(shares[0]))
    labels = {r["record_key"]: r["mechanism"] for r in read_csv(HERE / "data/lost_time_mechanism_labels.csv")}
    matrix = ir.mechanism_by_outcome(recent, labels, outcomes=("lost_time",))
    death_mech = {m: 0 for m in ir.MECHANISM_NAMES}
    for row in fatal:
        if row["work_related"] == "yes" and int(row["date"][:4]) in RECENT:
            death_mech[row["mechanism"]] += int(row["persons"])
    matrix["work_related_deaths"] = death_mech
    mech_rows = [{"mechanism_assumed": m, "lost_time_incidents": matrix["lost_time"][m],
                  "work_related_deaths": death_mech[m]} for m in ir.MECHANISM_NAMES]
    write_csv(out / "mechanism_by_outcome.csv", mech_rows, list(mech_rows[0]))
    return {"annual": annual, "rates": rates, "mean": mean, "deaths": deaths, "matrix": matrix, "hours": hours}


def c2(value: float) -> str:
    """The ix_toggle kit's coordinate format: two decimals, trailing zeros and a bare point removed."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def stack_rects(values, top, bottom, ymax):
    """(data-v, y, height) per stacked band, computed from the written data-v exactly as the kit restacks."""
    out, base = [], 0.0
    for value in values:
        v_text = f"{value:.4f}"
        v = float(v_text)
        out.append((v_text, c2(bottom - (bottom - top) * (base + v) / ymax), c2((bottom - top) * v / ymax)))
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


def key(svg, band, name, x, y, fill, line=False):
    g = node(svg, "g", {"class": "lg", "data-band": band, "tabindex": 0, "role": "button",
                        "aria-pressed": "true"})
    if line:
        node(g, "line", {"x1": x, "x2": x + 17, "y1": y, "y2": y, "stroke": fill, "stroke-width": 2.5,
                         "stroke-dasharray": "5 3"})
    else:
        node(g, "rect", {"x": x, "y": y - 6, "width": 17, "height": 12, "fill": fill})
    node(g, "text", {"x": x + 24, "y": y + 4}, name)


def footnotes(fig, notes, hint):
    caption = node(fig, "figcaption")
    node(caption, "p", {"class": "fig-title"}, fig.find("./div/svg/title").text)
    ol = node(fig, "ol", {"class": "fn"})
    for note in notes:
        node(ol, "li", {}, note)
    node(ol, "li", {"class": "ix-hint"}, hint)


def fig_rates(t) -> ET.Element:
    rates, mean, deaths = t["rates"], t["mean"], t["deaths"]
    bands = (("lost_time_persons", "Lost-time injury", NAVY), ("restricted_persons", "Restricted-work injury", TEAL),
             ("other_injury_persons", "Other recordable injury", GREY))
    width, height, left, right, top, bottom = 900, 430, 70, 880, 70, 340
    ymax = 4.0
    fig, svg = figure(1, "People injured per million work hours, US offshore, 2013 to 2024",
                      "Stacked bars of injured people per million work hours by severity, with the five-year "
                      "trailing mean of all injuries and the count of work-related deaths below each year.",
                      "stack", width, height)
    for i, (band, name, fill) in enumerate(bands):
        key(svg, band, name, left + 200 * i, 30, fill)
    key(svg, "mean", "Five-year trailing mean", left + 600, 30, INK, line=True)
    panel = node(svg, "g", {"class": "pn", "data-top": top, "data-bottom": bottom, "data-ymax": ymax})
    for step in range(5):
        value = step * ymax / 4
        y = bottom - (bottom - top) * value / ymax
        node(panel, "line", {"x1": left, "x2": right, "y1": y, "y2": y, "stroke": "#d7dde1", "stroke-width": 0.7})
        node(panel, "text", {"x": left - 8, "y": y + 4, "text-anchor": "end", "font-size": 12}, f"{value:.0f}")
    node(panel, "text", {"x": 0, "y": 0, "text-anchor": "middle",
                         "transform": f"translate({left - 44} {(top + bottom) / 2}) rotate(-90)"},
         "Injured people per million hours")
    slot = (right - left) / len(YEARS)
    groups = [node(panel, "g", {"class": "sr", "data-band": b}) for b, _, _ in bands]
    pending_totals = []
    rects_by_year = [stack_rects([rates[year][b] for b, _, _ in bands], top, bottom, ymax) for year in YEARS]
    for i, year in enumerate(YEARS):
        x = left + slot * (i + 0.5)
        base = 0.0
        for k, (g, (band, name, fill)) in enumerate(zip(groups, bands)):
            v = rates[year][band]
            v_text, y_text, h_text = rects_by_year[i][k]
            rect = node(g, "rect", {"class": "b", "data-i": i, "data-v": v_text, "x": c2(x - slot * 0.36),
                                    "y": y_text, "width": c2(slot * 0.72), "height": h_text, "fill": fill})
            node(rect, "title", {}, f"{year}, {name.lower()}: {v:.2f} per million hours "
                                    f"({t['annual'][year][band]} people)")
            base += v
        pending_totals.append((i, x, base))
        node(panel, "text", {"x": f"{x:.2f}", "y": bottom + 18, "text-anchor": "middle", "font-size": 12}, year)
        node(panel, "text", {"x": f"{x:.2f}", "y": bottom + 42, "text-anchor": "middle", "font-size": 12,
                             "font-weight": 600, "fill": NAVY}, deaths[year])
    node(panel, "text", {"x": left - 8, "y": bottom + 42, "text-anchor": "end", "font-size": 11.5},
         "Deaths")
    points = [f"{left + slot * (YEARS.index(y) + 0.5):.2f},{bottom - (bottom - top) * mean[y] / ymax:.2f}"
              for y in YEARS if y in mean]
    line_group = node(panel, "g", {"class": "sr", "data-band": "mean"})
    node(line_group, "polyline", {"points": " ".join(points), "fill": "none", "stroke": INK, "stroke-width": 2.5,
                                  "stroke-dasharray": "5 3"})
    for y in YEARS:
        if y in mean:
            dot = node(line_group, "circle", {"cx": f"{left + slot * (YEARS.index(y) + 0.5):.2f}",
                                              "cy": f"{bottom - (bottom - top) * mean[y] / ymax:.2f}", "r": 3.5,
                                              "fill": INK})
            node(dot, "title", {}, f"Five-year trailing mean to {y}: {mean[y]:.2f} per million hours")
    totals = node(panel, "g", {"class": "tot"})
    for i, x, base in pending_totals:
        y = bottom - (bottom - top) * base / ymax
        if YEARS[i] in mean and abs(bottom - (bottom - top) * mean[YEARS[i]] / ymax - (y - 9)) < 14:
            y -= 14  # keep the value clear of the trailing-mean line
        node(totals, "text", {"x": f"{x:.2f}", "y": f"{y - 6:.2f}", "text-anchor": "middle", "font-size": 11.5,
                              "data-i": i, "stroke": "white", "stroke-width": 3, "paint-order": "stroke"},
             f"{base:.2f}")
    node(svg, "text", {"x": (left + right) / 2, "y": bottom + 72, "text-anchor": "middle"},
         "Calendar year; deaths are work-related deaths in the year")
    first, last = YEARS[0], YEARS[-1]
    footnotes(fig, [
        (f"The injury rate rose from {sum(rates[first][b] for b, _, _ in bands):.2f} per million hours in {first} "
        f"to {sum(rates[last][b] for b, _, _ in bands):.2f} in {last}; the five-year trailing mean rose from "
        f"{mean[min(mean)]:.2f} ({min(mean)}) to {mean[max(mean)]:.2f} ({max(mean)})."),
        ("Each injured person is counted once, under the most severe category reported for that person; the "
        "bars stack because the categories do not overlap."),
        ("Work hours are the BSEE-0131 totals reported by operators; the incident workbooks cover every "
        "reported incident, so a rate is an approximation where an operator did not report hours."),
        ("Deaths exclude medical and non-occupational deaths, which the workbooks also record; the split is a "
        "hand review of each fatal incident summary."),
        ("Source: BSEE Offshore Incident Statistics workbooks FY2013 to CY2024 and BSEE performance measures "
        "(work hours), read 3 Dec 2026."),
    ], "Select a legend item to hide or show that series; hover a bar for its value.")
    return fig


def fig_mechanisms(t) -> ET.Element:
    matrix = t["matrix"]
    series = (("lost_time", "Lost-time injury incidents", NAVY),
              ("work_related_deaths", "Work-related deaths", TEAL))
    totals = {o: sum(matrix[o].values()) for o, _, _ in series}
    order = sorted((m for m in ir.MECHANISM_NAMES if m != "other_or_unstated"),
                   key=lambda m: (-matrix["lost_time"][m], -matrix["work_related_deaths"][m]))
    order.append("other_or_unstated")
    width, rowh, left, right, top = 900, 46, 250, 860, 70
    height = top + rowh * len(order) + 70
    fig, svg = figure(2, "How people were hurt: lost-time injuries and deaths, US offshore, 2015 to 2024",
                      "Paired horizontal bars: share of lost-time injury incidents and of work-related deaths in "
                      "each injury mechanism group.", "group", width, height)
    for i, (band, name, fill) in enumerate(series):
        unit = "incidents" if band == "lost_time" else "people"
        key(svg, band, f"{name} ({totals[band]} {unit})", left + 300 * i - 180, 30, fill)
    xmax = 0.4
    for step in range(5):
        value = step * xmax / 4
        x = left + (right - left) * value / xmax
        node(svg, "line", {"x1": x, "x2": x, "y1": top - 6, "y2": top + rowh * len(order), "stroke": "#d7dde1",
                           "stroke-width": 0.7})
        node(svg, "text", {"x": x, "y": top + rowh * len(order) + 18, "text-anchor": "middle", "font-size": 12},
             f"{value * 100:.0f} %")
    node(svg, "text", {"x": (left + right) / 2, "y": top + rowh * len(order) + 44, "text-anchor": "middle"},
         "Share of each outcome (mechanism read from the incident summary)")
    groups = {band: node(svg, "g", {"class": "sr", "data-band": band}) for band, _, _ in series}
    for r, mech in enumerate(order):
        y0 = top + rowh * r
        node(svg, "text", {"x": left - 10, "y": y0 + rowh / 2 + 4, "text-anchor": "end"}, MECH_LABEL[mech])
        for s, (band, name, fill) in enumerate(series):
            n = matrix[band][mech]
            share = n / totals[band]
            y = y0 + 7 + s * 16
            bar = node(groups[band], "rect", {"x": left, "y": y, "width": f"{(right - left) * share / xmax:.2f}",
                                              "height": 13, "fill": fill})
            node(bar, "title", {}, f"{MECH_LABEL[mech]}, {name.lower()}: {share * 100:.0f} % ({n})")
            node(groups[band], "text", {"x": f"{left + (right - left) * share / xmax + 5:.2f}", "y": y + 11,
                                        "font-size": 11}, f"{share * 100:.0f} % ({n})")
    lt, dd = matrix["lost_time"], matrix["work_related_deaths"]
    footnotes(fig, [
        (f"Falls and struck-by injuries lead the lost-time record ({lt['fall_slip_trip'] / totals['lost_time'] * 100:.0f} % "
        f"and {lt['struck_by'] / totals['lost_time'] * 100:.0f} %); among deaths, falls or entry into the water lead "
        f"({dd['fall_slip_trip']} of {totals['work_related_deaths']}) and helicopter crashes account for "
        f"{dd['transport']}."),
        ("ASSUMED: BSEE codes no injury mechanism. Lost-time mechanisms are labels from a blind reading of each "
        "incident summary; two separate readings of the same 60 summaries agree on 58. Deaths are a hand review "
        "of each fatal summary."),
        ("Each lost-time incident is counted once; deaths are counted per person. Other or not stated covers "
        "four 2020 deaths whose public release gives no detail, one 2018 death and one diving death."),
        "Source: BSEE Offshore Incident Statistics workbooks, 2015 to 2024 incidents, read 3 Dec 2026.",
    ], "Select a legend item to hide or show that outcome; hover a bar for its count.")
    return fig


SCRIPT = """(function(){function c2(n){var s=n.toFixed(2).replace(/0+$/,'').replace(/\\.$/,'');return s===''||s==='-0'?'0':s;}document.querySelectorAll('svg.ix').forEach(function(s){
var pn=s.querySelector('.pn');function restack(){if(!pn||s.dataset.kind!=='stack')return;
var t=+pn.dataset.top,b=+pn.dataset.bottom,m=+pn.dataset.ymax,base={};
s.querySelectorAll('.sr').forEach(function(g){var off=g.classList.contains('off');
g.querySelectorAll('rect.b').forEach(function(r){if(off)return;var i=r.dataset.i,v=+r.dataset.v,o=base[i]||0;
r.setAttribute('y',c2(b-(b-t)*(o+v)/m));base[i]=o+v;});});
var all=!s.querySelector('.sr.off');s.querySelectorAll('.tot text').forEach(function(x){x.style.display=all?'':'none';});}
s.querySelectorAll('.lg').forEach(function(k){k.style.cursor='pointer';function go(){
var band=k.dataset.band,on=k.getAttribute('aria-pressed')!=='false';k.setAttribute('aria-pressed',on?'false':'true');
k.style.opacity=on?'.35':'1';s.querySelectorAll('.sr[data-band="'+band+'"]').forEach(function(g){
g.classList.toggle('off',on);g.style.display=on?'none':'';});restack();}
k.addEventListener('click',go);k.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();go();}});});
var f=s.closest('figure');if(f){var h=f.querySelector('.ix-hint');if(h)h.style.display='list-item';}});})();"""

STYLE = """.fg{margin:1.5rem 0}.fg .fig-title{font-family:'Segoe UI',Helvetica,Arial,sans-serif;font-weight:600;
margin:.5rem 0 .25rem}.fg ol.fn{font-size:13px;color:#5a6b76;margin:.25rem 0 0 1.2rem;padding:0}
.fg .ix-hint{display:none}"""


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    records, files = load_records(args.raw, args.cache)
    write_csv(args.out / "sources.csv", files, ["file", "rows", "skipped_rows", "first", "last", "sha256"])
    t = tables(records, args.out)
    figures = [fig_rates(t), fig_mechanisms(t)]
    for number, fig in enumerate(figures, 1):
        (args.out / f"figure-{number}.html").write_text(ET.tostring(fig, encoding="unicode", method="html"),
                                                       encoding="utf-8")
    body = "\n".join(ET.tostring(f, encoding="unicode", method="html") for f in figures)
    (args.out / "preview.html").write_text(
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
        f"content='width=device-width,initial-scale=1'><title>HSE incident charts</title><style>{STYLE}"
        f"body{{max-width:960px;margin:2rem auto;padding:0 16px;font-family:Georgia,serif;color:#26323a;"
        f"background:#fff}}</style></head><body>{body}<script>{SCRIPT}</script></body></html>",
        encoding="utf-8")
    print(f"{len(records)} incidents; outputs in {args.out}")


if __name__ == "__main__":
    main()
