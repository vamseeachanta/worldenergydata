"""Portable annual SVG overlays, offline year readouts and the standard figure manifest."""

import csv
import json
import math
import re
import textwrap
from collections import defaultdict
from decimal import Context, Decimal, InvalidOperation
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from ..half_decade import _FONT
from ..yearly_trend import render_svg as render_depth_panels
from ..yearly_trend import round_svg_positions, validate_coordinate_decimals
from .annual import BAND_COLORS, BANDS, with_trends

KINDS = ("line", "stacked_bar", "grouped_bar")
MEASURE_COLORS = (
    "#245476",
    "#ac501e",
    "#00796e",
    "#924975",
    "#82701a",
    "#5247a1",
    "#9b372e",
    "#407834",
    "#575b63",
)


def _validate_measure(measure):
    if not isinstance(measure, str) or not measure.strip():
        raise ValueError("measure must be a nonblank string")


def _validate_figure_labels(figure, xlabel):
    number = figure["figure_number"]
    if len(figure["groups"]) != len(figure["labels"]):
        raise ValueError(f"Figure {number} requires one label for each group")
    if not isinstance(xlabel, str) or not xlabel.strip():
        raise ValueError(f"Figure {number} requires a nonblank xlabel")
    if "empty_denominator_label" in figure:
        label = figure["empty_denominator_label"]
        if not isinstance(label, str) or not label.strip():
            raise ValueError(
                f"Figure {number} requires a nonblank empty_denominator_label"
            )


def make_figure(
    number,
    title,
    ylabel,
    measure,
    series,
    note,
    *,
    by_depth=False,
    csv_name="annual_trends.csv",
    window_definitions=None,
    kind="line",
    means=True,
    annual=True,
    own_scale=False,
    bands=None,
    dashed=(),
    colors=None,
    legend="series",
):
    """Describe one main overlay. Series are ordered (group key, legend label) pairs.

    ``kind`` is "line" (default), "stacked_bar" (segments add to the bar
    total) or "grouped_bar" (side-by-side bars that do not add). A line figure
    may omit its trailing means (``means=False``) or its annual values
    (``annual=False``). ``bands`` records a depth band per series and colours
    it by that band unless ``colors`` gives one hex colour per series.
    ``dashed`` names group keys drawn dashed in this figure only, or maps each
    to its own SVG dash pattern. A figure with ``own_scale=True`` keeps its own
    axis but stays in the scale notes. ``legend="split"`` gives a line figure
    with annual values and means one legend entry per line type ("<label>,
    yearly" and "<label>, 5 year trailing mean"), each switching its own line.
    """
    _validate_measure(measure)
    if legend not in ("series", "split"):
        raise ValueError(f"Unknown legend layout: {legend!r}")
    if legend == "split" and (kind != "line" or not means or not annual):
        raise ValueError("A split legend needs a line figure with annual values and means")
    series = list(series)
    if not series or len(series) > len(MEASURE_COLORS):
        raise ValueError("A figure needs one to nine named series")
    if by_depth and tuple(label for _, label in series) != BANDS:
        raise ValueError("A depth overlay needs the four standard bands in order")
    if kind not in KINDS:
        raise ValueError(f"Unknown figure kind: {kind!r}")
    if not (means or annual):
        raise ValueError("A line figure must draw annual values or means")
    if kind != "line" and (not means or not annual or dashed or window_definitions):
        raise ValueError("Bar figures draw annual values only")
    if bands is not None:
        bands = list(bands)
        if by_depth or len(bands) != len(series) or not set(bands) <= set(BANDS):
            raise ValueError("bands needs one standard depth band per series")
    if isinstance(dashed, dict):
        dashed = dict(dashed)
        if not all(
            isinstance(pattern, str)
            and re.fullmatch(r"\d+(?:\.\d+)?(?: \d+(?:\.\d+)?)+", pattern)
            for pattern in dashed.values()
        ):
            raise ValueError("A dash pattern is space separated lengths")
    else:
        dashed = list(dashed)
    if not set(dashed) <= {group for group, _ in series}:
        raise ValueError("dashed names a group outside the figure")
    if colors is not None:
        colors = list(colors)
        if len(colors) != len(series) or not all(
            isinstance(c, str) and re.fullmatch(r"#[0-9a-f]{6}", c) for c in colors
        ):
            raise ValueError("colors needs one lower-case #rrggbb colour per series")
    stem = f"figure-{number.lower()}"
    figure = {
        "figure_number": number,
        "title": title,
        "ylabel": ylabel,
        "measure": measure,
        "note": note,
        "role": "main",
        "x_unit": "year",
        "trend": "moving_average_5y_trailing",
        "view": "annual",
        "layout": "overlay",
        "panel_by": "none",
        "series_by": "depth_band" if by_depth or bands else "measure",
        "groups": [group for group, _ in series],
        "labels": [label for _, label in series],
        "csv": csv_name,
        "svg": stem + ".svg",
        "interactive": stem + ".html",
    }
    # Optional keys appear only when set, so existing manifests keep their bytes.
    if kind != "line":
        figure["kind"] = kind
    if kind != "line" or not means:
        figure["trend"] = "none"
    if not means:
        figure["means"] = False
    if not annual:
        figure["annual"] = False
    if own_scale:
        figure["own_scale"] = True
    if bands is not None:
        figure["bands"] = bands
    if dashed:
        figure["dashed"] = dashed
    if colors is not None:
        figure["colors"] = colors
    if legend == "split":
        figure["legend"] = "split"
    if window_definitions is not None:
        groups, labels = figure["groups"], figure["labels"]
        if (
            by_depth
            or len(series) != 2
            or len(set(groups)) != 2
            or len({label.strip().casefold() for label in labels}) != 2
            or set(window_definitions) != set(groups)
        ):
            raise ValueError(
                "Window definitions require two distinct plotted groups and labels"
            )
        windows = {}
        for style, (key, label) in zip(("solid", "dashed"), series):
            definition = window_definitions[key]
            if (
                not isinstance(definition, str)
                or not definition.strip()
                or not label.strip()
                or definition.strip().casefold() == label.strip().casefold()
            ):
                raise ValueError(f"Expected a time boundary for {label}")
            windows[style] = {"label": label, "definition": definition.strip()}
        figure["windows"] = windows
    return figure


