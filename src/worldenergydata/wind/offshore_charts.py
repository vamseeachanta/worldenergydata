"""Offshore wind cost series and policy timeline, with two phone-width SVG charts.

The inputs are two small CSV files in ``data/modules/wind``; their sources are
listed in ``docs/data/offshore_wind_charts.md``. Only the standard library is
used, and nothing is fetched.

    python -m worldenergydata.wind.offshore_charts DATA_DIR OUT_DIR

For each chart OUT_DIR receives a standalone SVG with fixed light colours and an
``.svg.html`` snippet without colours, for a page that styles the CSS classes.
Both charts read in black and white: meaning is carried by shape, not by colour.
"""

import csv
import re
import sys
from dataclasses import dataclass
from html import escape
from pathlib import Path

COST_FILE = "irena_offshore_installed_cost_2010_2024.csv"
EVENTS_FILE = "offshore_wind_policy_events.csv"
EFFECTS = ("helps", "hurts", "mixed")
DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?")
WIDTH = 480
LIGHT = (
    ".c-bg{fill:#ffffff}.c-ink{fill:#111418}.c-mut{fill:#4a5560}"
    ".c-grid{stroke:#e3e8ed;stroke-width:1}.c-base{stroke:#111418;stroke-width:2}"
    ".c-flow{stroke:#4a5560;stroke-width:2}.b-navy{fill:#173f56}"
    ".b-hatch{fill:#ffffff;stroke:#173f56;stroke-width:1.6}"
)


@dataclass(frozen=True)
class PolicyEvent:
    """One dated event; the figure fields are empty unless it is in the chart."""

    date: str
    region: str
    type: str
    effect: str
    event: str
    source_urls: tuple[str, ...]
    figure_order: int
    figure_date: str
    figure_headline: str
    figure_detail: str


def load_costs(path: Path) -> list[tuple[int, int]]:
    """Return (year, 2024 USD per kW) pairs; years must be unbroken."""
    with open(path, newline="", encoding="utf-8") as handle:
        rows = [
            (int(r["year"]), int(r["usd_per_kw_2024"])) for r in csv.DictReader(handle)
        ]
    if not rows or [y for y, _ in rows] != list(range(rows[0][0], rows[-1][0] + 1)):
        raise ValueError("Cost series must hold one row per year without gaps")
    if any(value <= 0 for _, value in rows):
        raise ValueError("Costs must be positive")
    return rows


def load_events(path: Path) -> list[PolicyEvent]:
    """Return events in date order; every event needs a date and an HTTPS source."""
    events = []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            urls = tuple(row.pop("source_urls").split())
            order = int(row.pop("figure_order") or 0)
            item = PolicyEvent(source_urls=urls, figure_order=order, **row)
            if not DATE.fullmatch(item.date):
                raise ValueError(f"Bad date: {item.date}")
            if item.effect not in EFFECTS:
                raise ValueError(f"Bad effect: {item.effect}")
            if not urls or not all(u.startswith("https://") for u in urls):
                raise ValueError(f"Event without an HTTPS source: {item.event}")
            events.append(item)
    if [e.date for e in events] != sorted(e.date for e in events):
        raise ValueError("Events must be in date order")
    return events


def _text(
    x: float,
    y: float,
    s: str,
    size: float = 15,
    cls: str = "c-ink",
    bold: bool = False,
    anchor: str = "start",
) -> str:
    weight = ' font-weight="700"' if bold else ""
    anch = f' text-anchor="{anchor}"' if anchor != "start" else ""
    return (
        f'<text class="{cls}" x="{x:g}" y="{y:g}" font-size="{size:g}"{weight}{anch}>'
        f"{escape(s, quote=False)}</text>"
    )


