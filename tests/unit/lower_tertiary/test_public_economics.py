"""Public-basis Lower Tertiary economics: hand-checked arithmetic and committed outputs.

Synthetic inputs below are arbitrary; each expected value is worked by hand in
the comment beside it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lower_tertiary import public_economics as pe

REPO = Path(__file__).resolve().parents[3]
ECON = REPO / "reports/lower_tertiary/data/all_fields_economics.json"
WELLS = REPO / "reports/lower_tertiary/data/all_fields_wells.json"
JULIA = REPO / "reports/lower_tertiary/data/julia_granular_economics.json"


def test_tieback_reads_the_subsea15_engine_defaults():
    # The engine's default table, subsea15 row: host 300 MM, SURF 8 MM per well,
    # MODU 0.8 MM/day, fixed opex 25 MM/yr, variable opex 12 USD/bbl, 10 %.
    b = pe.basis_for("tieback15")
    assert b.dev_system == "subsea15"
    assert b.host_capex == 300e6
    assert b.surf_per_well == 8e6
    assert b.rig_rate_per_day == 0.8e6
    assert b.fixed_opex_per_year == 25e6
    assert b.variable_opex_per_bbl == 12.0
    assert b.discount_annual == 0.10
    assert b.royalty == pytest.approx(0.1875)  # source-note-v2 royalty


def test_unknown_system_falls_back_to_the_default_row():
    assert pe.basis_for(None).dev_system == "default"
    assert pe.basis_for("dry").host_capex == 0.0


def test_npv_is_zero_when_return_equals_the_monthly_rate():
    annual = 1.1**12 - 1  # monthly rate exactly 10%
    # -100 now, +110 next month: 110 / 1.1 = 100, so NPV = 0
    assert pe.npv_trimmed(np.array([0.0, -100.0, 110.0, 0.0]), annual) == pytest.approx(
        0.0
    )


def test_mirr_of_one_period_doubling():
    annual = 0.0
    # -100 then +200 over n = 1 month: monthly MIRR = 200/100 - 1 = 1; annual = 2**12 - 1
    assert pe.mirr_annual(np.array([-100.0, 200.0]), annual) == pytest.approx(2**12 - 1)


def test_field_capital_is_host_plus_surf_plus_rig_days():
    b = pe.basis_for("subsea15")
    reg = {"dev_system": "subsea15", "leases": ["G1"], "first_oil": "2020-02-01"}
    ogor = pd.DataFrame(
        {
            "lease": ["G1", "G1", "G1"],
            "date": pd.to_datetime(["2020-02-01", "2020-03-01", "2020-03-01"]),
            "oil": [1000.0, 1000.0, 500.0],
            "gas": [0.0, 0.0, 0.0],
            "api": ["A1", "A1", "A2"],
            "block": ["WR 1", "WR 1", "WR 1"],
        }
    )
    wti = pd.Series(
        [50.0, 60.0, 70.0],
        index=pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01"]),
    )
    bores = [
        {"spud": "2020-01-10", "drilling_days": "10", "completion_days": "5"},
        {"spud": "2020-01-20", "drilling_days": "", "completion_days": ""},
    ]
    res = pe.field_economics(reg, ogor, wti, bores, end=pd.Timestamp("2020-03-01"))
    f = res["field"]
    # 15 rig days x rate; host + 2 producers x SURF
    assert f["dnc_usd"] == pytest.approx(15 * b.rig_rate_per_day)
    assert f["facilities_usd"] == pytest.approx(b.host_capex + 2 * b.surf_per_well)
    assert f["capex_usd"] == pytest.approx(f["dnc_usd"] + f["facilities_usd"])
    # revenue = 1000 x 60 + 1500 x 70 = 165,000
    assert f["revenue_usd"] == pytest.approx(165_000.0)
    assert f["oil_bbl"] == 2500
    assert f["producers"] == 2 and f["wellbores"] == 2
    # well A1 holds 2000 / 2500 = 80% of the oil
    assert res["by_well"]["A1"]["share_pct"] == 80.0
    assert res["by_well"]["A1"]["capex_usd"] == pytest.approx(0.8 * f["capex_usd"])


def test_committed_portfolio_is_on_the_public_basis():
    doc = json.loads(ECON.read_text(encoding="utf-8"))
    assert "Public" in doc["meta"]["vintage"]
    for row in doc["portfolio"]:
        assert "repro_npv_usd" not in row and "repro_delta_pct" not in row
        basis = pe.basis_for(row["dev_system"]).as_dict()
        assert row["basis"] == basis, row["id"]
        assert row["capex_usd"] == pytest.approx(
            row["dnc_usd"] + row["facilities_usd"], abs=0.02
        )
        assert row["dnc_usd"] == pytest.approx(
            row["rig_days"] * basis["rig_rate_usd_per_day"], rel=1e-9
        )
    text = ECON.read_text(encoding="utf-8") + JULIA.read_text(encoding="utf-8")
    for word in ("V30", "golden", "frozen"):
        assert word not in text


def test_committed_wells_cost_is_war_days_times_default_rate():
    doc = json.loads(WELLS.read_text(encoding="utf-8"))
    war = pe.load_war_days()
    for fid, field in doc.items():
        rate = pe.basis_for(field["dev_system"]).rig_rate_per_day
        assert field["rig_rate_usd_per_day"] == rate
        assert field["total_rig_days"] == pytest.approx(
            sum(pe.bore_rig_days(b) for b in war[fid])
        )
        assert field["dnc_cost_usd"] == pytest.approx(field["total_rig_days"] * rate)