def scale(peak):
    """Smallest covering nice top with four to six ticks on a zero based axis."""
    if peak <= 0:
        return 1, 0.2
    peak = Decimal(str(peak))
    exponent = peak.adjusted()
    # Smaller decades cannot cover the peak even with five intervals at step 5.
    steps = [
        Decimal(factor).scaleb(k)
        for k in (exponent - 1, exponent)
        for factor in (1, 2, 5)
    ]
    top, step = min(
        (count * step, step)
        for step in steps
        for count in (3, 4, 5)
        if count * step >= peak
    )
    return float(top), float(step)


def format_number(value, *, grouped=True):
    """Display measured values in fixed point and calendar years without grouping."""
    decimal = Decimal(str(value))
    if not decimal:
        return "0"
    return format(decimal.normalize(Context(prec=15)), ",f" if grouped else "f")


SCALE_NOTES = ("peers", "adjacent")


def assign_scales(figures, peaks, figure_peaks=None, notes="peers"):
    """Assign y scales. ``figure_peaks`` overrides a figure's peak by figure number.

    With ``notes="peers"`` (default), every member of a measure whose figures
    differ in scale names each peer's maximum. With ``notes="adjacent"``, each
    member of a measure with two or more figures states its own maximum and
    names only the figures beside it, in the given order, that share its scale.
    """
    if notes not in SCALE_NOTES:
        raise ValueError(f"Unknown scale notes style: {notes!r}")
    figure_peaks = figure_peaks or {}
    measures = defaultdict(list)
    for fig in figures:
        _validate_measure(fig["measure"])
        measures[fig["measure"]].append(fig)
    for measure, members in measures.items():
        maxima = [
            (
                figure_peaks[f["figure_number"]]
                if f["figure_number"] in figure_peaks
                else max(peaks[group] for group in f["groups"])
            )
            for f in members
        ]
        pooling = [p for f, p in zip(members, maxima) if not f.get("own_scale")]
        pooled = scale(max(pooling)) if pooling else (1, 0.2)
        cutoff = Decimal("0.3") * Decimal(str(pooled[0]))
        eligible = [
            not f.get("own_scale") and Decimal(str(peak)) >= cutoff
            for f, peak in zip(members, maxima)
        ]
        can_share = sum(eligible) >= 2
        for fig, peak, qualifies in zip(members, maxima, eligible):
            fig.pop("scale_note", None)
            shared = qualifies and can_share
            top, step = pooled if shared else scale(peak)
            fig["y_scale"] = {
                "max": top,
                "step": step,
                "shared": f"measure:{measure}" if shared else "panels",
            }
        if notes == "peers" and len({f["y_scale"]["max"] for f in members}) > 1:
            for fig in members:
                peers = [
                    f"{format_number(f['y_scale']['max'])} in Figure {f['figure_number']}"
                    for f in members
                    if f is not fig
                ]
                fig["scale_note"] = (
                    f"Y maximum {format_number(fig['y_scale']['max'])}, against "
                    + ", ".join(peers)
                    + "."
                )
    if notes == "adjacent":
        _adjacent_scale_notes(figures, measures)


def _adjacent_scale_notes(figures, measures):
    for index, fig in enumerate(figures):
        if len(measures[fig["measure"]]) < 2:
            continue
        axis = fig["y_scale"]
        beside = [figures[i] for i in (index - 1, index + 1) if 0 <= i < len(figures)]
        shared = [
            f["figure_number"]
            for f in beside
            if axis["shared"] != "panels"
            and f["measure"] == fig["measure"]
            and f["y_scale"] == axis
        ]
        note = f"Y maximum {format_number(axis['max'])}"
        if shared:
            note += ", shared with Figure" + (
                f"s {' and '.join(shared)}" if len(shared) > 1 else f" {shared[0]}"
            )
        fig["scale_note"] = note + "."


def element(parent, tag, **attrs):
    return ET.SubElement(
        parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()}
    )


def label(parent, x, y, words, **attrs):
    element(parent, "text", x=x, y=y, **attrs).text = words


def tint(color):
    channels = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * 0.42):02x}" for c in channels)


def _caption(fig):
    note = (fig["note"] or "").strip()
    if note and not note.endswith((".", "!", "?", ";")):
        note += "."
    clauses = [note]
    for style, window in fig.get("windows", {}).items():
        clauses.append(
            f"{window['label']} ({style}) covers {window['definition'].rstrip('.')}."
        )
    if fig.get("blank_cells") and fig.get("annual", True):
        clauses.append("Blank annual values: " + ", ".join(fig["blank_cells"]) + ".")
        if fig.get("kind") == "stacked_bar":
            clauses.append("A year with a blank segment draws no bar.")
    clauses.extend(fig[key] for key in ("coverage_note", "scale_note") if key in fig)
    return " ".join(clause for clause in clauses if clause)


