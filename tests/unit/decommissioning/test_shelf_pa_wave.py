# ABOUTME: Unit tests for older-shelf atlas selection and late-life P&A binning.
# ABOUTME: Hand-worked costs: well_p_and_a = 8.0 + 0.015 MUSD/m x depth, gom x1.0.

import numpy as np
import pandas as pd
import pytest

from worldenergydata.decommissioning.shelf_pa_wave import (
    NO_HISTORY_BIN,
    bin_by_late_life,
    select_older_shelf_fields,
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
    rows = [(y, m, bbl) for y, bbl in rates.items() for m in range(1, 13)]
    return pd.DataFrame(rows, columns=["year", "month", "oil_bbl"])


def test_selects_shelf_fields_before_cutoff():
    out = select_older_shelf_fields(_atlas(), first_production_before=2000)
    # C sits on the 1,000 ft deepwater line, D has no depth, E is too young.
    assert list(out["FIELD_CODE"]) == ["A", "B"]
    atlas = _atlas(WATER_DEPTH_AVG=[None, 999.0, 1000.0, np.nan, 150.0])
    out = select_older_shelf_fields(atlas, first_production_before=2000)
    assert list(out["FIELD_CODE"]) == ["B"]  # None depth dropped, not guessed


def test_numpy_int32_cutoff_and_column_accepted():
    atlas = _atlas(FIRST_PRODUCTION=np.array([1996, 1997, 1996, 1996, 2005], "int32"))
    out = select_older_shelf_fields(atlas, first_production_before=np.int32(1997))
    assert list(out["FIELD_CODE"]) == ["A"]


@pytest.mark.parametrize("bad", [True, np.bool_(True), 1996.0, "1996", None])
def test_cutoff_refuses_non_integer(bad):
    with pytest.raises(TypeError):
        select_older_shelf_fields(_atlas(), first_production_before=bad)


def test_missing_column_and_negative_wells_refused():
    with pytest.raises(KeyError, match="WATER_DEPTH_AVG"):
        select_older_shelf_fields(
            _atlas().drop(columns="WATER_DEPTH_AVG"), first_production_before=2000
        )
    with pytest.raises(ValueError):
        bin_by_late_life(_atlas(WELL_COUNT=[-1, 4, 7, 3, 2]), {})
    with pytest.raises(TypeError):
        bin_by_late_life(_atlas(), {"A": [1, 2]})


@pytest.mark.parametrize(
    "bad",
    [
        [True, False, True, False, True],
        [1 + 1j, 2, 3, 4, 5],
        pd.to_timedelta([1, 2, 3, 4, 5], unit="D"),
        pd.to_datetime(["2000-01-01"] * 5),
        ["200", 999.0, 1000.0, 1.0, 2.0],
        [200.0, np.inf, 1.0, 2.0, 3.0],
        [-5.0, 999.0, 1000.0, 1.0, 2.0],
    ],
)
def test_depth_refuses_non_real_values(bad):
    with pytest.raises((TypeError, ValueError)):
        select_older_shelf_fields(
            _atlas(WATER_DEPTH_AVG=bad), first_production_before=2000
        )


def test_bins_and_prices():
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
    assert binned.loc["B", "liability_musd"] == pytest.approx(50.27, abs=0.01)


def test_missing_well_count_gives_nan_liability_not_zero():
    fields = _atlas(WELL_COUNT=[np.nan, 4, 7, 3, 2]).iloc[:1]
    binned = bin_by_late_life(fields, {})
    assert np.isnan(binned.loc[0, "liability_musd"])


# --- Follow-up to #2709 (after-merge read) --------------------------------


def _idle_field(last_month):
    """Field A: 600 bbl/month in 1996 (20 bopd), then 150 bbl/month (5 bopd,
    under the 10 bopd idle line) for the 60 months of 1997-2001, with the
    2001-12 volume set to *last_month*."""
    df = _monthly({1996: 600.0, **{y: 150.0 for y in range(1997, 2002)}})
    df.loc[df.index[-1], "oil_bbl"] = last_month
    return df


def test_unknown_final_month_is_not_a_screened_none():
    fields = _atlas().iloc[:1]  # A: 200 ft, 10 wells
    known = bin_by_late_life(fields, {"A": _idle_field(150.0)})
    # 60 idle months >= 12, so the known history is idle late-life.
    assert known.loc[0, "bin"] == "idle_>12mo"
    assert known.loc[0, "late_life_flag"] is True
    # Decline: 1996 avg 20 bopd -> 2001 avg 5 bopd = 75 % < 80 %, so with the
    # last month blank no trigger can fire and the field is not assessed.
    out = bin_by_late_life(fields, {"A": _idle_field(np.nan)})
    assert out.loc[0, "bin"] == "unknown_final_month"
    assert out.loc[0, "late_life_flag"] is None
    assert out.loc[0, "liability_musd"] == pytest.approx(89.144)


def test_decline_still_flags_with_unknown_final_month():
    fields = _atlas().iloc[:1]
    df = _monthly({1996: 3000.0, 2001: 450.0})  # 85 % decline
    df.loc[df.index[-1], "oil_bbl"] = np.nan
    out = bin_by_late_life(fields, {"A": df})
    assert out.loc[0, "bin"] == "decline_>80pct"
    assert out.loc[0, "late_life_flag"] is True


@pytest.mark.parametrize(
    "history",
    [
        pd.DataFrame(columns=["year", "month", "oil_bbl"]),
        _monthly({1996: np.nan, 1997: np.nan}),
        pd.DataFrame({"year": [1996], "month": [1], "oil_bbl": [None]}),
    ],
    ids=["empty", "all_nan", "all_none"],
)
def test_empty_or_all_missing_history_is_no_production_history(history):
    out = bin_by_late_life(_atlas().iloc[:1], {"A": history})
    assert out.loc[0, "bin"] == NO_HISTORY_BIN
    assert out.loc[0, "late_life_flag"] is None


@pytest.mark.parametrize("col", ["WATER_DEPTH_AVG", "FIRST_PRODUCTION", "WELL_COUNT"])
def test_pd_na_in_object_column_is_missing_not_a_crash(col):
    atlas = _atlas().iloc[:1].astype({col: object})
    atlas.loc[0, col] = pd.NA
    out = select_older_shelf_fields(atlas, first_production_before=2000)
    assert list(out["FIELD_CODE"]) == ([] if col != "WELL_COUNT" else ["A"])
    if col != "FIRST_PRODUCTION":
        binned = bin_by_late_life(atlas, {})
        assert np.isnan(binned.loc[0, "liability_musd"])


_NOT_REAL = [
    True,
    np.bool_(True),
    np.timedelta64(5, "D"),
    np.timedelta64("NaT"),
    pd.Timedelta(1),
    pd.NaT,
    np.datetime64("2000-01-01"),
    pd.Timestamp("2000-01-01"),
    1 + 0j,
    np.ma.masked,
    "200",
    "abc",
]


@pytest.mark.parametrize("bad", _NOT_REAL, ids=repr)
@pytest.mark.parametrize("col", ["WATER_DEPTH_AVG", "FIRST_PRODUCTION", "WELL_COUNT"])
def test_atlas_columns_refuse_non_real_values(col, bad):
    atlas = _atlas().iloc[:1].astype({col: object})
    atlas.loc[0, col] = bad
    with pytest.raises((TypeError, ValueError)):
        select_older_shelf_fields(atlas, first_production_before=2000)
    if col != "FIRST_PRODUCTION":
        with pytest.raises((TypeError, ValueError)):
            bin_by_late_life(atlas, {})


@pytest.mark.parametrize("bad", [np.timedelta64(1997, "Y"), np.timedelta64(1997)])
def test_cutoff_refuses_timedelta64(bad):
    with pytest.raises(TypeError):
        select_older_shelf_fields(_atlas(), first_production_before=bad)


@pytest.mark.parametrize("bad", _NOT_REAL + [np.nan, None, -1.0, np.inf])
@pytest.mark.parametrize("col", ["year", "month", "oil_bbl"])
def test_production_columns_refuse_bad_values(col, bad):
    if col == "oil_bbl" and (bad is None or (isinstance(bad, float) and np.isnan(bad))):
        return  # a blank volume is a missing value, tested above
    df = _monthly({1996: 600.0}).astype({col: object})
    df.loc[0, col] = bad
    with pytest.raises((TypeError, ValueError)):
        bin_by_late_life(_atlas().iloc[:1], {"A": df})


@pytest.mark.parametrize("col", ["year", "month", "oil_bbl"])
def test_production_missing_column_refused(col):
    with pytest.raises(KeyError, match=col):
        bin_by_late_life(
            _atlas().iloc[:1], {"A": _monthly({1996: 1.0}).drop(columns=col)}
        )


@pytest.mark.parametrize(
    "col,bad", [("month", 13), ("month", 0), ("month", 1.5), ("year", 1996.5)]
)
def test_production_month_and_year_must_be_whole_calendar_values(col, bad):
    df = _monthly({1996: 600.0}).astype({col: object})
    df.loc[0, col] = bad
    with pytest.raises(ValueError):
        bin_by_late_life(_atlas().iloc[:1], {"A": df})


def test_numpy_integer_production_columns_accepted():
    df = _monthly({1996: 600.0, 1997: 150.0, 1998: 150.0})
    df = df.astype({"year": "int32", "month": "int64", "oil_bbl": "int64"})
    out = bin_by_late_life(_atlas().iloc[:1], {"A": df})
    assert out.loc[0, "bin"] == "idle_>12mo"  # 24 months at 5 bopd


@pytest.mark.parametrize(
    "bad", [123, np.int64(123), 123.0, np.nan, None, pd.NA, "", "  ", True]
)
def test_field_code_must_be_text(bad):
    atlas = _atlas().iloc[:1].astype({"FIELD_CODE": object})
    atlas.loc[0, "FIELD_CODE"] = bad
    with pytest.raises(TypeError):
        select_older_shelf_fields(atlas, first_production_before=2000)
    with pytest.raises(TypeError):
        bin_by_late_life(atlas, {})


def test_duplicate_field_code_refused_by_binning():
    atlas = _atlas(FIELD_CODE=["A", "A", "C", "D", "E"])
    with pytest.raises(ValueError, match="duplicate"):
        bin_by_late_life(atlas, {})


@pytest.mark.parametrize("bad", [2.5, np.float64(0.5)])
def test_fractional_well_count_refused(bad):
    atlas = _atlas().iloc[:1].astype({"WELL_COUNT": object})
    atlas.loc[0, "WELL_COUNT"] = bad
    with pytest.raises(ValueError, match="whole"):
        select_older_shelf_fields(atlas, first_production_before=2000)
    with pytest.raises(ValueError, match="whole"):
        bin_by_late_life(atlas, {})
