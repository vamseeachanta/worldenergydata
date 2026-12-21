"""PRO-123: UKCS report coverage counts absent months; None stays unknown."""

import pandas as pd
import pytest

from .test_report import chain, facts_for, no_http  # noqa: F401


def test_absent_month_inside_span_is_counted(chain):  # noqa: F811
    frame = chain["unified_production"]
    gap = frame.iloc[[1]].copy()
    gap["month"] = 5  # 2024-01, 2024-02, 2024-05: March and April absent
    chain["unified_production"] = pd.concat([frame, gap], ignore_index=True)
    facts = facts_for(chain, provenance="fixture", refreshed_at=None)
    # Main reported row_count 3 over 2024-01..2024-05 with no gap count.
    assert facts["coverage"]["months_absent_in_span"] == 2


def test_none_measurement_is_not_established_not_a_crash(chain):  # noqa: F811
    from worldenergydata.ukcs.report import render_report_html

    frame = chain["unified_production"].astype({"water_bbl": object})
    frame.loc[0, "water_bbl"] = None
    chain["unified_production"] = frame
    # Main raised TypeError: float(None).
    facts = facts_for(chain, provenance="fixture", refreshed_at=None)
    assert [r["water_bbl"] for r in facts["production_history"]].count(None) == 1
    html = render_report_html(facts)
    assert "<td>Not established</td>" in html
    assert ">nan<" not in html and ">None<" not in html


@pytest.mark.parametrize("value", [-8486017.0])
def test_negative_net_cashflow_keeps_its_sign(chain, value):  # noqa: F811
    from worldenergydata.ukcs.report import render_report_html

    chain["pre_tax_metrics"]["net_cashflow_usd"] = value
    html = render_report_html(facts_for(chain, provenance="fixture", refreshed_at=None))
    assert "<td>-8486017.0</td>" in html
