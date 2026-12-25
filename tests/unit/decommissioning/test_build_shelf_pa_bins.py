# ABOUTME: Offline tests for the shelf P&A bins builder (atlas + OGOR-A -> CSV).
# ABOUTME: Fixtures stand in for the BSEE bins, which are not in git.

import datetime as dt
import importlib.util
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
)

SCRIPT = Path(__file__).parents[3] / "scripts/decommissioning/build_shelf_pa_bins.py"


@pytest.fixture(scope="module")
def builder():
    spec = importlib.util.spec_from_file_location("build_shelf_pa_bins", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ogor(rows):
    """Raw OGOR-A frame from (field, yyyymm, oil) tuples; other columns blank."""
    df = pd.DataFrame("", index=range(len(rows)), columns=OGOR_COLUMN_NAMES)
    df = df.astype(object)
    df["BOEM_FIELD"] = [r[0] for r in rows]
    df["PRODUCTION_DATE"] = [r[1] for r in rows]
    df["MON_O_PROD_VOL"] = [r[2] for r in rows]
    return df


def test_monthly_oil_sums_completions_per_field_month(builder):
    raw = _ogor(
        [
            ('"A "', "199601", "100"),
            ("A", 199601, 50.0),  # second completion, same month
            ("A", np.int32(199602), np.int32(7)),
            ("B", "199601", ""),  # blank volume stays missing, not 0
            ("", "199601", "9"),  # no field code: cannot be attributed
            (None, "199601", "9"),
        ]
    )
    out = builder.monthly_oil_by_field(raw)
    assert sorted(out) == ["A", "B"]
    a = out["A"]
    assert list(a.columns) == ["year", "month", "oil_bbl"]
    assert a.values.tolist() == [[1996, 1, 150.0], [1996, 2, 7.0]]
    assert np.isnan(out["B"]["oil_bbl"].iloc[0])


def test_monthly_oil_missing_column_refused(builder):
    with pytest.raises(KeyError, match="MON_O_PROD_VOL"):
        builder.monthly_oil_by_field(_ogor([]).drop(columns="MON_O_PROD_VOL"))


@pytest.mark.parametrize("col", ["PRODUCTION_DATE", "MON_O_PROD_VOL"])
@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        1 + 2j,
        dt.timedelta(days=1),
        dt.datetime(1996, 1, 1),
        np.ma.masked,
        "abc",
        "-5",
        "inf",
    ],
)
def test_monthly_oil_refuses_bad_values(builder, col, bad):
    raw = _ogor([("A", "199601", "100")])
    raw.loc[0, col] = bad
    with pytest.raises((TypeError, ValueError)):
        builder.monthly_oil_by_field(raw)


@pytest.mark.parametrize("bad", ["199613", "199600", ""])
def test_monthly_oil_refuses_bad_or_blank_month(builder, bad):
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        builder.monthly_oil_by_field(_ogor([("A", bad, "1")]))


def test_monthly_oil_refuses_non_text_field_code(builder):
    with pytest.raises(TypeError, match="BOEM_FIELD"):
        builder.monthly_oil_by_field(_ogor([(True, "199601", "1")]))


def test_main_writes_bins_from_atlas_and_bins(builder, tmp_path):
    atlas = pd.DataFrame(
        {
            "FIELD_CODE": ["A", "B", "C"],
            "WATER_DEPTH_AVG": [200.0, 999.0, 3000.0],
            "FIRST_PRODUCTION": [1996, 1996, 1996],
            "WELL_COUNT": [10, 4, 2],
        }
    )
    atlas_csv = tmp_path / "atlas.csv"
    atlas.to_csv(atlas_csv, index=False)
    bins = tmp_path / "bins"
    bins.mkdir()
    # A falls 3,000 -> 450 bbl/month from 1996 to 2001: an 85% decline.
    for year, bbl in ((1996, 3000), (2001, 450)):
        rows = [("A", f"{year}{m:02d}", str(bbl)) for m in range(1, 13)]
        with open(bins / f"ogora{year}delimit.bin", "wb") as fh:
            pickle.dump(_ogor(rows), fh)
    out_csv = tmp_path / "out.csv"

    rc = builder.main(
        [
            "--atlas-csv",
            str(atlas_csv),
            "--data-dir",
            str(bins),
            "--start-year",
            "1996",
            "--end-year",
            "2001",
            "--first-production-before",
            "2000",
            "--out",
            str(out_csv),
        ]
    )
    assert rc == 0
    got = pd.read_csv(out_csv, comment="#").set_index("field_code")
    assert list(got.index) == ["A", "B"]  # C is deepwater
    assert got.loc["A", "bin"] == "decline_>80pct"
    assert got.loc["B", "bin"] == "no_production_history"
    # Hand check: 200 ft = 60.96 m -> 8.0 + 0.015 x 60.96 = 8.9144 MUSD x 10.
    assert got.loc["A", "liability_musd"] == pytest.approx(89.144)


def test_main_refuses_when_no_bins_load(builder, tmp_path):
    atlas_csv = tmp_path / "atlas.csv"
    pd.DataFrame(
        {
            "FIELD_CODE": ["A"],
            "WATER_DEPTH_AVG": [200.0],
            "FIRST_PRODUCTION": [1996],
            "WELL_COUNT": [1],
        }
    ).to_csv(atlas_csv, index=False)
    with pytest.raises(SystemExit, match="no OGOR-A"):
        builder.main(
            ["--atlas-csv", str(atlas_csv), "--data-dir", str(tmp_path)]
            + ["--out", str(tmp_path / "o.csv")]
        )