def render(
    figure,
    groups,
    *,
    xlabel,
    dashed_groups=(),
    partial_label="partial",
    previous=None,
    next_part=None,
    coordinate_decimals=2,
):
    """Render an overlay from selected, aligned annual row mappings."""
    _validate_figure_labels(figure, xlabel)
    validate_coordinate_decimals(coordinate_decimals)
    kind = figure.get("kind", "line")
    bars = kind != "line"
    means = figure.get("means", True)
    annual = figure.get("annual", True)
    labels = figure["labels"]
    series = [groups[k] for k in figure["groups"]]
    years = sorted(series[0])
    if any(set(s) != set(years) for s in series) or years != list(
        range(years[0], years[-1] + 1)
    ):
        raise ValueError("Figure series require a common complete calendar")
    partial = {
        year for cells in series for year, row in cells.items() if row["partial"]
    }
    if partial and partial != {years[-1]}:
        raise ValueError("Only the final calendar year may be partial")
    # Lay out the legend above the plot; each entry toggles its data and trend together,
    # or, with a split legend, one entry per line type toggles that line alone.
    split = figure.get("legend") == "split"
    entries = (
        [f"{name}, {part}" for name in labels for part in _SPLIT_PARTS]
        if split
        else labels
    )
    legend = []
    left, right = 68, 764
    x, y = left, 88
    for name in entries:
        width = 66 + 9 * len(name)
        if x + width > 786:
            x, y = left, y + 30
        legend.append((x, y))
        x += width
    top, bottom = y + 57, y + 332
    caption = figure.get("caption")
    if caption is None:
        caption = _caption(figure)
    notes = textwrap.wrap(caption, width=90)
    links = [
        (name, part)
        for name, part in (("Previous part", previous), ("Next part", next_part))
        if part
    ]
    height = bottom + 100 + 22 * (len(notes) + len(links))
    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "role": "img",
            "aria-label": figure["title"],
            "font-family": _FONT,
            "font-size": "16",
            "fill": "#203340",
            "width": "800",
            "height": str(height),
            "viewBox": f"0 0 800 {height}",
        },
    )
    element(root, "title").text = figure["title"]
    element(root, "rect", width="800", height=height, fill="white")
    label(root, 22, 32, figure["title"], font_size=22, font_weight="bold")
    label(root, 22, 58, _subtitle(kind, means, annual))
    if "colors" in figure:
        colors = figure["colors"]
    elif "bands" in figure:
        colors = [BAND_COLORS[band] for band in figure["bands"]]
    elif figure["series_by"] == "depth_band":
        colors = [BAND_COLORS[name] for name in labels]
    else:
        colors = MEASURE_COLORS
    dashed_groups = set(dashed_groups).union(figure.get("dashed", ()))
    patterns = figure["dashed"] if isinstance(figure.get("dashed"), dict) else {}
    styles = []
    for index, (name, group) in enumerate(zip(labels, figure["groups"])):
        color = colors[index]
        if (
            "windows" in figure
            and name == figure["windows"]["solid"]["label"]
            and group in dashed_groups
        ):
            raise ValueError(f"Solid window {name} conflicts with dashed_groups")
        dash = (
            {"stroke_dasharray": patterns.get(group, "9 6")}
            if not bars
            and (
                group in dashed_groups
                or (
                    figure["series_by"] == "measure" and len(labels) == 2 and index == 1
                )
            )
            else {}
        )
        styles.append((color, dash))
        if split:
            _split_legend(root, index, entries, legend, color, dash)
            continue
        x, y = legend[index]
        key = element(root, "g", data_legend=index)
        element(
            key,
            "rect",
            x=x - 6,
            y=y - 18,
            height=27,
            width=55 + 9 * len(name),
            fill="white",
        )
        if bars:
            element(key, "rect", x=x, y=y - 12, width=32, height=14, fill=color)
        else:
            element(
                key,
                "line",
                x1=x,
                y1=y - 5,
                x2=x + 32,
                y2=y - 5,
                stroke=color,
                stroke_width=3,
                **dash,
            )
        label(key, x + 38, y, name)
    label(root, left, top - 12, figure["ylabel"], font_weight="bold")
    maximum, step = (figure["y_scale"][k] for k in ("max", "step"))

    slot = (right - left) / len(years)

    def xpos(year):
        if bars:
            # Bars sit in equal slots so the first and last stay inside the axis.
            return left + slot * (year - years[0] + 0.5)
        return left + (right - left) * (year - years[0]) / max(1, years[-1] - years[0])

    def ypos(value):
        return bottom - (bottom - top) * value / maximum

    for i in range(round(maximum / step) + 1):
        tick = Decimal(str(step)) * i
        y = ypos(float(tick))
        element(root, "line", x1=left, x2=right, y1=y, y2=y, stroke="#cfd9de")
        label(root, left - 9, y + 5, format_number(tick), text_anchor="end")
    xticks = [
        years[0],
        *(yr for yr in years[1:-1] if yr % 5 == 0 and years[-1] - yr >= 2),
        years[-1],
    ]
    for yr in dict.fromkeys(xticks):
        label(
            root,
            xpos(yr),
            bottom + 27,
            format_number(yr, grouped=False),
            text_anchor="middle",
        )
    if partial:
        label(
            root,
            xpos(years[-1]) if bars else right,
            bottom + 48,
            partial_label,
            text_anchor="middle" if partial_label == "partial" else "end",
        )
    label(
        root,
        (left + right) / 2,
        bottom + 54,
        xlabel,
        text_anchor="middle",
        font_weight="bold",
    )

    if bars:
        _draw_bars(
            root,
            figure,
            series,
            labels,
            [color for color, _ in styles],
            years,
            partial,
            xpos,
            ypos,
            slot,
            coordinate_decimals,
        )
    if split:
        _split_lines(
            root, figure, series, labels, styles, years, partial, xpos, ypos,
            coordinate_decimals,
        )
    lines = [] if bars or split else list(zip(series, labels, styles))
    for index, (cells, name, (color, dash)) in enumerate(lines):
        group = element(root, "g", data_series=index, data_label=name)
        for key, line_kind, stroke, width in (
            # The lighter tint sets means apart from annual lines; alone, they keep
            # the full colour.
            ("moving_average", "trend", tint(color) if annual else color, 4.5),
            ("value", "annual", color, 2),
        ):
            if not (means if key == "moving_average" else annual):
                continue
            points = []
            connected = False
            for yr in years:
                value = cells[yr][key]
                if value is None:
                    connected = False
                    continue
                vertex = f"{xpos(yr):.{coordinate_decimals}f},{ypos(value):.{coordinate_decimals}f}"
                points.append("L" + vertex if connected else "M" + vertex + "l0,0")
                connected = True
            if points:
                element(
                    group,
                    "path",
                    d=" ".join(points),
                    fill="none",
                    stroke=stroke,
                    stroke_width=width,
                    stroke_linecap="round",
                    **{"class": line_kind},
                    **dash,
                )
        for yr in years:
            row = cells[yr]
            _zero_denominator(figure["figure_number"], yr, row)
            if not annual:
                _mean_target(group, name, yr, row["moving_average"], xpos, ypos)
                continue
            if row["value"] is None:
                continue
            value = row["value"]
            mean = row["moving_average"]
            point = element(
                group,
                "circle",
                cx=xpos(yr),
                cy=ypos(value),
                r=5,
                stroke=color,
                stroke_width=2,
                fill="white" if yr in partial else color,
                data_year=yr,
            )
            result = "unavailable" if mean is None else format_number(mean)
            when = format_number(yr, grouped=False) + (
                " (partial)" if yr in partial else ""
            )
            reading = f"{name}, {when}. Annual value {format_number(value)}."
            element(point, "title").text = (
                f"{reading} Five year mean {result}." if means else reading
            )
    for i, line in enumerate(notes):
        label(root, 22, bottom + 86 + i * 22, line)
    for i, (direction, (title, href)) in enumerate(links, start=len(notes)):
        if not href.strip() or urlsplit(href).scheme.lower() not in {
            "",
            "http",
            "https",
        }:
            raise ValueError("A part link needs a relative, HTTP or HTTPS destination")
        link = element(root, "a", href=href)
        label(
            link,
            22,
            bottom + 86 + i * 22,
            f"{direction}: {title}",
            fill="#245476",
            text_decoration="underline",
        )
    round_svg_positions(root, coordinate_decimals)
    return ET.tostring(root, encoding="unicode") + "\n"


