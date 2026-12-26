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


# --- Follow-up to #2724 (after-merge read) ---------------------------------


def _pickle_round_trip(df, path):
    with open(path, "wb") as fh:
        pickle.dump(df, fh)
    from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
        load_ogor_bin,
    )

    return load_ogor_bin(path)


def test_blank_field_from_a_pickled_read_csv_bin_is_dropped(builder, tmp_path):
    # BSEE's files hold blank BOEM_FIELD cells (2001-2018); a default read_csv
    # makes them NaN, and after a pickle that NaN is not the np.nan singleton.
    header = ",".join(OGOR_COLUMN_NAMES)
    blank = [""] * len(OGOR_COLUMN_NAMES)
    rows = []
    for field, lease in (("GB161", "G1"), ("", "G2")):
        r = list(blank)
        r[OGOR_COLUMN_NAMES.index("LEASE_NUMBER")] = lease
        r[OGOR_COLUMN_NAMES.index("BOEM_FIELD")] = field
        r[OGOR_COLUMN_NAMES.index("PRODUCTION_DATE")] = "200908"
        r[OGOR_COLUMN_NAMES.index("MON_O_PROD_VOL")] = "000000100"
        rows.append(",".join(r))
    csv = tmp_path / "ogora2009.csv"
    csv.write_text(header + "\n" + "\n".join(rows) + "\n")
    raw = _pickle_round_trip(pd.read_csv(csv), tmp_path / "ogora2009delimit.bin")
    assert raw["BOEM_FIELD"].isna().sum() == 1
    out = builder.monthly_oil_by_field(raw)
    assert sorted(out) == ["GB161"]
    assert out["GB161"].values.tolist() == [[2009, 8, 100.0]]


@pytest.mark.parametrize(
    "missing", [float("nan"), np.float64("nan"), np.float32("nan"), pd.NA]
)
def test_any_scalar_missing_field_code_is_dropped(builder, missing):
    raw = _ogor([("A", "199601", "5"), (missing, "199601", "9")])
    out = builder.monthly_oil_by_field(raw)
    assert sorted(out) == ["A"]
    assert out["A"]["oil_bbl"].tolist() == [5.0]


def test_nat_field_code_still_refused(builder):
    with pytest.raises(TypeError, match="BOEM_FIELD"):
        builder.monthly_oil_by_field(_ogor([(pd.NaT, "199601", "1")]))


def test_pd_na_volume_stays_nan(builder):
    raw = _ogor([("A", "199601", pd.NA), ("A", 199602, np.int64(3))])
    out = builder.monthly_oil_by_field(raw)["A"]
    assert np.isnan(out["oil_bbl"].iloc[0])
    assert out["oil_bbl"].iloc[1] == 3.0


@pytest.mark.parametrize(
    "bad", ["199601.5", 199601.5, "1", "000001", "19601", 1, np.int64(19601)]
)
def test_production_date_not_yyyymm_refused(builder, bad):
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        builder.monthly_oil_by_field(_ogor([("A", bad, "1")]))


@pytest.mark.parametrize("good", [199601.0, "199601.0", np.int64(199612), " 199601 "])
def test_production_date_whole_yyyymm_forms_accepted(builder, good):
    out = builder.monthly_oil_by_field(_ogor([("A", good, "1")]))
    assert out["A"][["year", "month"]].values.tolist()[0][0] == 1996


def _atlas_csv(tmp_path, depth, first):
    path = tmp_path / "atlas.csv"
    pd.DataFrame(
        {
            "FIELD_CODE": ["A"],
            "WATER_DEPTH_AVG": [depth],
            "FIRST_PRODUCTION": [first],
            "WELL_COUNT": [10],
        }
    ).to_csv(path, index=False)
    return path


def _bins(tmp_path, rows_by_year):
    bins = tmp_path / "bins"
    bins.mkdir()
    for year, rows in rows_by_year.items():
        with open(bins / f"ogora{year}delimit.bin", "wb") as fh:
            pickle.dump(rows, fh)
    return bins


def _run(builder, atlas_csv, bins, out_csv, end_year="2001"):
    return builder.main(
        ["--atlas-csv", str(atlas_csv), "--data-dir", str(bins)]
        + ["--start-year", "1996", "--end-year", end_year]
        + ["--first-production-before", "1997", "--out", str(out_csv)]
    )


_BIN_COLUMNS = [
    "field_code",
    "water_depth_ft",
    "well_count",
    "bin",
    "late_life_flag",
    "cost_per_well_musd",
    "liability_musd",
]


