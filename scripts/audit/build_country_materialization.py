"""Render the international country materialization matrix (#918).

The JSON record ``docs/data-sources/country-materialization.json`` is the
source; the HTML page beside it is generated from it. The script reads only
those two files: it imports no country clients, runs no scheduler jobs and
makes no network requests.

Usage, from the repository root::

    python scripts/audit/build_country_materialization.py          # write HTML
    python scripts/audit/build_country_materialization.py --check  # exit 1 if stale
"""

from __future__ import annotations

import argparse
import json
import sys
from html import escape
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
JSON_PATH = Path("docs/data-sources/country-materialization.json")
HTML_PATH = Path("docs/data-sources/country-materialization.html")
ISSUE_URL = "https://github.com/vamseeachanta/worldenergydata/issues/"

_CSS = """
:root{--bg:#fff;--fg:#1d2430;--muted:#5b6575;--line:#d9dee6;
--est:#dcf0df;--estfg:#155927;--par:#fff0cc;--parfg:#684500;
--no:#f6dcdc;--nofg:#7a1f1f;--ne:#e8ebf0;--nefg:#3c4656}
@media (prefers-color-scheme:dark){:root{--bg:#151a21;--fg:#e6e9ee;--muted:#a3acb9;
--line:#333b47;--est:#163a20;--estfg:#bfe8c8;--par:#3d3212;--parfg:#f3dc9c;
--no:#43201f;--nofg:#f2c2c2;--ne:#2a313b;--nefg:#cfd5de}}
body{margin:0;padding:16px;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1200px;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 .25rem}p.meta{color:var(--muted);margin:0 0 1rem}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:900px}
th,td{border:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left}
th{font-size:.85rem}td{font-size:.82rem}
.s{display:inline-block;padding:1px 6px;border-radius:4px;font-weight:600;font-size:.75rem}
.established{background:var(--est);color:var(--estfg)}
.partial{background:var(--par);color:var(--parfg)}
.not_established{background:var(--no);color:var(--nofg)}
.NOT_EVALUATED{background:var(--ne);color:var(--nefg)}
.b{color:var(--muted);font-size:.72rem;display:block}
caption{caption-side:bottom;text-align:left;color:var(--muted);padding-top:6px;font-size:.85rem}
dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px}dt{font-weight:600}
a{color:inherit}
""".strip()


def _issue_links(issues: list[str]) -> str:
    return " ".join(
        f'<a href="{ISSUE_URL}{escape(i.lstrip("#"))}">{escape(i)}</a>' for i in issues
    )


def _cell(cell: dict) -> str:
    status = cell["status"]
    return (
        f'<td data-status="{escape(status)}"><span class="s {escape(status)}">'
        f"{escape(status)}</span>"
        f'<span class="b">{escape(cell["basis"])}</span>{escape(cell["note"])}</td>'
    )


def render_html(data: dict) -> str:
    """Return the HTML page for ``data``; every value is escaped."""
    dims = data["dimensions"]
    head = "".join(f"<th>{escape(label)}</th>" for label in dims.values())
    body = []
    for row in data["countries"]:
        cells = "".join(_cell(row[key]) for key in dims)
        module = row.get("module_id") or "none"
        body.append(
            f'<tr data-country="{escape(row["country"])}"><th scope="row">'
            f'{escape(row["country"])}<span class="b">module: {escape(module)}</span>'
            f'<span class="b">{_issue_links(row["issues"])}</span></th>{cells}</tr>'
        )
    legend = "".join(
        f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>"
        for k, v in data["status_values"].items()
    )
    basis = "".join(
        f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>"
        for k, v in data["basis_values"].items()
    )
    limits = "".join(f"<li>{escape(x)}</li>" for x in data["limitations"])
    sources = "".join(f"<li><code>{escape(x)}</code></li>" for x in data["authorities"])
    title = escape(data["title"])
    return (
        "<!doctype html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{title}</title><style>{_CSS}</style></head><body><main>"
        f"<h1>{title}</h1>"
        f'<p class="meta">Status: {escape(data["status"])}. Observed on '
        f'{escape(data["observed_on"])} at base revision '
        f'<code>{escape(data["base_revision"])}</code>. Issue '
        f'{_issue_links([data["issue"]])}. Generated from '
        f"<code>{escape(JSON_PATH.as_posix())}</code>; do not edit by hand.</p>"
        f'<p>{escape(data["purpose"])}</p>'
        "<h2>Limitations</h2>"
        f"<ul>{limits}</ul>"
        '<div class="wrap"><table>'
        f"<thead><tr><th>Country</th>{head}</tr></thead>"
        f'<tbody>{"".join(body)}</tbody>'
        "<caption>Table 1. Evidence per country and dimension. Each cell gives the "
        "status, the basis of the evidence and a note; evidence paths are in the "
        "JSON record. Current external storage is NOT_EVALUATED for every row."
        "</caption></table></div>"
        f"<h2>Status values</h2><dl>{legend}</dl>"
        f"<h2>Evidence basis</h2><dl>{basis}</dl>"
        f"<h2>Records read</h2><ul>{sources}</ul>"
        "</main></body></html>\n"
    )


def load(root: Path = REPO_ROOT) -> dict:
    return json.loads((root / JSON_PATH).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="exit 1 if the HTML is stale"
    )
    args = parser.parse_args(argv)
    expected = render_html(load())
    target = REPO_ROOT / HTML_PATH
    if args.check:
        actual = target.read_text(encoding="utf-8") if target.exists() else ""
        if actual != expected:
            print(f"{HTML_PATH} is stale; run {Path(__file__).name}", file=sys.stderr)
            return 1
        return 0
    target.write_text(expected, encoding="utf-8")
    print(f"wrote {HTML_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
