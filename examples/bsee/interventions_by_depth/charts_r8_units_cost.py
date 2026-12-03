"""Unit shares and per-event cost scenarios, in article figure order."""

import json
import math

from charts_r8_common import figure, footnotes, group, key, label, node, rows, tip
from report_text import ABANDONMENT_GROUPS, long_date


# The same category order and colours as plot_charts.plot, chart 04.
UNIT_COLOURS = {
    "wireline unit": "#376c9b",
    "coiled tubing": "#007c78",
    "hydraulic workover / snubbing": "#8c4b8e",
    "platform rig": "#9a5c1f",
    "liftboat / jack-up": "#697725",
    "intervention vessel": "#aa4444",
    "drillship / semisubmersible": "#17364c",
    "non-rig operation (recorded)": "#4d6570",
    "none named": "#777777",
    "other": "#c9c3b8",
}
DEPTHS = {
    "under 100 m": "Under 100 m",
    "100 to 500 m": "100 to 500 m",
    "500 to 1500 m": "500 to 1,500 m",
    "1500 m and deeper": "1,500 m and deeper",
    "no depth": "No depth",
}
EVENT_COLOURS = {"well work": "#427298", "permanent abandonment": "#102e46"}
COST_ROWS = {
    "platform_rigless_work": "Platform dry-tree / rigless",
    "platform_rigless_pa": "Platform dry-tree / rigless",
    "platform_casing_work": "Platform dry-tree / casing jacks",
    "platform_casing_pa": "Platform dry-tree / casing jacks",
    "deep_platform_work": "Deepwater platform dry-tree",
    "deep_platform_pa": "Deepwater platform dry-tree",
    "subsea_work": "Subsea wet-tree / drillship or semi",
    "subsea_pa": "Subsea wet-tree / drillship or semi",
    "subsea_pa_6000_9000ft": "Subsea wet-tree / drillship or semi",
}


def axis(parent, ticks, top, bottom):
    axis_group = node(parent, "g", {"class": "ax"})
    for x, value in ticks:
        node(axis_group, "line", {"x1": x, "x2": x, "y1": top, "y2": bottom,
                                  "stroke": "#d7dde1", "aria-hidden": "true"})
        label(axis_group, x, bottom + 17, value, **{"text-anchor": "middle", "font-size": 13})


