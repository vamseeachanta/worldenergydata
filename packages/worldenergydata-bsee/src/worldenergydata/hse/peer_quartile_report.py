"""Standalone HTML card for one anonymous peer-quartile cell (issue #425).

This is a synthetic presentation slice. It renders only the three values that
``peer_quartiles`` returns, or a generic suppression notice, under a fixed
activity code. It reads no source data and does not qualify sources,
exposure denominators or cross-cell disclosure; those remain prerequisites
for any real benchmarking report.
"""

from __future__ import annotations

import html
from collections.abc import Iterable
from numbers import Real

from worldenergydata.hse.peer_quartiles import _MIN_CELL_SIZE, peer_quartiles

# Issue #425 scope: the seven activity categories of the WRK-013 taxonomy
# (safety_analysis/taxonomy/activity_definitions.py).
ACTIVITY_CODES = ("DRILL", "PROD", "MARINE", "CONST", "MAINT", "PSAFE", "PERS")

_METHODOLOGY = (
    "Each value is a quartile of anonymous rates for one activity cell, "
    "using inclusive linear interpolation at zero-based rank (n - 1) * p "
    "for p = 0.25, 0.5 and 0.75. Cells with fewer than {min_n} members are "
    "not shown. No member rate, member count or identifier is published. "
    "The rate unit is whatever the caller supplied; it is not an "
    "hours-worked incidence rate unless the caller's exposure data make it "
    "one. Sources, exposure and cross-cell disclosure are not checked here."
)


def render_peer_quartile_html(activity: str, rates: Iterable[Real]) -> str:
    """Return a standalone HTML card for one synthetic activity cell.

    Accepted inputs:
        activity: one of ``ACTIVITY_CODES``, exactly (a ``str``; case and
            whitespace matter). Anything else, including None, booleans,
            numbers, bytes and dates, raises ValueError.
        rates: as for ``peer_quartiles``: an iterable of finite nonnegative
            real values (NumPy integer and float scalars included). Every
            member is validated before suppression, so NaN, None, booleans
            (NumPy ones too), masked entries, complex, text, timedelta and
            datetime values raise ValueError even in a suppressed cell.

    The output has no script, no external resource and no embedded data. It
    shows Q1, median and Q3 for a cell of at least 10 members, else a generic
    notice; it never shows member rates or the member count.
    """
    if not isinstance(activity, str) or activity not in ACTIVITY_CODES:
        raise ValueError(f"activity must be one of {', '.join(ACTIVITY_CODES)}")
    quartiles = peer_quartiles(rates)
    label = html.escape(activity)

    if quartiles is None:
        body = (
            "<p>Not shown: this cell is below the minimum size of "
            f"{_MIN_CELL_SIZE} members.</p>"
        )
    else:
        rows = "".join(
            f"<tr><th scope='row'>{name}</th><td>{quartiles[key]:.6g}</td></tr>"
            for name, key in (("Q1", "q1"), ("Median", "median"), ("Q3", "q3"))
        )
        body = (
            "<table style='border-collapse:collapse'>"
            "<thead><tr><th>Quartile</th><th>Rate</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )

    methodology = html.escape(_METHODOLOGY.format(min_n=_MIN_CELL_SIZE))
    return (
        "<!DOCTYPE html>\n<html lang='en'><head><meta charset='utf-8'>"
        f"<title>Peer quartiles: {label}</title></head>"
        "<body style='font-family:sans-serif;max-width:40em;margin:2em auto'>"
        f"<h1>Peer quartiles: {label}</h1>"
        "<p><strong>Synthetic demonstration.</strong> Not a benchmark of real "
        "operators.</p>"
        f"{body}"
        f"<details><summary>Methodology</summary><p>{methodology}</p></details>"
        "</body></html>\n"
    )
