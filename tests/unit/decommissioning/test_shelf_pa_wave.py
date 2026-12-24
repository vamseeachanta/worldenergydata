# ABOUTME: Unit tests for older-shelf atlas selection and late-life P&A binning.
# ABOUTME: Hand-worked costs: well_p_and_a = 8.0 + 0.015 MUSD/m x depth, gom x1.0.

"""Unit tests for worldenergydata.decommissioning.shelf_pa_wave."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.decommissioning.shelf_pa_wave import (
    FT_PER_M,
    NO_HISTORY_BIN,
    bin_by_late_life,
    select_older_shelf_fields,
    summarize_bins,
)


def _atlas(**over):
    data = {
        "FIELD_CODE": ["A", "B", "C", "D", "E"],
        "WATER_DEPTH_AVG": [200.0, 999.0, 1000.0, np.nan, 150.0],
        "FIRST_PRODUCTION": [1996, 1997, 1996, 1996, 2005],
        "WELL_COUNT": [10, 4, 7, 3, 2],
    }
    data.update(over)
    return pd.DataFrame(data)


def _monthly(rates):
    """Monthly history: one oil_bbl value per year, 12 months each."""
    rows = []
    for year, bbl in rates.items():
        rows += [{"year": year, "month": m, "oil_bbl": bbl} for m in range(1, 13)]
    return pd.DataFrame(rows)


def test_selects_shelf_fields_before_cutoff():
    out = select_older_shelf_fields(_atlas(), first_production_before=2000)
    # C sits on the 1,000 ft deepwater line, D has no depth, E is too young.
    assert list(out["FIELD_CODE"]) == ["A", "B"]


def test_numpy_int32_cutoff_and_column_accepted():
    atlas = _atlas(FIRST_PRODUCTION=np.array([1996, 1997, 1996, 1996, 2005], "int32"))
    out = select_older_shelf_fields(atlas, first_production_before=np.int32(1997))
    assert list(out["FIELD_CODE"]) == ["A"]


@pytest.mark.parametrize("bad", [True, np.bool_(True), 1996.0, "1996", None])
def test_cutoff_refuses_non_integer(bad):
    with pytest.raises(TypeError):
        select_older_shelf_fields(_atlas(), first_production_before=bad)


def test_missing_column_refused():
    with pytest.raises(KeyError, match="WATER_DEPTH_AVG"):
        select_older_shelf_fields(
            _atlas().drop(columns="WATER_DEPTH_AVG"), first_production_before=2000
        )


@pytest.mark.parametrize(
    "bad",
    [
        [True, False, True, False, True],
        [1 + 1j, 2, 3, 4, 5],
        pd.to_timedelta([1, 2, 3, 4, 5], unit="D"),
        pd.to_datetime(["2000-01-01"] * 5),
        ["200", 999.0, 1000.0, 1.0, 2.0],
        [200.0, np.inf, 1.0, 2.0, 3.0],
    ],
)
def test_depth_refuses_non_real_values(bad):
    with pytest.raises((TypeError, ValueError)):
        select_older_shelf_fields(_atlas(WATER_DEPTH_AVG=bad), first_production_before=2000)


def test_none_depth_dropped_not_guessed():
    atlas = _atlas(WATER_DEPTH_AVG=[None, 999.0, 1000.0, np.nan, 150.0])
    out = select_older_shelf_fields(atlas, first_production_before=2000)
    assert list(out["FIELD_CODE"]) == ["B"]


def test_bins_prices_and_summarizes():
    fields = select_older_shelf_fields(_atlas(), first_production_before=2000)
    # A: 3,000 -> 450 bbl/month (100 -> 15 bopd) over 1996..2001 is an 85%
    # decline; 15 bopd is above the 10 bopd idle line, so decline only.
    production = {"A": _monthly({1996: 3000.0, 2001: 450.0})}
    binned = bin_by_late_life(fields, production).set_index("field_code")

    assert binned.loc["A", "bin"] == "decline_>80pct"
    assert binned.loc["A", "late_life_flag"] is True
    assert binned.loc["B", "bin"] == NO_HISTORY_BIN
    assert binned.loc["B", "late_life_flag"] is None
    # Hand check: 200 ft = 60.96 m -> 8.0 + 0.015 x 60.96 = 8.9144 MUSD/well.
    assert binned.loc["A", "cost_per_well_musd"] == pytest.approx(8.9144)
    assert binned.loc["A", "liability_musd"] == pytest.approx(89.144)
    # 999 ft = 304.495 m -> 8.0 + 4.5674 = 12.5674 MUSD/well x 4 wells.
    assert binned.loc["B", "cost_per_well_musd"] == pytest.approx(
        8.0 + 0.015 * 999.0 / FT_PER_M, abs=1e-4
    )
    assert binned.loc["B", "liability_musd"] == pytest.approx(50.27, abs=0.01)

    summary = summarize_bins(binned.reset_index()).set_index("bin")
    assert summary.loc["decline_>80pct", "wells"] == 10
    assert summary.loc[NO_HISTORY_BIN, "fields"] == 1


def test_missing_well_count_gives_nan_liability_not_zero():
    fields = _atlas(WELL_COUNT=[np.nan, 4, 7, 3, 2]).iloc[:1]
    binned = bin_by_late_life(fields, {})
    assert np.isnan(binned.loc[0, "liability_musd"])
    summary = summarize_bins(binned)
    assert summary.loc[0, "fields_unpriced"] == 1


def test_negative_well_count_refused():
    with pytest.raises(ValueError):
        select_older_shelf_fields(
            _atlas(WELL_COUNT=[-1, 4, 7, 3, 2]), first_production_before=2000
        )