def _subtitle(kind, means, annual):
    if kind == "stacked_bar":
        return "Bars show annual values. Segments add to the bar total."
    if kind == "grouped_bar":
        return "Bars show annual values side by side. The bars do not add."
    if not annual:
        return "Thick lines show the 5 year trailing mean."
    if not means:
        return "Markers and thin lines show annual values."
    return (
        "Markers and thin lines show annual values. "
        "Thick, lighter lines show the 5 year trailing mean."
    )


_SPLIT_PARTS = ("yearly", "5 year trailing mean")


def _split_legend(root, index, entries, positions, color, dash):
    """Two legend entries for series ``index``: its yearly line, then its mean."""
    for part in range(2):
        number = 2 * index + part
        x, y = positions[number]
        name = entries[number]
        key = element(root, "g", data_legend=number)
        element(
            key, "rect", x=x - 6, y=y - 18, height=27, width=55 + 9 * len(name),
            fill="white",
        )
        if part == 0:
            element(
                key, "line", x1=x, y1=y - 5, x2=x + 32, y2=y - 5, stroke=color,
                stroke_width=2, **dash,
            )
            element(
                key, "circle", cx=x + 16, cy=y - 5, r=5, stroke=color, stroke_width=2,
                fill=color,
            )
        else:
            element(
                key, "line", x1=x, y1=y - 5, x2=x + 32, y2=y - 5, stroke=tint(color),
                stroke_width=4.5, stroke_linecap="round", **dash,
            )
        label(key, x + 38, y, name)


def _path_d(cells, key, years, xpos, ypos, decimals):
    points = []
    connected = False
    for yr in years:
        value = cells[yr][key]
        if value is None:
            connected = False
            continue
        vertex = f"{xpos(yr):.{decimals}f},{ypos(value):.{decimals}f}"
        points.append("L" + vertex if connected else "M" + vertex + "l0,0")
        connected = True
    return " ".join(points)


def _split_lines(
    root, figure, series, labels, styles, years, partial, xpos, ypos, decimals
):
    """One group per line type. Means are drawn first so the yearly points sit on top;
    data-series numbers follow the legend (yearly 2i, mean 2i + 1), not drawing order."""
    for part in ("trend", "annual"):
        for index, (cells, name, (color, dash)) in enumerate(
            zip(series, labels, styles)
        ):
            number = 2 * index + (part == "trend")
            entry = f"{name}, {_SPLIT_PARTS[part == 'trend']}"
            group = element(root, "g", data_series=number, data_label=entry)
            key = "moving_average" if part == "trend" else "value"
            d = _path_d(cells, key, years, xpos, ypos, decimals)
            if d:
                element(
                    group, "path", d=d, fill="none",
                    stroke=tint(color) if part == "trend" else color,
                    stroke_width=4.5 if part == "trend" else 2,
                    stroke_linecap="round", **{"class": part}, **dash,
                )
            for yr in years:
                row = cells[yr]
                _zero_denominator(figure["figure_number"], yr, row)
                if part == "trend":
                    _mean_target(group, name, yr, row["moving_average"], xpos, ypos)
                    continue
                if row["value"] is None:
                    continue
                point = element(
                    group, "circle", cx=xpos(yr), cy=ypos(row["value"]), r=5,
                    stroke=color, stroke_width=2,
                    fill="white" if yr in partial else color, data_year=yr,
                )
                when = format_number(yr, grouped=False) + (
                    " (partial)" if yr in partial else ""
                )
                element(point, "title").text = (
                    f"{name}, {when}. Annual value {format_number(row['value'])}."
                )


