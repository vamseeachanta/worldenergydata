"""PRO-123: the Lower Tertiary comprehensive report headline does not call a
negative NPV the "strongest economics"."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from worldenergydata.lower_tertiary.comprehensive_report import (
    _compute_executive_summary,
)


def _result(name, npv):
    return SimpleNamespace(
        display_name=name,
        npv_mm_usd=npv,
        capex_mm_usd=1000.0,
        breakeven_oil_usd_per_bbl=95.0,
        status="producing",
    )


def _summary(npvs):
    economics = SimpleNamespace(
        results=[_result(f"F{i}", v) for i, v in enumerate(npvs)],
        oil_price_usd_per_bbl=70.0,
        discount_rate=0.10,
    )
    analytics = SimpleNamespace(
        technology=pd.DataFrame(
            {"dev_system": ["spar"], "field_count": [2], "total_capex_mm_usd": [2000.0]}
        )
    )
    return _compute_executive_summary(economics, analytics, pd.DataFrame())


def test_all_negative_npv_headline_not_strongest_economics():
    bullets = _summary([-120.0, -40.0])
    headline = next(
        b for b in bullets if "F1" in b and "NPV" in b and "Marginal" not in b
    )
    # main: "Strongest economics: **F1** (NPV $-40.0 M ...)".
    assert not headline.startswith("Strongest economics")
    assert "no field has a positive NPV" in headline
    assert "-$40.0 M" in headline


def test_positive_best_npv_headline_unchanged():
    bullets = _summary([500.0, -40.0])
    assert any(
        b.startswith("Strongest economics: **F0** (NPV $500.0 M") for b in bullets
    )


def test_payback_not_established_or_not_reached_has_no_unit():
    from worldenergydata.lower_tertiary.comprehensive_report import _format_payback

    assert _format_payback(None, "years") == "Not established"
    assert _format_payback(float("nan"), "yr") == "Not established"
    assert _format_payback(float("inf"), "years") == "Not reached"
    assert _format_payback(4.25, "years") == "4.2 years"
