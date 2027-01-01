# ABOUTME: Offline tests for the shelf-bin section of the P&A liability-wave page (#777).
# ABOUTME: Fixtures stand in for shelf_pa_bins.csv, which needs BSEE data not in git.

import datetime as dt
import importlib.util
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.decommissioning.shelf_pa_wave import bin_by_late_life

SCRIPT = (
    Path(__file__).parents[3] / "scripts/decommissioning/build_pa_liability_wave.py"
)


@pytest.fixture(scope="module")
def page():
    spec = importlib.util.spec_from_file_location("build_pa_liability_wave", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bins(rows):
    return pd.DataFrame(
        rows, columns=["field_code", "bin", "well_count", "liability_musd"]
    )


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
    assert out.loc["decline_rate", "liability_musd"] == pytest.approx(
        26.7 + 16.9, rel=1e-9
    )
    assert out.loc["no_production_history", "liability_musd"] == pytest.approx(32.0)
    # The bin with no production history is listed last.
    assert list(out.index)[-1] == "no_production_history"


def test_unknown_liability_stays_unknown_and_is_counted(page):
    bins = _bins(
        [("A1", "decline_rate", 3.0, 26.7), ("A2", "decline_rate", np.nan, np.nan)]
    )
    row = page.summarize_shelf_bins(bins).iloc[0]
    assert np.isnan(row["liability_musd"]) and np.isnan(row["wells"])
    assert row["fields_unpriced"] == 1


def test_zero_wells_and_numpy_int32_are_accepted(page):
    bins = _bins([("A1", "decline_rate", np.int32(0), np.int32(0))])
    row = page.summarize_shelf_bins(bins).iloc[0]
    assert row["wells"] == 0 and row["liability_musd"] == 0


def test_empty_bins_give_empty_summary(page):
    summary = page.summarize_shelf_bins(_bins([]))
    assert summary.empty
    text = page.render_shelf_section(summary)
    assert "No fields matched" in text and "$0.0M" not in text


@pytest.mark.parametrize("column", ["bin", "well_count", "liability_musd"])
def test_missing_column_is_refused(page, column):
    bins = _bins([("A1", "decline_rate", 3.0, 26.7)]).drop(columns=column)
    with pytest.raises(KeyError, match=column):
        page.summarize_shelf_bins(bins)


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        1 + 2j,
        dt.datetime(2020, 1, 1),
        dt.timedelta(1),
        np.ma.masked,
        "3",
        np.inf,
        -1.0,
    ],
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
    fields = pd.DataFrame(
        {"FIELD_CODE": ["0042"], "WATER_DEPTH_AVG": [100.0], "WELL_COUNT": [3]}
    )
    oil = pd.DataFrame({"year": [1996, 2001], "month": [1, 1], "oil_bbl": [3000, 450]})
    path.write_text("# Older GoM shelf fields by late-life bin (issue #777)\n")
    bin_by_late_life(fields, {"0042": oil}).to_csv(path, mode="a", index=False)
    loaded = page.load_shelf_bins(path)
    assert loaded.loc[0, "field_code"] == "0042"
    out = page.summarize_shelf_bins(loaded)
    # 100 ft = 30.48 m. GoM P&A costs 8 + 0.015 × 30.48 = 8.4572 MUSD per well.
    assert loaded.loc[0, "cost_per_well_musd"] == pytest.approx(8.4572)
    assert out.iloc[0]["wells"] == 3
    assert out.iloc[0]["liability_musd"] == pytest.approx(25.3716)
    assert "decline_&gt;80pct" in page.render_shelf_section(out)


def test_section_says_not_built_when_no_csv(page):
    text = page.render_shelf_section(None)
    assert "not built yet" in text and "build_shelf_pa_bins.py" in text


def test_section_lists_each_bin_and_total(page):
    summary = page.summarize_shelf_bins(
        _bins(
            [
                ("A1", "decline_rate", 3.0, 26.7),
                ("B1", "no_production_history", 4.0, np.nan),
            ]
        )
    )
    text = page.render_shelf_section(summary)
    assert "decline_rate" in text and "no_production_history" in text
    assert "$26.7M" in text and "not known" in text
    assert "Total" in text
    assert _total_row(text) == ["Total", "2", "7", "not known"]


def _total_row(text):
    return re.findall(r"<td[^>]*>([^<]*)</td>", text)[-4:]


def test_unassessed_fields_stay_separate_in_the_total(page):
    bins = _bins(
        [
            ("A1", "no_production_history", 3, 26.7),
            ("A2", "unknown_final_month", 2, 16.9),
        ]
    )
    summary = page.summarize_shelf_bins(bins)
    assert list(summary["bin"]) == ["unknown_final_month", "no_production_history"]
    assert _total_row(page.render_shelf_section(summary)) == [
        "Total",
        "2",
        "5",
        "$43.6M",
    ]

    bins = bins.convert_dtypes()
    bins.loc[1, ["well_count", "liability_musd"]] = pd.NA
    text = page.render_shelf_section(page.summarize_shelf_bins(bins))
    assert _total_row(text) == ["Total", "2", "not known", "not known"]