def _mean_target(group, name, year, mean, xpos, ypos):
    """An invisible hover target on a trend-only line; it draws nothing."""
    if mean is None:
        return
    target = element(
        group,
        "circle",
        cx=xpos(year),
        cy=ypos(mean),
        r=6,
        fill="white",
        fill_opacity=0,
        data_year=year,
    )
    element(target, "title").text = (
        f"{name}, {format_number(year, grouped=False)}. "
        f"Five year mean {format_number(mean)}."
    )


def _bar_totals(figure, series, years):
    """Stacked totals per year; a year with any blank segment has no bar."""
    if figure.get("kind") != "stacked_bar":
        return None
    totals = {}
    for yr in years:
        values = [cells[yr]["value"] for cells in series]
        totals[yr] = None if None in values else sum(values)
    return totals


def _share(value, total):
    if not total:
        return None
    return f"{Decimal(str(value)) * 100 / Decimal(str(total)):.1f}"


def _draw_bars(
    root, figure, series, labels, colors, years, partial, xpos, ypos, slot, decimals
):
    totals = _bar_totals(figure, series, years)
    stacked = totals is not None
    count = len(series)
    width = slot * (0.7 if stacked else 0.8)
    sub_width = width / count
    base = dict.fromkeys(years, 0)

    def fixed(number):
        return f"{number:.{decimals}f}"

    for index, (cells, name, color) in enumerate(zip(series, labels, colors)):
        group = element(root, "g", data_series=index, data_label=name)
        for yr in years:
            row = cells[yr]
            _zero_denominator(figure["figure_number"], yr, row)
            value = row["value"]
            if value is None or (stacked and totals[yr] is None):
                continue
            low = base[yr] if stacked else 0
            high = low + value
            if stacked:
                base[yr] = high
                x, w = xpos(yr) - width / 2, width
            else:
                # A small gap keeps neighbouring bars of one year apart.
                x = xpos(yr) - width / 2 + index * sub_width + sub_width * 0.05
                w = sub_width * 0.9
            y0, y1 = round(ypos(low), decimals), round(ypos(high), decimals)
            hollow = yr in partial
            rect = element(
                group,
                "rect",
                x=fixed(x),
                y=fixed(y1),
                width=fixed(w),
                height=fixed(y0 - y1),
                fill="white" if hollow else color,
                stroke=color if hollow else "white",
                stroke_width=2 if hollow else 1,
                data_year=yr,
            )
            when = format_number(yr, grouped=False) + (" (partial)" if hollow else "")
            reading = f"{name}, {when}. Value {format_number(value)}"
            if stacked:
                share = _share(value, totals[yr])
                reading += f" of bar total {format_number(totals[yr])}" + (
                    f" ({share}%)." if share is not None else "."
                )
            else:
                reading += "."
            element(rect, "title").text = reading


def _is_float_nan(value):
    return isinstance(value, float) and math.isnan(value)


def _zero_denominator(figure_number, year, row):
    raw = row.get("denominator")
    if raw is None or _is_float_nan(raw) or (isinstance(raw, str) and raw == ""):
        return False
    message = (
        f"Figure {figure_number}, {year}: expected a finite, nonnegative denominator"
    )
    try:
        denominator = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(message) from exc
    if not denominator.is_finite() or denominator < 0:
        raise ValueError(message)
    if denominator.is_zero():
        value = row["value"]
        if value is not None and not _is_float_nan(value) and value != "":
            raise ValueError(
                f"Figure {figure_number}, {year}: zero denominator requires a blank value"
            )
        return True
    return False


def _annual_display(figure, year, row):
    if _zero_denominator(figure["figure_number"], year, row):
        return figure.get("empty_denominator_label")
    return None if row["value"] is None else format_number(row["value"])


# The line page without trailing means drops the mean column and its readout.
_MEAN_HEAD = '<th scope="col">5 year mean</th>'
_MEAN_CELL = (
    "    row.insertCell().textContent = meanText ?? 'No complete five year window';\n"
)


def _bar_page(figure, svg, groups, xlabel):
    """Offline year readout for a bar figure: segment values, shares and totals."""
    series = [groups[key] for key in figure["groups"]]
    years = sorted(series[0])
    totals = _bar_totals(figure, series, years)
    data = {
        "series": [
            [
                [
                    year,
                    cells[year]["value"],
                    cells[year]["partial"],
                    _annual_display(figure, year, cells[year]),
                    (
                        _share(cells[year]["value"], totals[year])
                        if totals is not None and totals[year] is not None
                        else None
                    ),
                ]
                for year in years
            ]
            for cells in series
        ],
        "totals": (
            None
            if totals is None
            else [None if t is None else format_number(t) for t in totals.values()]
        ),
    }
    if totals is not None:
        data["total_label"] = "Bar total"
    options = "".join(
        f'<option value="{year}">{format_number(year, grouped=False)}'
        f'{" (partial)" if series[0][year]["partial"] else ""}</option>'
        for year in years
    )
    unit = (
        json.dumps(figure["ylabel"])[1:-1]
        .replace("'", "\\u0027")
        .replace("<", "\\u003c")
    )
    head = '<th scope="col">Annual value</th>'
    if totals is not None:
        head += '<th scope="col">Share of bar total (%)</th>'
    substitutions = {
        "TITLE": escape(figure["title"]),
        "SVG": svg.rstrip(),
        "OPTIONS": options,
        "XLABEL": escape(xlabel),
        "UNIT": unit,
        "HEAD": head,
        "DATA": json.dumps(data, separators=(",", ":"), allow_nan=False).replace(
            "<", "\\u003c"
        ),
    }
    template = Path(__file__).with_name("bars.html").read_text(encoding="utf-8")
    return re.sub(r"{{([A-Z]+)}}", lambda m: substitutions[m[1]], template)