@pytest.mark.parametrize(
    "depth, first", [(1000.0, 1996), (3000.0, 1996), (200.0, 1997), (np.nan, 1996)]
)
def test_main_with_no_selected_fields_writes_empty_headed_csv(
    builder, tmp_path, depth, first, capsys
):
    bins = _bins(tmp_path, {1996: _ogor([("A", "199601", "100")])})
    out_csv = tmp_path / "out.csv"
    assert _run(builder, _atlas_csv(tmp_path, depth, first), bins, out_csv, "1996") == 0
    got = pd.read_csv(out_csv, comment="#")
    assert list(got.columns) == _BIN_COLUMNS
    assert got.empty
    assert "wrote" in capsys.readouterr().out


def _decline_rows(year, bbl):
    df = _ogor([("A", f"{year}{m:02d}", str(bbl)) for m in range(1, 13)])
    df["LEASE_NUMBER"] = "G00001"
    df["COMPLETION_NAME"] = "001"
    return df


def test_main_drops_exact_copies_before_summing(builder, tmp_path):
    # Fixture: 3,000 -> 450 bbl/month is an 85% decline.  Copying every 2001
    # row would read 900 bbl/month (a 70% decline) and bin A as "none".
    late = _decline_rows(2001, 450)
    bins = _bins(
        tmp_path,
        {1996: _decline_rows(1996, 3000), 2001: pd.concat([late, late])},
    )
    out_csv = tmp_path / "out.csv"
    assert _run(builder, _atlas_csv(tmp_path, 200.0, 1996), bins, out_csv) == 0
    header = out_csv.read_text().splitlines()[0]
    assert "12 exact duplicate OGOR-A rows dropped" in header
    got = pd.read_csv(out_csv, comment="#").set_index("field_code")
    assert got.loc["A", "bin"] == "decline_>80pct"


def test_main_drops_exact_copies_across_files(builder, tmp_path):
    rows = _decline_rows(2001, 450)
    bins = _bins(tmp_path, {1996: _decline_rows(1996, 3000), 2001: rows, 2000: rows})
    out_csv = tmp_path / "out.csv"
    assert _run(builder, _atlas_csv(tmp_path, 200.0, 1996), bins, out_csv) == 0
    got = pd.read_csv(out_csv, comment="#").set_index("field_code")
    assert got.loc["A", "bin"] == "decline_>80pct"


def test_main_refuses_conflicting_copies(builder, tmp_path):
    from worldenergydata.bsee.data.production_duplicates import (
        DuplicateProductionError,
    )

    late = _decline_rows(2001, 450)
    other = late.copy()
    other["MON_O_PROD_VOL"] = "451"
    bins = _bins(
        tmp_path, {1996: _decline_rows(1996, 3000), 2001: pd.concat([late, other])}
    )
    with pytest.raises(DuplicateProductionError):
        _run(builder, _atlas_csv(tmp_path, 200.0, 1996), bins, tmp_path / "o.csv")


@pytest.mark.parametrize(
    "last,blank_all,expected",
    [
        ("150", False, ("idle_>12mo", True)),
        ("", False, ("unknown_final_month", None)),
        ("", True, ("no_production_history", None)),
    ],
)
def test_blank_ogor_volume_is_not_binned_as_screened_none(
    builder, last, blank_all, expected
):
    """Review repro: 200 ft, 10 wells; 600 bbl/month in 1996 (20 bopd), then
    150 bbl/month (5 bopd, idle) for 1997-2001; the 2001-12 volume varies."""
    from worldenergydata.decommissioning.shelf_pa_wave import bin_by_late_life

    rows = [("A", 1996 * 100 + m, "600") for m in range(1, 13)]
    rows += [("A", y * 100 + m, "150") for y in range(1997, 2002) for m in range(1, 13)]
    rows[-1] = ("A", 200112, last)
    if blank_all:
        rows = [(f, d, "") for f, d, _ in rows]
    production = builder.monthly_oil_by_field(_ogor(rows))
    atlas = pd.DataFrame(
        {
            "FIELD_CODE": ["A"],
            "WATER_DEPTH_AVG": [200.0],
            "FIRST_PRODUCTION": [1996],
            "WELL_COUNT": [10],
        }
    )
    out = bin_by_late_life(atlas, production)
    assert (out.loc[0, "bin"], out.loc[0, "late_life_flag"]) == expected
    # 200 ft = 60.96 m; 8.0 + 0.015 x 60.96 = 8.9144 MUSD/well x 10 = 89.144.
    assert out.loc[0, "liability_musd"] == pytest.approx(89.144)
