"""WAR reporting-lag rule: which trailing years of a WAR count series are incomplete.

This is the one place the rule is defined; report code imports it.

Published rule (repo data-quality note): ``docs/intervention-db/data-quality.md``
section 6, "OGOR partial-year / WAR reporting-lag are NOT trends": the most recent
period in WAR is incomplete by construction because late records have not landed;
never read it as a trend, and exclude or annotate the trailing partial period.

Evidence that the lag runs past one year: the hand count of workover WAR records
in vamseeachanta/digitalmodel#903 (task 2) gives 2019 = 162, 2023 = 20,
2024 = 4, 2025 = 0, cited in worldenergydata#2690.

Inference (ours, not published by BSEE): a year before the latest is also treated
as incomplete when its count is below ``TAIL_RATIO`` of the median of the
``REFERENCE_YEARS`` years before it, walking back from the latest year. The ratio
and window are a screening choice, not a measured lag. A caller that knows the
reliable-through year (for example from a later extract) passes it instead.
"""

from __future__ import annotations

import pandas as pd

# The bsee integer check: refuses bool, NumPy bool, timedelta64, datetime64 and
# every non-Integral value (float, NaN, None, masked, complex, text, dates).
from worldenergydata.bsee.analysis.annual_duration_summary import _integer

RULE_SOURCE = "docs/intervention-db/data-quality.md section 6"
# Inference: screening threshold for a collapsed tail year (see module docstring).
TAIL_RATIO = 0.5
# Inference: number of earlier years whose median is the reference level.
REFERENCE_YEARS = 5


def reliable_through_year(
    counts: pd.Series,
    *,
    reliable_through: int | None = None,
    tail_ratio: float = TAIL_RATIO,
    reference_years: int = REFERENCE_YEARS,
) -> int | None:
    """Return the last year of ``counts`` (records per year) read as complete.

    ``reliable_through`` given: returned unchanged. Otherwise the latest year is
    incomplete (published rule) and earlier years whose count collapses below
    ``tail_ratio`` x the median of the ``reference_years`` years before them are
    incomplete too (inference). Years missing between the first and last year
    count as zero. Returns None for an empty series.
    """
    if reliable_through is not None:
        return int(reliable_through)
    if counts is None or len(counts) == 0:
        return None
    s = counts.copy()
    s.index = s.index.astype(int)
    lo, hi = int(s.index.min()), int(s.index.max())
    s = s.groupby(level=0).sum().reindex(range(lo, hi + 1), fill_value=0)
    year = hi - 1  # the latest year is always incomplete
    while year >= lo:
        ref = s.loc[max(lo, year - reference_years) : year - 1]
        if ref.empty or s.loc[year] >= tail_ratio * float(ref.median()):
            break
        year -= 1
    return year


def lag_years(
    reliable_through: int | None,
    last_year: int,
    *,
    lo: int | None = None,
    hi: int | None = None,
) -> tuple[int, int] | None:
    """Return the (first, last) incomplete years, or None when there are none.

    ``lo`` and ``hi`` clip the span to a year range (for example a page's
    2015-2025 totals), so a lag year outside the range is not named.

    Accepted: ``reliable_through`` an integer year or None; ``last_year``, and
    ``lo`` / ``hi`` when given, integer years (Python or NumPy integers), with
    ``lo <= hi``. Booleans (NumPy ones too), floats, NaN, None for
    ``last_year``, masked entries, complex, text, dates, datetimes and
    durations (``np.timedelta64`` included) raise ValueError.
    """
    last = _integer(last_year, "last_year")
    rt = (
        None
        if reliable_through is None
        else _integer(reliable_through, "reliable_through")
    )
    a = None if lo is None else _integer(lo, "lo")
    b = None if hi is None else _integer(hi, "hi")
    if a is not None and b is not None and a > b:
        raise ValueError("lo must not be after hi")
    if rt is None or rt >= last:
        return None
    first, end = rt + 1, last
    if a is not None:
        first = max(first, a)
    if b is not None:
        end = min(end, b)
    if first > end:
        return None
    return first, end


def lag_label(
    reliable_through: int | None,
    last_year: int,
    *,
    lo: int | None = None,
    hi: int | None = None,
) -> str:
    """Return e.g. ``"2023-2025"`` or ``"2025"`` for the incomplete years, or ``""``.

    Same inputs and refusals as :func:`lag_years`.
    """
    span = lag_years(reliable_through, last_year, lo=lo, hi=hi)
    if span is None:
        return ""
    a, b = span
    return str(a) if a == b else f"{a}-{b}"