def interactive(figure, svg, groups, *, xlabel):
    """Embed the same points and static chart in an offline year selector."""
    _validate_figure_labels(figure, xlabel)
    if figure.get("kind", "line") != "line":
        return _bar_page(figure, svg, groups, xlabel)
    data = [
        [
            (
                year,
                row["value"],
                row["moving_average"],
                row["partial"],
                row["availability"],
                _annual_display(figure, year, row),
                (
                    format_number(row["moving_average"])
                    if row["moving_average"] is not None
                    else None
                ),
            )
            for year, row in sorted(groups[key].items())
        ]
        for key in figure["groups"]
    ]
    split = figure.get("legend") == "split"
    if split:
        # One readout row per line type, in data-series order: the yearly row shows
        # the annual value, the mean row the 5 year trailing mean.
        data = [
            [
                (*row[:5], row[5] if part == 0 else row[6] or _NO_MEAN, None)
                for row in rows
            ]
            for rows in data
            for part in (0, 1)
        ]
    options = "".join(
        f'<option value="{year}">{format_number(year, grouped=False)}'
        f'{" (partial)" if partial else ""}</option>'
        for year, _, _, partial, *_ in data[0]
    )
    # A substitution pass keeps braces in source text literal. UNIT is inside a
    # single-quoted JavaScript string; the other text substitutions are HTML.
    unit = (
        json.dumps(figure["ylabel"])[1:-1]
        .replace("'", "\\u0027")
        .replace("<", "\\u003c")
    )
    substitutions = {
        "TITLE": escape(figure["title"]),
        "SVG": svg.rstrip(),
        "OPTIONS": options,
        "XLABEL": escape(xlabel),
        "UNIT": unit,
        "DATA": json.dumps(data, separators=(",", ":"), allow_nan=False).replace(
            "<", "\\u003c"
        ),
    }
    template = Path(__file__).with_name("chart.html").read_text(encoding="utf-8")
    if not figure.get("means", True) or split:
        if template.count(_MEAN_HEAD) != 1 or template.count(_MEAN_CELL) != 1:
            raise ValueError("chart.html no longer carries one mean column")
        template = template.replace(_MEAN_HEAD, "").replace(_MEAN_CELL, "")
    if split:
        for old, new in _SPLIT_PAGE:
            if template.count(old) != 1:
                raise ValueError(f"chart.html no longer carries {old!r} once")
            template = template.replace(old, new)
    return re.sub(r"{{([A-Z]+)}}", lambda m: substitutions[m[1]], template)


_NO_MEAN = "No complete five year window"
# A split page labels its one value column plainly and pairs each legend entry with
# the group of the same data-series number, since means are drawn first.
_SPLIT_PAGE = (
    ('<th scope="col">Annual value</th>', '<th scope="col">Value</th>'),
    (
        "const groups = [...chart.querySelectorAll('[data-series]')];",
        "const groups = [...chart.querySelectorAll('[data-series]')]"
        ".sort((a, b) => a.dataset.series - b.dataset.series);",
    ),
)


def _artifact(output, name):
    path = (output / name).resolve()
    if path.parent != output.resolve():
        raise ValueError(
            f"Chart artifact must be a file in the output directory: {name}"
        )
    return path


