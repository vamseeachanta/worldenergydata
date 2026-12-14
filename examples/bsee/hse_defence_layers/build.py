"""Build the defence-layer tables, two interactive SVG charts and, optionally, the article page.

Usage:
    python build.py --raw DIR --reports DIR --out DIR [--cache records.json]
                    [--kit DIR] [--head FILE --code-commit SHA]

``--raw`` holds the 13 BSEE incident workbooks used by ``examples/bsee/hse_incident_review``
(the same ``--cache`` file works for both). ``--reports`` holds the BSEE district investigation
report PDFs listed in ``data/report_manifest.csv``; each is matched by SHA-256 and read with
``pdftotext -layout`` (poppler), so the file names do not matter. Nothing is downloaded here.
The defence-layer readings of each report's causes are a committed input
(``data/defence_layer_labels.csv``; definitions in ``data/defence_layer_rubric.md``).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from worldenergydata.hse import investigation_reports as inv

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("hse_review_build", HERE.parent / "hse_incident_review/build.py")
review = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(review)  # shared loaders and the ix_toggle chart helpers
c2, node, figure, key, footnotes, nice, read_csv, write_csv = (
    review.c2, review.node, review.figure, review.key, review.footnotes, review.nice, review.read_csv,
    review.write_csv)
NAVY, TEAL, GREY, INK, RULE = review.NAVY, review.TEAL, review.GREY, review.INK, review.RULE
YEARS = review.YEARS
RECENT = review.RECENT
LAYER_LABEL = {"individual": "Individual", "team": "Team", "company": "Company", "equipment": "Equipment"}
CODE_FOR_LAYER = {"individual": "human_error", "equipment": "equipment_failure"}  # no code exists for team or company


def report_texts(reports: Path, manifest: list[dict]) -> dict[str, str]:
    """report_key -> pdftotext text, for every parsed manifest row; a missing PDF stops the build."""
    by_sha = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in sorted(reports.glob("*.pdf"))}
    texts = {}
    for row in manifest:
        if row["status"] != "parsed":
            continue
        pdf = by_sha.get(row["sha256"])
        if pdf is None:
            raise FileNotFoundError(f"No PDF with sha256 {row['sha256'][:12]} for {row['report_key']}")
        texts[row["report_key"]] = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True,
                                                  capture_output=True, text=True).stdout
    return texts


def load_labels() -> dict[str, set[str]]:
    return {r["report_key"]: {x for x in r["layers"].split(";") if x}
            for r in read_csv(HERE / "data/defence_layer_labels.csv")}


def tables(records, reports: dict[str, inv.InvestigationReport], labels, out: Path) -> dict:
    silent = inv.silent_share_by_year(records, YEARS)
    report_silent = {y: {"reports": 0, "no_coded_cause": 0} for y in RECENT}
    for rep in reports.values():
        report_silent[rep.year]["reports"] += 1
        report_silent[rep.year]["no_coded_cause"] += not rep.causes
    rows = []
    for y in YEARS:
        r = report_silent.get(y)
        rows.append({"year": y, "incidents": silent[y]["incidents"], "no_coded_cause": silent[y]["no_coded_cause"],
                     "share_no_coded_cause": f"{silent[y]['share']:.3f}",
                     "investigated_reports": r["reports"] if r else "",
                     "investigated_no_coded_cause": r["no_coded_cause"] if r else "",
                     "investigated_share": f"{r['no_coded_cause'] / r['reports']:.3f}" if r and r["reports"] else ""})
    write_csv(out / "silent_share_by_year.csv", rows, list(rows[0]))
    keys = sorted(reports)
    counts = inv.layer_counts(keys, labels)
    coded = {layer: sum(CODE_FOR_LAYER.get(layer) in reports[k].causes for k in keys) for layer in inv.DEFENCE_LAYERS}
    layer_rows = [{"layer": layer, "reports_naming_layer": counts[layer], "reports_with_matching_code": coded[layer]
                   if layer in CODE_FOR_LAYER else "", "reports": len(keys)} for layer in inv.DEFENCE_LAYERS]
    layer_rows.append({"layer": "none_named", "reports_naming_layer": counts["none_named"],
                       "reports_with_matching_code": sum(not reports[k].causes for k in keys), "reports": len(keys)})
    write_csv(out / "layer_counts.csv", layer_rows, list(layer_rows[0]))
    groups = {"human_error_only": lambda c: c == {"human_error"},
              "equipment_failure_only": lambda c: c == {"equipment_failure"},
              "human_error_and_equipment_failure": lambda c: {"human_error", "equipment_failure"} <= c,
              "other_codes": lambda c: bool(c) and not ({"human_error", "equipment_failure"} & c),
              "no_code": lambda c: not c}
    cross = []
    for name, test in groups.items():
        members = [k for k in keys if test(set(reports[k].causes))]
        sub = inv.layer_counts(members, labels)
        cross.append({"block_9_codes": name, "reports": len(members), **{layer: sub[layer] for layer in sub}})
    write_csv(out / "codes_against_layers.csv", cross, list(cross[0]))
    return {"silent": silent, "report_silent": report_silent, "counts": counts, "coded": coded, "n": len(keys),
            "cross": {r["block_9_codes"]: r for r in cross}}


def fig_silent(t) -> ET.Element:
    silent, rs = t["silent"], t["report_silent"]
    width, height, left, right, top, bottom = 960, 420, 90, 940, 70, 330
    fig, svg = figure(1, "Incidents with no coded cause, US offshore, 2013 to 2024",
                      "Bars by year: share of all reported incidents, and of incidents with a district "
                      "investigation report, on which no BSEE cause box is checked.", "panels", width, height)
    key(svg, "all", "All reported incidents", left, 30, NAVY)
    key(svg, "investigated", "Incidents with a district investigation report (2015 to 2024)", left + 240, 30, TEAL)
    panel = node(svg, "g", {"class": "pn", "data-top": top, "data-bottom": bottom, "data-fix": 1})
    axis = node(panel, "g", {"class": "ax"})
    for i in range(6):
        value = i * 0.2
        y = bottom - (bottom - top) * value
        node(axis, "line", {"x1": left, "y1": c2(y), "x2": right, "y2": c2(y), "stroke": RULE, "stroke-width": 0.7})
        node(axis, "text", {"x": left - 8, "y": c2(y + 3.5), "font-size": 12, "text-anchor": "end"},
             f"{value * 100:.0f} %")
    slot = (right - left) / len(YEARS)
    series = {"all": node(panel, "g", {"class": "sr", "data-band": "all"}),
              "investigated": node(panel, "g", {"class": "sr", "data-band": "investigated"})}
    for i, year in enumerate(YEARS):
        x = left + slot * i
        bars = [("all", silent[year]["share"], silent[year]["no_coded_cause"], silent[year]["incidents"], NAVY)]
        if year in rs and rs[year]["reports"]:
            r = rs[year]
            bars.append(("investigated", r["no_coded_cause"] / r["reports"], r["no_coded_cause"], r["reports"], TEAL))
        for j, (band, share, n, total, fill) in enumerate(bars):
            bx = x + slot * (0.14 + 0.37 * j)
            h = (bottom - top) * share
            rect = node(series[band], "rect", {"x": c2(bx), "y": c2(bottom - h), "width": c2(slot * 0.34),
                                               "height": c2(h), "fill": fill})
            node(rect, "title", {}, f"{year}: {share * 100:.0f} % ({n} of {total})")
        node(panel, "text", {"x": c2(x + slot / 2), "y": bottom + 18, "text-anchor": "middle", "font-size": 12}, year)
    node(svg, "text", {"x": (left + right) / 2, "y": bottom + 46, "text-anchor": "middle"}, "Calendar year")
    first, last = YEARS[0], YEARS[-1]
    total = sum(s["incidents"] for s in silent.values())
    none = sum(s["no_coded_cause"] for s in silent.values())
    inv_total = sum(r["reports"] for r in rs.values())
    inv_none = sum(r["no_coded_cause"] for r in rs.values())
    footnotes(fig, [
        (f"{none:,} of {total:,} incidents reported from {first} to {last} ({none / total * 100:.0f} %) carry no "
         f"checked cause box; among the {inv_total} incidents with a district investigation report (2015 to 2024), "
         f"{inv_none} ({inv_none / inv_total * 100:.0f} %) do."),
        ("The cause boxes are the nine on the BSEE incident form: equipment failure, human error, external damage, "
         "slip trip and fall, weather, leak, upset water treating, overboard drilling fluid and other. More than one "
         "box can be checked."),
        ("Investigated incidents are those with a public district investigation report; the boxes are read from "
         "block 9 (block 8 before 2018) of each report."),
        "Source: BSEE incident workbooks and district investigation reports, read 3 Dec 2026.",
    ], "Select a legend item to hide or show that series; hover a bar for its count.")
    return fig


def fig_layers(t) -> ET.Element:
    counts, coded, n = t["counts"], t["coded"], t["n"]
    width, label_x, x0, x1, top, rowh = 960, 170, 190, 900, 78, 52
    rows = list(inv.DEFENCE_LAYERS)
    height = top + rowh * len(rows) + 70
    fig, svg = figure(2, f"Defence layers in the code and in the investigator's causes, {n} reports, 2015 to 2024",
                      "Paired horizontal bars for each defence layer: share of district investigation reports whose "
                      "cause box points to the layer, and share whose probable or contributing causes name it.",
                      "panels", width, height)
    key(svg, "code", "Cause box checked for the layer", x0, 30, GREY)
    key(svg, "found", "Layer named in the investigator's causes", x0 + 290, 30, NAVY)
    panel = node(svg, "g", {"class": "pn", "data-top": top, "data-bottom": top + rowh * len(rows), "data-fix": 1})
    axis = node(panel, "g", {"class": "ax"})
    for i in range(6):
        value = i * 0.2
        x = x0 + (x1 - x0) * value
        node(axis, "line", {"x1": c2(x), "x2": c2(x), "y1": top - 6, "y2": top + rowh * len(rows), "stroke": RULE,
                            "stroke-width": 0.7})
        node(axis, "text", {"x": c2(x), "y": top + rowh * len(rows) + 16, "text-anchor": "middle", "font-size": 12},
             f"{value * 100:.0f} %")
    node(svg, "text", {"x": (x0 + x1) / 2, "y": top + rowh * len(rows) + 42, "text-anchor": "middle",
                       "font-size": 12, "fill": "#5a6b76"}, f"Share of the {n} reports")
    groups = {"code": node(panel, "g", {"class": "sr", "data-band": "code"}),
              "found": node(panel, "g", {"class": "sr", "data-band": "found"})}
    for r, layer in enumerate(rows):
        y0 = top + rowh * r
        node(svg, "text", {"x": label_x, "y": c2(y0 + rowh / 2 + 4), "text-anchor": "end"}, LAYER_LABEL[layer])
        for s, (band, value, fill) in enumerate((("code", coded[layer] if layer in CODE_FOR_LAYER else None, GREY),
                                                 ("found", counts[layer], NAVY))):
            y = y0 + 8 + s * 19
            if value is None:
                node(groups[band], "text", {"x": x0 + 4, "y": c2(y + 12), "font-size": 11.5, "fill": "#5a6b76"},
                     "no box exists for this layer")
                continue
            w = (x1 - x0) * value / n
            bar = node(groups[band], "rect", {"x": x0, "y": c2(y), "width": c2(w), "height": 15, "fill": fill})
            node(bar, "title", {}, f"{LAYER_LABEL[layer]}: {value} of {n} reports ({value / n * 100:.0f} %)")
            node(groups[band], "text", {"x": c2(x0 + w + 5), "y": c2(y + 12), "font-size": 11.5},
                 f"{value / n * 100:.0f} % ({value})")
    he = t["cross"]["human_error_only"]
    footnotes(fig, [
        (f"Of the {he['reports']} reports whose only checked box is human error, the investigator's causes name the "
         f"company layer in {he['company']} and the team layer in {he['team']}."),
        ("The form has a box for human error (shown against the individual layer) and for equipment failure; it has "
         "no box for team or company defences, so those appear only in the investigator's text."),
        ("Classification method: one model read blocks 18 and 19 (probable and contributing causes) of each report "
         "blind against fixed definitions of the four layers and named every layer the text attributes a cause to; "
         "a report can name several layers or none. A second model, reading 60 randomly chosen reports blind "
         "against the same definitions, agreed on 54 of 60 label sets (Cohen's kappa 0.89 to 0.97 by layer; "
         "the company layer rests on only 10 labels in the sample)."),
        f"{counts['none_named']} reports name no layer (the causes only restate the event or are not determined).",
        "Source: BSEE district investigation reports for incidents from 2015 to 2024, read 3 Dec 2026.",
    ], "Select a legend item to hide or show that series; hover a bar for its count.")
    return fig


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--head", type=Path)
    parser.add_argument("--code-commit")
    args = parser.parse_args(argv)
    if args.head and not args.code_commit:
        parser.error("--head needs --code-commit, so the article's code link is pinned")
    args.out.mkdir(parents=True, exist_ok=True)
    records, _ = review.load_records(args.raw, args.cache)
    manifest = read_csv(HERE / "data/report_manifest.csv")
    reports = {}
    for report_key, text in report_texts(args.reports, manifest).items():
        rep = inv.parse_report_text(text)
        if rep.occurred.isoformat() != report_key[:10]:
            raise ValueError(f"{report_key}: report date {rep.occurred} does not match its key")
        reports[report_key] = rep
    t = tables(records, reports, load_labels(), args.out)
    figures = [fig_silent(t), fig_layers(t)]
    html = [ET.tostring(f, encoding="unicode", method="html") for f in figures]
    for number, text in enumerate(html, 1):
        (args.out / f"figure-{number}.html").write_text(text, encoding="utf-8")
    style, script = review.kit_assets(args.kit)
    (args.out / "preview.html").write_text(
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
        f"content='width=device-width,initial-scale=1'><title>Defence layer charts</title><style>{style}"
        f"body{{max-width:960px;margin:2rem auto;padding:0 16px;font-family:Georgia,serif;color:#26323a;"
        f"background:#fff}}</style></head><body>{''.join(html)}"
        + (f"<script>{script}</script>" if script else "") + "</body></html>", encoding="utf-8")
    if args.head:
        sys.path.insert(0, str(HERE))
        import article  # the article builder beside this script

        article.write(args.out, args.head.read_text(encoding="utf-8"), html, style, script, args.code_commit, reports)
    print(f"{len(records)} incidents, {len(reports)} reports; outputs in {args.out}")


if __name__ == "__main__":
    main()