def _svg(
    key: str, height: int, title: str, desc: str, body: list[str], standalone: bool
) -> str:
    size = (
        f' width="{WIDTH * 2.5:g}" height="{height * 2.5:g}"'
        if standalone
        else ' class="info"'
    )
    style = f"<style>{LIGHT}</style>\n" if standalone else ""
    return (
        f'<svg{size} viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-labelledby="{key}-t {key}-d" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">\n'
        f'<title id="{key}-t">{escape(title, quote=False)}</title>\n'
        f'<desc id="{key}-d">{escape(desc, quote=False)}</desc>\n{style}'
        f'<rect class="c-bg" width="{WIDTH}" height="{height}"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def cost_chart(rows: list[tuple[int, int]], standalone: bool = False) -> str:
    """Line chart of the world average installed cost, from a zero baseline."""
    left, right, top, bottom, ymax = 60, 452, 84, 344, 7000
    if not rows or rows[0][0] == rows[-1][0]:
        raise ValueError("Cost chart requires at least two distinct years")
    first, last = rows[0], rows[-1]

    def xy(year: int, value: int) -> tuple[float, float]:
        return (
            round(left + (year - first[0]) / (last[0] - first[0]) * (right - left), 1),
            round(bottom - value / ymax * (bottom - top), 1),
        )

    fall = 100 * (1 - last[1] / first[1])
    desc = (
        "Line chart, 2024 US dollars per kW by year of commissioning: "
        + "; ".join(f"{y} {v:,}" for y, v in rows)
        + f". The cost fell {fall:.0f}% from {first[0]} to {last[0]}."
    )
    title = "World average cost to build offshore wind"
    out = [
        _text(16, 30, title, 21, bold=True),
        _text(
            16, 54, "USD per kW in 2024 money, by year of commissioning", 15, "c-mut"
        ),
    ]
    for tick in range(0, ymax + 1, 1000):
        y = xy(first[0], tick)[1]
        cls = "c-base" if tick == 0 else "c-grid"
        out.append(f'<line class="{cls}" x1="{left}" x2="{right}" y1="{y}" y2="{y}"/>')
        out.append(_text(left - 10, y + 5, f"{tick:,}", 14, "c-mut", anchor="end"))
    for year, _ in rows[::2]:
        x = xy(year, 0)[0]
        out.append(_text(x, bottom + 22, str(year), 14, "c-mut", anchor="middle"))
    points = " ".join(f"{x},{y}" for x, y in (xy(*r) for r in rows))
    out.append(f'<polyline class="c-base" fill="none" points="{points}"/>')
    for year, value in rows:
        x, y = xy(year, value)
        out.append(
            f'<g class="pt"><title>{year}: USD {value:,} per kW</title>'
            f'<circle class="b-navy" cx="{x}" cy="{y}" r="4.5"/></g>'
        )
    # Label the ends and the turning points; the rest are in the titles and text.
    peaks = {max(rows, key=lambda r: r[1])[0], 2015, 2022}
    for year, value in rows:
        if year in peaks or year in (first[0], 2016, 2021, last[0]):
            x, y = xy(year, value)
            dy = -12 if year in peaks else 24
            # The first label starts at its point, clear of the axis numbers.
            anchor = "start" if year == first[0] else "middle"
            out.append(_text(x, y + dy, f"{value:,}", 15, bold=True, anchor=anchor))
    note = f"Down {fall:.0f}% from {first[0]} to {last[0]}. Source: IRENA."
    out.append(_text(16, 394, note, 15, "c-mut"))
    return _svg("cost", 410, title, desc, out, standalone)


def _marker(effect: str, x: float, y: float) -> str:
    """Solid triangle up for helps, open triangle down for hurts."""
    if effect == "helps":
        return f'<path class="b-navy" d="M{x:g},{y - 10:g} l10,18 h-20 z"/>'
    return f'<path class="b-hatch" d="M{x:g},{y + 10:g} l10,-18 h-20 z"/>'


def policy_chart(events: list[PolicyEvent], standalone: bool = False) -> str:
    """Vertical timeline of the events with a figure order, evenly spaced."""
    chosen = sorted((e for e in events if e.figure_order), key=lambda e: e.figure_order)
    if not chosen or any(e.effect == "mixed" for e in chosen):
        raise ValueError("Charted events must help or hurt")
    title = "How policy moved offshore wind"
    top, step, x = 122, 52, 112
    height = top + step * len(chosen)
    desc = "Timeline, not to scale. " + " ".join(
        f"{e.figure_date}, {e.effect} projects: {e.figure_headline}." for e in chosen
    )
    out = [
        _text(16, 30, title, 21, bold=True),
        _text(16, 54, "The biggest events in the US and the UK", 15, "c-mut"),
        _marker("helps", 26, 80),
        _text(44, 85, "helped projects"),
        _marker("hurts", 194, 80),
        _text(212, 85, "held projects back"),
        f'<line class="c-flow" x1="{x}" x2="{x}" y1="{top}" y2="{height - step}"/>',
    ]
    for i, e in enumerate(chosen):
        y = top + i * step
        tip = escape(f"{e.figure_date}: {e.event}", quote=False)
        out += [
            f'<g class="pt"><title>{tip}</title>',
            _text(16, y + 5, e.figure_date, 15, bold=True),
            _marker(e.effect, x, y),
            _text(134, y + 3, e.figure_headline, 17, bold=True),
            _text(134, y + 22, e.figure_detail, 15, "c-mut"),
            "</g>",
        ]
    return _svg("pol", height, title, desc, out, standalone)


def main(data_dir: str, out_dir: str) -> None:
    """Write both charts, each as a standalone SVG and as a page snippet."""
    data, out = Path(data_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    costs = load_costs(data / COST_FILE)
    events = load_events(data / EVENTS_FILE)
    charts = {
        "offshore-wind-cost-2010-2024": (cost_chart(costs, True), cost_chart(costs)),
        "offshore-wind-policy-timeline": (
            policy_chart(events, True),
            policy_chart(events),
        ),
    }
    for name, (standalone, snippet) in charts.items():
        (out / f"{name}.svg").write_text(standalone, encoding="utf-8")
        (out / f"{name}.svg.html").write_text(snippet, encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