def fig5(source):
    summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    year = str(summary["last_full_year"])
    selected = [r for r in rows(source, "unit_type_shares.csv") if r["period"] == year]
    table = {(r["event"], r["band"], r["unit_category"]): r for r in selected}
    if not table or len(table) != len(selected):
        raise ValueError(f"Missing or duplicate unit-share rows for {year}")
    categories = [c for c in UNIT_COLOURS
                  if any(r["unit_category"] == c and int(r["approvals"]) for r in selected)]
    chart, svg = figure(
        5, f"Units named on {year} approvals by water depth",
        "Horizontal 100 percent bars compare the units named for well work and permanent abandonment.",
        "share", 1000, 610,
    )
    # Matplotlib's three-column legend fills each column from the top.
    start = 0
    count, extra = divmod(len(categories), 3)
    for col, xpos in enumerate([27, 376, 697]):
        end = start + count + (col < extra)
        for row, category in enumerate(categories[start:end]):
            key(svg, category, category, xpos, 64 + 25 * row, UNIT_COLOURS[category])
        start = end

    left, width = 177, 725
    panel_totals = {}
    for index, event in enumerate(EVENT_COLOURS):
        panel = node(svg, "g", {"class": "pn", "data-event": event, "data-fix": "1"})
        top = 189 + 198 * index
        label(panel, 22, top - 12, event.capitalize(), **{"font-size": 16, "font-weight": "bold"})
        axis(panel, [(left + width * v / 100, f"{v}%") for v in range(0, 101, 25)],
             top, top + 142)
        bands = [band for band in DEPTHS
                 if any(r["band"] == band and r["event"] == event and int(r["approvals"])
                        for r in selected)]
        totals = {}
        offsets = {band: 0.0 for band in bands}
        for i, band in enumerate(bands):
            band_rows = [table[event, band, c] for c in categories]
            n = sum(int(r["approvals"]) for r in band_rows)
            if any(int(r["total_approvals"]) != n for r in band_rows):
                raise ValueError(f"Inconsistent approval totals for {event}, {band}")
            totals[band] = n
            y = top + 19 + 34 * i
            label(panel, left - 12, y + 4, DEPTHS[band], **{"text-anchor": "end", "font-size": 13})
            n_label = label(panel, left + width + 10, y + 4, f"n={n:,}", **{"font-size": 13})
            # All ten shares, including true zeros that have no bar area to hover.
            tip(n_label, "\n".join(f"{r['unit_category']}: {float(r['share_percent']):.1f}% "
                                   f"({r['approvals']} of {n})" for r in band_rows))
        for category in categories:
            series = group(panel, category)
            for i, band in enumerate(bands):
                row = table[event, band, category]
                share = float(row["share_percent"])
                x = left + width * offsets[band] / 100
                w = width * share / 100
                y = top + 19 + 34 * i
                bar = node(series, "rect", {
                    "x": round(x, 4), "y": y - 11, "width": round(w, 4), "height": 22,
                    "fill": UNIT_COLOURS[category], "stroke": "white", "stroke-width": 0.55,
                    "data-depth": band, "data-v": row["share_percent"],
                })
                tip(bar, f"{year} | {event} | {DEPTHS[band]} | {category}: "
                         f"{float(row['share_percent']):.1f}% ({row['approvals']} of {row['total_approvals']} approvals)")
                if share >= 7:
                    foreground = "#1f2328" if category == "other" else "white"
                    label(series, round(x + w / 2, 4), y + 4, f"{share:.1f}%",
                          **{"text-anchor": "middle", "font-size": 12, "fill": foreground,
                             "pointer-events": "none"})
                offsets[band] += share
        panel_totals[event] = sum(totals.values())
    label(svg, left + width / 2, 589, "Share of approved permits (%)", **{"text-anchor": "middle"})
    footnotes(
        chart,
        f"Wireline was the most frequently named unit on shelf well-work approvals in {year}. "
        "At 500 m and deeper, drillships and semisubmersibles were the most frequently named.",
        f"The shelf comprises water under 100 m. The BSEE permit rig/unit field records the "
        f"named unit. Equipment deployed and access configuration are unverified. The permanent-"
        f"abandonment panel covers {panel_totals['permanent abandonment']:,} approvals and excludes "
        f"temporary and unspecified abandonment.",
        "Each row uses all approvals for that event and depth. Labels show shares of at least 7%. "
        "Hiding a category keeps the original denominator and bar positions. Hover over a segment "
        "for its recorded share and count, or over a row total for every share, including zeros.",
        f"Source: BSEE BoreholeRawData.zip and eWellAPMRawData.zip, {long_date(summary['file_date'])}. "
        f"Study table: unit_type_shares.csv, {year}.",
        hint="Select a unit type in the legend to hide or show it. The bars keep their positions, and at least "
             "one type stays shown.",
    )
    return chart


def million(value):
    scaled = float(value) / 1_000_000
    decimals = max(0, 1 - math.floor(math.log10(scaled)))
    return f"{scaled:.{decimals}f}"