def write_manifest(output, figures):
    """Write a chart-standard JSON manifest referencing the adjacent artifacts."""
    _artifact(Path(output), "figures.json").write_text(
        json.dumps(figures, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _read_groups(rows, figure_numbers):
    groups = defaultdict(dict)
    peaks = defaultdict(Decimal)
    for source in rows:
        row = dict(source)
        key, year = row["group"], int(str(row["year"]))
        _zero_denominator(figure_numbers.get(key, key), year, row)
        if not 1 <= year <= 9999:
            raise ValueError(f"Invalid calendar year at {key}, {year}")
        if year in groups[key]:
            raise ValueError(f"Duplicate annual observation at {key}, {year}")
        partial = row.get("partial", 0)
        if partial not in (0, 1, "0", "1"):
            raise ValueError(f"Invalid partial year information at {key}, {year}")
        row["partial"] = partial in (1, "1")
        availability = row.setdefault("availability", "verified")
        if availability not in {"verified", "unavailable"}:
            raise ValueError(f"Unknown availability at {key}, {year}")
        for column in ("value", "moving_average"):
            raw = row[column]
            value = None if raw is None or raw == "" else float(raw)
            if isinstance(raw, float) and math.isnan(raw):
                value = None
            if value is not None:
                if (
                    not math.isfinite(value)
                    or value < 0
                    or availability == "unavailable"
                ):
                    raise ValueError(f"Invalid {column} at {key}, {year}")
                if row["partial"] and column == "moving_average":
                    raise ValueError(
                        f"Partial year has a moving average at {key}, {year}"
                    )
                # Retain the decimal boundary the checker reads from the CSV.
                peaks[key] = max(peaks[key], Decimal(str(raw)))
            row[column] = value
        groups[key][year] = row
    return groups, peaks


def _verify_trends(groups, selected):
    rows = (row for key in selected for row in groups[key].values())
    for row in with_trends(rows).itertuples(index=False):
        supplied = groups[row.group][row.year]["moving_average"]
        if supplied is None and math.isnan(row.moving_average):
            continue
        if supplied is None or not math.isclose(
            supplied, row.moving_average, rel_tol=1e-12
        ):
            raise ValueError(f"Inconsistent moving_average at {row.group}, {row.year}")


def _calendar(figure, groups):
    """Represent omitted years as unavailable cells for both output formats."""
    selected = {key: groups[key] for key in figure["groups"]}
    years = set().union(*(cells.keys() for cells in selected.values()))
    partial = {
        year
        for cells in selected.values()
        for year, row in cells.items()
        if row["partial"]
    }
    if partial and partial != {max(years)}:
        raise ValueError("Only the final calendar year may be partial")
    blank = {"value": None, "moving_average": None, "availability": "unavailable"}
    result = {}
    for key, cells in selected.items():
        result[key] = {
            year: cells.get(year, dict(blank, partial=year in partial))
            for year in range(min(years), max(years) + 1)
        }
        if any(cells[yr]["partial"] != (yr in partial) for yr in cells):
            raise ValueError("Overlaid series must agree on the partial year")
    return result


def _means_left_out(fig, cells):
    """Count trailing means a blank year removes from windows inside the calendar."""
    left = 0
    for key in fig["groups"]:
        series = cells[key]
        years = sorted(series)
        for year in years:
            if year - 4 < years[0] or series[year]["partial"]:
                continue
            window = [series[y]["value"] for y in range(year - 4, year + 1)]
            blank = None in window
            if blank != (series[year]["moving_average"] is None):
                raise ValueError(f"Inconsistent trailing mean at {key}, {year}")
            left += blank
    return left


def _describe_coverage(fig, cells, labels):
    """Name selected blank observations and distinguish known empty populations."""
    blank_cells = []
    missing = empty = 0
    for key, label in zip(fig["groups"], labels):
        for year, row in cells[key].items():
            if row["value"] is None:
                blank_cells.append(f"{format_number(year, grouped=False)} {label}")
                if _zero_denominator(fig["figure_number"], year, row):
                    empty += 1
                elif row["availability"] == "unavailable":
                    missing += 1
    fig["blank_cells"] = blank_cells
    fig.pop("coverage_note", None)
    fig.pop("unavailable_cells", None)
    fig.pop("empty_denominator_cells", None)
    fig.pop("means_left_out", None)
    if not fig.get("annual", True):
        # A trend-only figure draws no annual value; its note counts the means.
        if empty:
            fig["empty_denominator_cells"] = empty
        if missing:
            fig["unavailable_cells"] = missing
        left = _means_left_out(fig, cells)
        if left:
            fig["means_left_out"] = left
            one = left == 1
            clauses = [
                f"{format_number(left)} five year {'mean is' if one else 'means are'} "
                f"left out because a year in {'its' if one else 'their'} window is blank."
            ]
            if "interactive" in fig:
                clauses.append(
                    "The interactive year table identifies the affected series."
                )
            fig["coverage_note"] = " ".join(clauses)
        fig["caption"] = _caption(fig)
        return
    if missing or empty:
        clauses = []
        if empty:
            fig["empty_denominator_cells"] = empty
            noun = "value" if empty == 1 else "values"
            clauses.append(
                f"A zero denominator leaves {format_number(empty)} annual {noun} blank."
            )
        if missing:
            fig["unavailable_cells"] = missing
            noun = "observation" if missing == 1 else "observations"
            clauses.append(
                f"Source records are unavailable for {format_number(missing)} "
                f"annual series {noun}."
            )
        clauses.append(
            "The chart omits those points and any mean requiring them."
            if fig.get("means", True)
            else "The chart omits those points."
        )
        if "interactive" in fig:
            clauses.append("The interactive year table identifies the affected series.")
        fig["coverage_note"] = " ".join(clauses)
    fig["caption"] = _caption(fig)


def _appendix_svg(fig, cells, groups, xlabel, partial_label, coordinate_decimals):
    rows = []
    labels = []
    identities = set()
    for key, label in zip(fig["groups"], fig["labels"]):
        source = groups[key].values()
        if any(row.get("band") not in BANDS for row in source):
            raise ValueError(
                f"Appendix series {key} requires a standard depth band on every row"
            )
        bands = {row["band"] for row in source}
        if len(bands) != 1:
            raise ValueError(f"Appendix series {key} must identify one depth band")
        (band,) = bands
        if (band, label) in identities:
            raise ValueError(
                f"Duplicate appendix depth band and label: {band}, {label}"
            )
        identities.add((band, label))
        labels.append(f"{label} ({band})")
        rows.extend(
            dict(row, year=year, group=label, band=band, partial_year=row["partial"])
            for year, row in cells[key].items()
        )
    if {band for band, _ in identities} != set(BANDS):
        raise ValueError("An appendix requires all four standard depth bands")
    _describe_coverage(fig, cells, labels)
    axis = fig["y_scale"]
    step = Decimal(str(axis["step"]))
    ticks = [float(i * step) for i in range(round(axis["max"] / axis["step"]) + 1)]
    return render_depth_panels(
        rows,
        title=fig["title"],
        ylabel=fig["ylabel"],
        xlabel=xlabel,
        note=fig["caption"],
        y_scale=ticks,
        partial_label=partial_label,
        coordinate_decimals=coordinate_decimals,
        **({"hover": _appendix_reading} if fig.get("hover") else {}),
    )


def _hover_number(value):
    # Hover readings show three decimals at most; counts stay whole.
    return format_number(value if float(value).is_integer() else round(value, 3))


def _appendix_reading(name, band, year, value, mean, partial):
    """The hover text of one appendix marker (opt in with fig["hover"])."""
    when = format_number(year, grouped=False) + (" (partial)" if partial else "")
    result = "unavailable" if mean is None else _hover_number(mean)
    return (
        f"{name} ({band}), {when}. Annual value {_hover_number(value)}. "
        f"Five year mean {result}."
    )


def _drawn_peaks(figures, groups):
    """Peaks of figures that do not draw every annual value and mean of each group."""
    result = {}
    for fig in figures:
        kind = fig.get("kind", "line")
        if kind == "line" and fig.get("means", True) and fig.get("annual", True):
            continue
        cells = [groups[key] for key in fig["groups"]]
        if kind == "stacked_bar":
            years = set().union(*cells)
            stacks = []
            for year in years:
                values = [c[year]["value"] if year in c else None for c in cells]
                if None not in values:
                    stacks.append(sum(Decimal(str(v)) for v in values))
            result[fig["figure_number"]] = max(stacks, default=Decimal(0))
            continue
        column = "value" if fig.get("annual", True) else "moving_average"
        result[fig["figure_number"]] = max(
            (
                Decimal(str(row[column]))
                for c in cells
                for row in c.values()
                if row[column] is not None
            ),
            default=Decimal(0),
        )
    return result


def write_figures(
    output,
    figures,
    rows=None,
    *,
    xlabel,
    dashed_groups=(),
    partial_label="partial",
    previous=None,
    next_part=None,
    coordinate_decimals=2,
    scale_notes="peers",
):
    """Write each SVG/page pair and their manifest from one annual table.

    Pass row mappings to write their CSV, or omit rows to read the existing CSV
    declared by the figures. Each part link is a (title, href) pair. The static
    depth appendix rejects part links, window definitions and dash overrides.
    ``scale_notes`` selects the caption scale sentence (see ``assign_scales``).
    """
    output = Path(output)
    validate_coordinate_decimals(coordinate_decimals)
    figures = [dict(fig) for fig in figures]
    csv_names = {fig["csv"] for fig in figures}
    if len(csv_names) != 1:
        raise ValueError("A figure set requires one annual CSV")
    csv_path = _artifact(output, csv_names.pop())
    paths = []
    for fig in figures:
        _validate_figure_labels(fig, fig.get("xlabel", xlabel))
        paths.append(_artifact(output, fig["svg"]))
        if fig.get("layout") == "4x1_shared_x":
            if (
                fig.get("role") != "appendix"
                or fig.get("panel_by") != "depth_band"
                or "interactive" in fig
            ):
                raise ValueError(
                    "Depth panels require a static depth-band appendix figure"
                )
        else:
            paths.append(_artifact(output, fig["interactive"]))
    if (
        len(set([*paths, csv_path, _artifact(output, "figures.json")]))
        != len(paths) + 2
    ):
        raise ValueError("Chart output names must be distinct")
    figure_numbers = {
        key: fig["figure_number"] for fig in figures for key in fig["groups"]
    }
    if rows is None:
        with csv_path.open(encoding="utf-8", newline="") as stream:
            groups, peaks = _read_groups(csv.DictReader(stream), figure_numbers)
    else:
        rows = list(rows)
        groups, peaks = _read_groups(rows, figure_numbers)
    expected = {key for fig in figures for key in fig["groups"]}
    if missing := expected.difference(groups):
        raise ValueError(f"Missing annual chart series: {sorted(missing)}")
    _verify_trends(groups, expected)
    assign_scales(figures, peaks, _drawn_peaks(figures, groups), notes=scale_notes)
    dashed_groups = set(dashed_groups)
    artifacts = {}
    for fig in figures:
        cells = _calendar(fig, groups)
        if not fig.get("annual", True):
            # A partial year carries no mean, so a trend-only axis stops before it.
            for series in cells.values():
                last = max(series)
                if series[last]["partial"]:
                    del series[last]
        axis_label = fig.get("xlabel", xlabel)
        if fig.get("layout") == "4x1_shared_x":
            if dashed_groups.intersection(fig["groups"]) or "windows" in fig:
                raise ValueError(
                    "Depth appendices do not support dashed_groups or windows"
                )
            if previous is not None or next_part is not None:
                raise ValueError("Depth appendices do not support part links")
            artifacts[fig["svg"]] = _appendix_svg(
                fig, cells, groups, axis_label, partial_label, coordinate_decimals
            )
            continue
        _describe_coverage(fig, cells, fig["labels"])
        svg = render(
            fig,
            cells,
            xlabel=axis_label,
            dashed_groups=dashed_groups,
            partial_label=partial_label,
            previous=previous,
            next_part=next_part,
            coordinate_decimals=coordinate_decimals,
        )
        artifacts[fig["svg"]] = svg
        artifacts[fig["interactive"]] = interactive(fig, svg, cells, xlabel=axis_label)
    output.mkdir(parents=True, exist_ok=True)
    if rows is not None:
        fields = dict.fromkeys(key for row in rows for key in row)
        with csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                record = {
                    key: None if _is_float_nan(value) else value
                    for key, value in row.items()
                }
                cell = groups[row["group"]][int(row["year"])]
                if "partial" in fields:
                    record["partial"] = int(cell["partial"])
                if "availability" in fields:
                    record["availability"] = cell["availability"]
                for col in ("value", "moving_average"):
                    if cell[col] is None:
                        record[col] = None
                writer.writerow(record)
    for name, content in artifacts.items():
        _artifact(output, name).write_text(content, encoding="utf-8", newline="\n")
    write_manifest(output, figures)
