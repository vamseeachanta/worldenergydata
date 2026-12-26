# ABOUTME: Offline tests for the shelf-bin section of the P&A liability-wave page (#777).
# ABOUTME: Fixtures stand in for shelf_pa_bins.csv, which needs BSEE data not in git.

import datetime as dt
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT = Path(__file__).parents[3] / "scripts/decommissioning/build_pa_liability_wave.py"


@pytest.fixture(scope="module")
def page():
    spec = importlib.util.spec_from_file_location("build_pa_liability_wave", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bins(rows):
    return pd.DataFrame(rows, columns=["field_code", "bin", "well_count", "liability_musd"])


def test_summary_counts_fields_wells_and_liability_per_bin(page):
    bins = _bins(
        [
            ("A1", "decline_rate", 3.0, 3 * 8.9),
            ("A2", "decline_rate", 2.0, 2 * 8.45),
            ("B1", "no_production_history", 4.0, 4 * 8.0),
        ]
    )
    out = page.summarize_shelf_bins(bins).set_index("bin")
    assert out.loc["decline_rate", "fields"] == 2
    assert out.loc["decline_rate", "wells"] == 5
    assert out.loc["decline_rate", "liability_musd"] == pytest.approx(26.7 + 16.9, rel=1e-9)
    assert out.loc["no_production_history", "liability_musd"] == pytest.approx(32.0)
    # The bin with no production history is listed last.
    assert list(out.index)[-1] == "no_production_history"


def test_unknown_liability_stays_unknown_and_is_counted(page):
    bins = _bins([("A1", "decline_rate", 3.0, 26.7), ("A2", "decline_rate", np.nan, np.nan)])
    row = page.summarize_shelf_bins(bins).iloc[0]
    assert np.isnan(row["liability_musd"]) and np.isnan(row["wells"])
    assert row["fields_unpriced"] == 1


def test_zero_wells_and_numpy_int32_are_accepted(page):
    bins = _bins([("A1", "decline_rate", np.int32(0), np.int32(0))])
    row = page.summarize_shelf_bins(bins).iloc[0]
    assert row["wells"] == 0 and row["liability_musd"] == 0


def test_empty_bins_give_empty_summary(page):
    assert page.summarize_shelf_bins(_bins([])).empty


@pytest.mark.parametrize("column", ["bin", "well_count", "liability_musd"])
def test_missing_column_is_refused(page, column):
    bins = _bins([("A1", "decline_rate", 3.0, 26.7)]).drop(columns=column)
    with pytest.raises(KeyError, match=column):
        page.summarize_shelf_bins(bins)


@pytest.mark.parametrize(
    "bad",
    [True, np.bool_(False), 1 + 2j, dt.datetime(2020, 1, 1), dt.timedelta(1),
     np.ma.masked, "3", np.inf, -1.0],
)
@pytest.mark.parametrize("column", ["well_count", "liability_musd"])
def test_bad_numbers_are_refused(page, column, bad):
    bins = _bins([("A1", "decline_rate", 3.0, 26.7)]).astype(object)
    bins.at[0, column] = bad
    with pytest.raises((TypeError, ValueError)):
        page.summarize_shelf_bins(bins)


def test_fractional_well_count_is_refused(page):
    with pytest.raises(ValueError, match="whole"):
        page.summarize_shelf_bins(_bins([("A1", "decline_rate", 2.5, 20.0)]))


@pytest.mark.parametrize("bad", [None, np.nan, "", "  ", 3, True])
def test_bad_bin_label_is_refused(page, bad):
    bins = _bins([("A1", "decline_rate", 3.0, 26.7)]).astype(object)
    bins.at[0, "bin"] = bad
    with pytest.raises((TypeError, ValueError)):
        page.summarize_shelf_bins(bins)


def test_load_returns_none_when_csv_not_built(page, tmp_path):
    assert page.load_shelf_bins(tmp_path / "absent.csv") is None


def test_load_skips_header_comment(page, tmp_path):
    path = tmp_path / "shelf_pa_bins.csv"
    path.write_text(
        "# Older GoM shelf fields by late-life bin (issue #777)\n"
        "field_code,water_depth_ft,well_count,bin,late_life_flag,cost_per_well_musd,liability_musd\n"
        "0042,100.0,3.0,decline_rate,True,8.457,25.371\n"
    )
    out = page.summarize_shelf_bins(page.load_shelf_bins(path))
    assert out.iloc[0]["wells"] == 3 and out.iloc[0]["liability_musd"] == pytest.approx(25.371)


def test_section_says_not_built_when_no_csv(page):
    text = page.render_shelf_section(None)
    assert "not built yet" in text and "build_shelf_pa_bins.py" in text


def test_section_lists_each_bin_and_total(page):
    summary = page.summarize_shelf_bins(
        _bins([("A1", "decline_rate", 3.0, 26.7), ("B1", "no_production_history", 4.0, np.nan)])
    )
    text = page.render_shelf_section(summary)
    assert "decline_rate" in text and "no_production_history" in text
    assert "$26.7M" in text and "not known" in text
    assert "Total" in text