def fig6(source):
    costs = rows(source, "cost_table.csv")
    lookup = {r["scenario_id"]: r for r in costs}
    if set(lookup) != set(COST_ROWS) or len(costs) != len(lookup):
        raise ValueError("Cost rows differ from the article scenarios")
    dollar_years = {r["dollar_year"] for r in costs}
    if len(dollar_years) != 1:
        raise ValueError("Cost rows do not share a dollar year")
    dollar_year = dollar_years.pop()
    # the subsea abandonment rows carry their water depths on a third label line, so each takes 16 px more height
    depth_lines = {"subsea_pa": "3,000 / 6,000 ft, 914 / 1,829 m",
                   "subsea_pa_6000_9000ft": "6,000 / 9,000 ft, 1,829 / 2,743 m"}
    extra = 16 * len(depth_lines)
    chart, svg = figure(
        6, f"Cost per event by access type in {dollar_year} dollars",
        "Ranges show low to high costs on a logarithmic scale. Diamonds mark the base scenario.",
        "range", 1000, 642 + extra,
    )
    for i, (event, colour) in enumerate(EVENT_COLOURS.items()):
        key(svg, event, event.capitalize(), 26 + 225 * i, 64, colour)
    panel = node(svg, "g", {"class": "pn", "data-fix": "1"})
    left, right = 310, 749

    def x(millions):
        return round(left + (right - left) * math.log(millions / 0.2) / math.log(25 / 0.2), 4)

    ticks = ("0.20", "0.50", "1.0", "2.0", "5.0", "10", "20")
    axis(panel, [(x(float(t)), t) for t in ticks], 110, 570 + extra)
    label(panel, 25, 96, "Access and event", **{"font-size": 13, "font-weight": "bold"})
    label(panel, 772, 96, "Low / base / high (USD million)", **{"font-size": 13, "font-weight": "bold"})
    groups = {event: group(panel, event) for event in EVENT_COLOURS}
    shift = 0  # height added by the three-line rows above this one
    for i, (scenario, access) in enumerate(COST_ROWS.items()):
        row = lookup[scenario]
        event = row["event"]
        mark = node(groups[event], "g", {"data-scenario": scenario})
        values = [row[field] for field in ("low_usd", "base_usd", "high_usd")]
        if row["pricing_method"] == "not priced":
            if any(values):
                raise ValueError(f"Unpriced scenario has a cost in {scenario}")
            tip(mark, f"{access} | {event}: not priced")
        else:
            tip(mark, f"{access} | {event} | {row['applicability'].replace('TLP ', 'tension-leg platform (TLP) ')}\n"
                      f"Low USD {million(values[0])} million | Base USD {million(values[1])} million | "
                      f"High USD {million(values[2])} million "
                      f"({dollar_year}, {row['pricing_method']})")
        y = 130 + i * 52 + shift
        label(mark, 25, y - 3, access, **{"font-size": 14})
        label(mark, 25, y + 14, event.capitalize(), **{"font-size": 13, "fill": "#485765"})
        if scenario in depth_lines:
            # the water depths go on a third line, so the label column stays left of the plot
            label(mark, 25, y + 30, f"({depth_lines[scenario]})", **{"font-size": 13, "fill": "#485765"})
            shift += 16
        if row["pricing_method"] == "not priced":
            label(mark, 772, y + 4, "not priced", **{"font-size": 14})
            continue
        low, base, high = [x(float(v) / 1_000_000) for v in values]
        node(mark, "line", {"x1": low, "x2": high, "y1": y, "y2": y,
                             "stroke": EVENT_COLOURS[event], "stroke-width": 8})
        points = f"{base},{y-5} {base+5:.4f},{y} {base},{y+5} {base-5:.4f},{y}"
        node(mark, "polygon", {"points": points, "fill": "#12181b", "stroke": "white", "stroke-width": 0.7})
        label(mark, 772, y + 4, " / ".join(million(v) for v in values), **{"font-size": 14})
    label(panel, (left + right) / 2, 625 + extra, f"USD million per well / event ({dollar_year}, log scale)",
          **{"text-anchor": "middle", "font-size": 14})
    summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    last = str(summary["last_full_year"])
    counts = [r for r in rows(source, "counts_by_year_band_group.csv")
              if r["year"] == last and r["group"] in ABANDONMENT_GROUPS]
    pa = sum(int(r["permits"]) for r in counts if r["group"] == "permanent abandonment")
    total = sum(int(r["permits"]) for r in counts)
    footnotes(
        chart,
        "In the well-work scenarios, a subsea job from a drillship or semisubmersible costs about "
        "nine to ten times a light shelf job. The platform spreads include mobilisation. The subsea "
        "costs exclude rig mobilisation.",
        "The line spans the low and high scenarios. The diamond marks the base. Well-work durations "
        "are 7, 10.5 and 14 days. These are scenarios, not outcome quantiles. Spread scenarios exclude "
        "allowances. The published deepwater platform abandonment total includes allowances. "
        "Dry-tree conductor removal is separate.",
        "The rigless shelf source case covers 50 to 400 ft (15 to 122 m) of water. The casing-jack source case "
        "covers depths above 400 ft (122 m). Published deepwater platform cases use 1,700, 3,000 and 5,000 ft "
        "(518, 914 and 1,524 m). "
        "Subsea wells have a wet tree on the seabed. The two subsea abandonment rows give water "
        "depth for the low/base case first and for the high case second. Access determines the spread.",
        f"Permanent-abandonment costs apply to {pa:,} of {total:,} abandonment approvals in {last}.",
        "Sources: BSEE TAP-738 (2015), BOEM EIS 2016-018 (2016), BOEM MAG-PLAN Alaska update "
        "(2012) and BSEE Pacific cost update, volume 2 (2015). Study table: cost_table.csv.",
        hint="Select an event type in the legend to hide or show it. The scale stays fixed, and at least one "
             "event type stays shown.",
    )
    return chart

