"""The intervention dashboard flags WAR reporting-lag years (issue #2690).

WAR records for the latest years are still arriving, so a collapsed tail is
reporting lag, not a decline (docs/intervention-db/data-quality.md section 6).
The synthetic frame below has a flat 100 records a year for 2015-2022 and a
collapsed tail of 20, 4 and 1 records for 2023-2025.
"""

from __future__ import annotations

import pandas as pd

from worldenergydata.bsee.analysis.intervention.dashboard import InterventionDashboard
from worldenergydata.bsee.analysis.intervention.war_reporting_lag import (
    reliable_through_year,
)

_COUNTS = {**{y: 100 for y in range(2015, 2023)}, 2023: 20, 2024: 4, 2025: 1}


def _frame(counts: dict[int, int]) -> pd.DataFrame:
    years = [y for y, n in counts.items() for _ in range(n)]
    return pd.DataFrame(
        {
            "RIG_NAME": ["W"] * len(years),
            "YEAR": years,
            "RIG_TYPE": ["wireline_unit"] * len(years),
            "API_WELL_NUMBER": [f"{y}-{i}" for i, y in enumerate(years)],
            "BOTM_LEASE_NUM": [f"G{y}-{i}" for i, y in enumerate(years)],
            "AREA_CODE": ["GC"] * len(years),
        }
    )


def _dashboard(df: pd.DataFrame) -> InterventionDashboard:
    d = InterventionDashboard.__new__(InterventionDashboard)
    d._df = df
    d._has_bus = False
    d._has_con = False
    d._insights = None
    d._fi = 0
    return d


def test_rule_flags_latest_year_and_collapsed_tail():
    assert reliable_through_year(pd.Series(_COUNTS)) == 2022


def test_rule_flags_only_latest_year_when_tail_is_not_collapsed():
    assert reliable_through_year(pd.Series({2020: 90, 2021: 100, 2022: 95})) == 2021


def test_rule_counts_a_missing_year_as_zero():
    # 2024 has no records at all; it is still part of the collapsed tail.
    counts = pd.Series({2019: 100, 2020: 100, 2021: 100, 2022: 100, 2023: 100, 2025: 1})
    assert reliable_through_year(counts) == 2023


def test_rule_takes_an_explicit_reliable_through_year():
    assert reliable_through_year(pd.Series(_COUNTS), reliable_through=2020) == 2020


def test_page_states_reliable_through_year():
    d = _dashboard(_frame(_COUNTS))
    page = d._html([d._s1(len(d._df), 2015, 2025)], len(d._df), 2015, 2025, "t")
    assert "reliable through <strong>2022</strong>" in page
    assert "2023-2025" in page


def test_by_year_charts_shade_the_lag_years():
    d = _dashboard(_frame(_COUNTS))
    for sec in (d._s2(), d._s8()):
        charts = "".join(sec["charts"])
        assert "WAR reporting lag" in charts


def test_per_year_means_leave_the_tail_out():
    d = _dashboard(_frame(_COUNTS))
    s8 = d._s8()["content"]
    # 2015-2022 average 100 wells; with the tail the mean would be 75.
    assert "<strong>100</strong> unique wells" in s8
    assert "2023-2025" in s8
    s9 = d._s9()["content"]
    assert "<strong>100</strong> wells" in s9


def test_year_over_year_comparison_stops_at_reliable_year():
    d = _dashboard(_frame(_COUNTS))
    charts = "".join(d._s3()["charts"])
    assert "2015 vs 2022" in charts
    assert "2015 vs 2024" not in charts


def test_latest_year_narrative_uses_reliable_year():
    content = _dashboard(_frame(_COUNTS))._s2()["content"]
    assert "In 2022" in content
    assert "In 2025" not in content


def test_explicit_reliable_through_year_is_used():
    d = _dashboard(_frame(_COUNTS))
    d._reliable_through_override = 2020
    assert "2015 vs 2020" in "".join(d._s3()["charts"])
