"""Small SVG/HTML builders for the intervention study's r8 figures."""

import csv
from pathlib import Path
from xml.etree import ElementTree as ET


def rows(source: Path, filename: str):
    with (source / filename).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def node(parent, tag, attrs=None, text=None):
    element = ET.SubElement(parent, tag, {k: str(v) for k, v in (attrs or {}).items()})
    if text is not None:
        element.text = str(text)
    return element


def label(parent, x, y, text, **attrs):
    return node(parent, "text", {"x": x, "y": y, **attrs}, text)


TOP = 46  # viewBox top: the band above it held a drawn title; the title now sits below the chart (one line)


def figure(number, title, description, kind, width, height):
    name = f"c6-{number}"
    fig = ET.Element("figure", {"class": "fg c6-chart", "id": f"figure-{number}"})
    # Horizontal scrolling keeps small category labels legible on narrow screens.
    frame = node(fig, "div", {"style": "overflow-x:auto"})
    svg = node(frame, "svg", {
        "xmlns": "http://www.w3.org/2000/svg", "class": "ix", "data-kind": kind,
        "viewBox": f"0 {TOP} {width} {height - TOP}", "role": "group",
        "aria-labelledby": f"{name}-title", "aria-describedby": f"{name}-desc",
        "style": "display:block;width:100%;min-width:700px;height:auto;background:white",
        "font-family": "'DejaVu Sans','Segoe UI',Arial,sans-serif",
        "font-size": 13, "fill": "#1f2933",
    })
    headline = f"Figure {number}. {title}"
    node(svg, "title", {"id": f"{name}-title"}, headline)
    node(svg, "desc", {"id": f"{name}-desc"}, description)
    return fig, svg


def key(svg, band, name, x, y, fill):
    legend = node(svg, "g", {"class": "lg", "data-band": band, "data-name": name})
    node(legend, "rect", {"x": x, "y": y-6, "width": 17, "height": 12, "fill": fill})
    label(legend, x+24, y+4, name)
    return legend


def group(parent, band):
    return node(parent, "g", {"class": "sr", "data-band": band})


def footnotes(fig, *strings, hint):
    """One-line title below the chart, then every note as a numbered footnote, the interaction hint last (class
    ix-hint: the shared script shows it once the chart is armed, so with scripts off it stays hidden)."""
    caption = node(fig, "figcaption")
    node(caption, "p", {"class": "fig-title"}, fig.find("./div/svg/title").text)
    notes = node(fig, "ol", {"class": "fn"})
    for note in strings:
        node(notes, "li", {}, note)
    node(notes, "li", {"class": "ix-hint"}, hint)
    return caption


def span(text):
    """'2005-2026' -> '2005 to 2026'."""
    a, b = text.split("-")
    return f"{a} to {b}"


def tip(element, text):
    return node(element, "title", {}, text)
