"""Hand-counted well calendars and a three-well slice of BSEE's 2026 files."""

from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

API = "API_WELL_NUMBER"
A, B, C, D = "177000000001", "177000000002", "177000000003", "177000000004"
FIXTURE = Path(__file__).resolve().parents[3] / "fixtures/bsee/gulf_uptime"


def inputs(rows, boreholes, reports):
    prod = pd.DataFrame(
        rows,
        columns=[API, "date", "MON_O_PROD_VOL", "MON_G_PROD_VOL", "DAYS_ON_PROD"],
    )
    prod["date"] = pd.to_datetime(prod.date)
    bore = pd.DataFrame(
        boreholes,
        columns=[API, "REGION_CODE", "WATER_DEPTH", "UNDWTR_COMP_STUB"],
    )
    eor = pd.DataFrame(
        reports,
        columns=[
            API,
            "BOREHOLE_STAT_CD",
            "SUBSEA_COMPLETION_FLAG",
            "SUBSEA_TREE_HEIGHT_AML",
        ],
    )
    return prod, bore, eor


def analyse(rows, boreholes=(), reports=()):
    from worldenergydata.bsee.analysis.gulf_uptime import analyse as calculate

    return calculate(*inputs(rows, boreholes, reports))


def dry_tables(rows, leases):
    from worldenergydata.bsee.analysis.gulf_uptime import uptime_tables, well_months

    prod, bore, reports = inputs(
        rows,
        [(api, "G", 5000, "N") for api in leases],
        [(api, "COM", "NO", None) for api in leases],
    )
    bore["SURF_LEASE_NUMBER"] = bore[API].map(leases)
    return uptime_tables(well_months(prod), bore, reports)


def test_count_distinct_surface_leases_of_retained_wells_and_flag_below_five():
    leases = {
        A: " G00001 ",
        B: "G00001",
        C: "G00002",
        D: "G00003",
        "177000000005": "G00004",
        "177000000006": "G00005",
        "177000000007": " ",
    }
    rows = [
        (api, "2005-08" if lease == "G00005" else "2005-07", 1, 0, 31)
        for api, lease in leases.items()
    ]
    tables = dry_tables(rows, leases)
    for table in (
        tables["depth"].query("first_period == 'all'"),
        tables["annual"],
        tables["overall"],
    ):
        cases = table.set_index("scenario")
        assert cases.loc["all", ["wells", "leases", "small_sample"]].tolist() == [
            7,
            5,
            False,
        ]
        assert cases.loc["no_storms", ["wells", "leases", "small_sample"]].tolist() == [
            6,
            4,
            True,
        ]


def test_first_production_groups_keep_original_starts_and_pool_retained_days():
    rows = [(A, "2005-01", 1, 0, 31), (A, "2006-02", 1, 0, 28)]
    rows += [(A, f"2005-{m:02}", 0, 0, 0) for m in range(2, 13)]
    rows += [(A, "2006-01", 0, 0, 0), (B, "2005-02", 0, 1, 14)]
    # Removing July leaves this well with only a 2020 observation.
    rows += [(C, "2019-07", 1, 0, 31), (C, "2020-01", 1, 0, 31)]
    depth = dry_tables(rows, {A: "G001", B: "G001", C: "G002"})["depth"]
    periods = depth.query("scenario == 'no_storms'").set_index("first_period")
    assert periods.wells.to_dict() == {
        "all": 3,
        "after_2005-01": 2,
        "2005-01": 1,
        "2005-02_to_2009-12": 1,
        "2015-2019": 1,
    }
    assert periods.loc["2005-01", "calendar_days"] == 424 - 61
    assert periods.loc["after_2005-01", "pooled_pct"] == pytest.approx(4500 / 212)
    assert periods.loc["after_2005-01", "median_pct"] == pytest.approx(
        (50 + 3100 / 184) / 2
    )
    split = depth.query("scenario == 'split_12m'").set_index("first_period")
    assert split.loc["2005-01", "calendar_days"] == 59
    assert split.loc["all", "pooled_pct"] == pytest.approx(13500 / (59 + 28 + 215))
    assert split.loc["all", "median_pct"] == 50


def test_gas_only_leap_month_overlap_and_trailing_shut_in():
    wells, _, _ = analyse(
        [
            (A, "2024-01", 0, 0, 0),
            (A, "2024-02", 0, 8, 29),
            (A, "2024-02", 0, 1, 10),
            (A, "2024-03", 0, 0, 0),
            (A, "2024-04", 1, 0, 9),
            (A, "2024-05", 0, 0, 0),
            (B, "2024-03", 0, 0, 31),
        ]
    )
    assert wells[API].tolist() == [A]
    w = wells.iloc[0]
    assert (w.first_month, w.last_month, w.months) == ("2024-02", "2024-04", 3)
    assert (w.producing_days, w.calendar_days, w.missing_months) == (38, 90, 0)
    assert w.uptime_pct == pytest.approx(100 * 38 / 90)
    assert not w.low_confidence


def test_missing_report_blank_and_impossible_days_stay_visible():
    wells, _, _ = analyse(
        [
            (A, "2023-01", 1, 0, 31),
            (A, "2023-02", 1, 0, 29),
            (A, "2023-04", 1, 0, None),
            (A, "2023-05", 1, 0, 1),
        ]
    )
    w = wells.iloc[0]
    assert (w.months, w.missing_months, w.producing_days) == (5, 3, 32)
    assert w.low_confidence
    assert w.uptime_pct == pytest.approx(3200 / 151)


def test_only_clear_well_evidence_decides_and_non_gulf_is_excluded():
    other = "043112030470"
    wells, _, overall = analyse(
        [(api, "2023-05", 1, 0, 31) for api in [A, B, C, D, other]],
        [
            (A, "G", 500, "N"),
            (B, "G", 30, "C"),
            (C, "G", 80, "D"),
            (int(other), "P", 5, "N"),
        ],
        [
            (A, "COM", "NO", None),
            (A, "COM", "NO", 0),
            (C, "COM", "NO", None),
            (D, "PA", "NO", None),
        ],
    )
    assert wells.set_index(API).tree.to_dict() == {
        A: "dry",
        B: "subsea",
        C: "unlabelled",
        D: "unlabelled",
    }
    assert wells.set_index(API).loc[A, "depth_band"] == "band_500_3000"
    assert wells.set_index(API).loc[D, "depth_band"] == "unknown"
    assert (
        overall.query("scenario == 'all' and tree == 'unlabelled'").iloc[0].wells == 2
    )


def test_conflicting_reports_or_height_never_default_to_dry():
    wells, _, _ = analyse(
        [(api, "2023-05", 1, 0, 31) for api in [A, B, C, D]],
        [(D, "G", 10, "N")],
        [
            (A, "COM", "NO", None),
            (A, "COM", "YES", None),
            (B, "COM", "NO", 10),
            (C, "COM", "YES", None),
        ],
    )
    assert wells.set_index(API).tree.to_dict() == {
        A: "unlabelled",
        B: "unlabelled",
        C: "subsea",
        D: "unlabelled",
    }


def test_storm_filter_subtracts_whole_months_without_rebounding():
    _, annual, _ = analyse(
        [
            (A, "2005-07", 1, 0, 31),
            (A, "2005-08", 1, 0, 1),
            (A, "2005-09", 0, 0, 0),
            (A, "2005-10", 1, 0, 31),
            (B, "2005-09", 1, 0, 30),
        ]
    )
    cases = annual.set_index("scenario")
    assert cases.loc["all", "wells"] == 2
    assert cases.loc["all", "median_pct"] == pytest.approx(100 * (63 / 123 + 1) / 2)
    assert cases.loc["no_storms", "wells"] == 1
    assert cases.loc["no_storms", "median_pct"] == 100


def test_annual_percentiles_weight_each_well_once_and_keep_idle_year():
    rows = [(A, "2022-12", 1, 0, 31), (A, "2024-01", 1, 0, 31)]
    rows += [(A, f"2023-{m:02}", 0, 0, 0) for m in range(1, 13)]
    rows += [(B, "2023-01", 1, 0, 31)]
    wells, annual, overall = analyse(rows)
    year = annual.query("year == 2023").set_index("scenario")
    assert year.loc["all", ["wells", "p10_pct", "median_pct", "p90_pct"]].tolist() == [
        2,
        10,
        50,
        90,
    ]
    assert wells.set_index(API).loc[A, "calendar_days"] == 427
    assert year.loc["split_12m", "wells"] == 1
    assert overall.set_index("scenario").loc["split_12m", "median_pct"] == 100


def test_real_archives_preserve_leading_zero_and_current_year(tmp_path):
    from scripts.bsee.build_gulf_uptime import build

    for name, member in [
        ("ogoradelimit", "ogoradelimit"),
        ("BoreholeRawData", "mv_boreholes_all"),
        ("eWellEORRawData", "mv_eor_mainquery"),
    ]:
        with ZipFile(tmp_path / f"{name}.zip", "w") as archive:
            archive.write(FIXTURE / f"{member}.csv", f"{name}/{member}.txt")
    out = tmp_path / "results"
    build(tmp_path, out, years=[2026])
    wells = pd.read_csv(out / "wells.csv", dtype={API: str}).set_index(API)
    assert wells.tree.to_dict() == {
        "012032029300": "unlabelled",
        "177084052803": "dry",
        "608114048301": "subsea",
    }
    wet = wells.loc["608114048301"]
    assert (wet.producing_days, wet.calendar_days, wet.months) == (72, 181, 6)
    assert wet.uptime_pct == pytest.approx(7200 / 181)
    assert wells.loc["177084052803", "producing_days"] == 196
    assert pd.read_csv(out / "annual.csv").year.unique().tolist() == [2026]
    assert len(pd.read_csv(out / "overall.csv")) == 9
    depth = pd.read_csv(out / "depth.csv")
    wet_band = depth.query(
        "tree == 'subsea' and depth_band == 'band_3000_5000' and first_period == 'all'"
    ).set_index("scenario")
    assert set(wet_band.index) == {"all", "no_storms", "split_12m"}
    assert wet_band.wells.eq(1).all()
    assert wet_band.producing_days.eq(72).all()
    assert wet_band.calendar_days.eq(181).all()
    assert wet_band.pooled_pct.tolist() == pytest.approx([7200 / 181] * 3)


def test_missing_year_stops_the_build(tmp_path):
    from scripts.bsee.build_gulf_uptime import build

    with pytest.raises(FileNotFoundError, match="ogora2005delimit.zip"):
        build(tmp_path, tmp_path / "results", years=[2005, 2006])


def test_an_all_blank_flag_is_not_evidence():
    wells, _, _ = analyse(
        [(A, "2025-02", 0, 5, 28)],
        [(A, "G", 90, "N")],
        [(A, "COM", float("nan"), None)],
    )
    assert wells.tree.tolist() == ["unlabelled"]


def test_rollover_file_must_actually_contain_the_requested_year(tmp_path):
    from scripts.bsee.build_gulf_uptime import build

    raw = (FIXTURE / "ogoradelimit.csv").read_text().replace("202601", "202701")
    with ZipFile(tmp_path / "ogoradelimit.zip", "w") as archive:
        archive.writestr("ogoradelimit.txt", raw)
    with pytest.raises(ValueError, match="2026"):
        build(tmp_path, tmp_path / "results", years=[2026])


def test_tree_basis_distinguishes_conflicts_from_missing_evidence():
    wells, _, _ = analyse(
        [(api, "2023-05", 1, 0, 31) for api in [A, B, C, D]],
        [(A, "G", 1200, "D"), (B, "G", 60, "N"), (D, "G", 909, "C")],
        [
            (A, "COM", "YES", None),
            (B, "COM", "NO", None),
            (B, "TA", "YES", None),
            (C, "PA", "NO", None),
        ],
    )
    assert wells.set_index(API).tree_basis.to_dict() == {
        A: "both",
        B: "conflict",
        C: "insufficient",
        D: "borehole",
    }


def test_a_missing_month_cannot_prove_a_twelve_month_shut_in():
    rows = [(A, "2022-12", 1, 0, 31), (A, "2024-01", 1, 0, 31)]
    rows += [(A, f"2023-{m:02}", 0, 0, 0) for m in range(1, 12)]
    wells, _, overall = analyse(rows)
    assert not wells.low_confidence.item()
    assert overall.set_index("scenario").loc[
        "split_12m", "median_pct"
    ] == pytest.approx(6200 / 427)


def test_published_snapshot_has_one_row_per_key_and_reconciles():
    folder = FIXTURE.parents[3] / "data/modules/bsee/gulf_uptime"
    sources = pd.read_csv(folder / "sources.csv")
    assert sources.source_url.nunique() == len(sources) == 24
    assert sources.sha256.str.fullmatch(r"[a-f0-9]{64}").all()
    wells = pd.read_csv(folder / "wells.csv", dtype={API: str})
    assert wells[API].is_unique and wells[API].str.fullmatch(r"\d{12}").all()
    assert wells.uptime_pct.between(0, 100).all()
    assert wells.first_month.min() == "2005-01"
    assert wells.last_month.max() == "2026-09"
    assert wells.producing_days.le(wells.calendar_days).all()
    assert wells.missing_months.le(wells.months).all()
    annual = pd.read_csv(folder / "annual.csv")
    overall = pd.read_csv(folder / "overall.csv")
    assert not annual.duplicated(["tree", "depth_band", "year", "scenario"]).any()
    assert not overall.duplicated(["tree", "scenario"]).any()
    for table in (annual, overall):
        assert table.wells.gt(0).all()
        assert table.median_pct.between(table.p10_pct, table.p90_pct).all()
    counts = overall.query("scenario == 'all'").set_index("tree").wells
    assert counts.to_dict() == wells.tree.value_counts().to_dict()
    assert overall.query("scenario == 'all'").set_index("tree").loc[
        "dry", "median_pct"
    ] == pytest.approx(wells.query("tree == 'dry'").uptime_pct.median())


def test_published_depth_groups_reconcile_to_wells_and_scenario_totals():
    folder = FIXTURE.parents[3] / "data/modules/bsee/gulf_uptime"
    depth = pd.read_csv(folder / "depth.csv")
    wells = pd.read_csv(folder / "wells.csv")
    overall = pd.read_csv(folder / "overall.csv")
    bands = ["depth_band", "tree"]
    assert not depth.duplicated(["scenario", "first_period", *bands]).any()
    assert depth.small_sample.equals(depth.leases.lt(5))
    assert depth.leases.between(1, depth.wells).all()
    assert depth.pooled_pct.tolist() == pytest.approx(
        100 * depth.producing_days / depth.calendar_days, abs=0.000001
    )
    baseline = depth[depth.scenario == "all"]
    for period, sample in [
        ("all", wells),
        ("after_2005-01", wells[wells.first_month > "2005-01"]),
    ]:
        actual = baseline[baseline.first_period == period].set_index(bands)
        assert actual.wells.sum() == len(sample)
        for key, group in sample.groupby(bands):
            row = actual.loc[key]
            assert row.wells == len(group)
            assert row.producing_days == group.producing_days.sum()
            assert row.calendar_days == group.calendar_days.sum()
            rates = 100 * group.producing_days / group.calendar_days
            assert [row.p10_pct, row.median_pct, row.p90_pct] == pytest.approx(
                rates.quantile([0.1, 0.5, 0.9]).tolist(), abs=0.000001
            )
    all_starts = depth[depth.first_period == "all"]
    deepest = all_starts.query(
        "scenario == 'all' and depth_band == 'band_5000_10000' and tree == 'dry'"
    )
    assert (deepest.wells.item(), deepest.leases.item()) == (30, 5)
    keys = ["scenario", "tree"]
    pd.testing.assert_series_equal(
        all_starts.groupby(keys).wells.sum(), overall.set_index(keys).wells.sort_index()
    )
    periods = depth[~depth.first_period.isin(["all", "after_2005-01"])]
    keys = ["scenario", *bands]
    counts = ["wells", "producing_days", "calendar_days"]
    pd.testing.assert_frame_equal(
        periods.groupby(keys)[counts].sum(),
        all_starts.set_index(keys)[counts].sort_index(),
    )


def test_archive_gaps_break_shut_ins_for_both_volumes(tmp_path):
    from scripts.bsee.build_gulf_uptime import build

    # A separate well per bad field, plus one control with twelve real zeroes.
    cases = [
        (col, value) for col in (5, 6) for value in ("NULL", "", "NaN", "-1", "bad")
    ]
    template = (FIXTURE / "ogoradelimit.csv").read_text().splitlines()[0].split(",")
    for year in (2022, 2023, 2024):
        rows = []
        for i, (column, value) in enumerate([*cases, (6, "0")]):
            for month in range(1, 13):
                row = template.copy()
                row[8] = str(int(A) + i)
                row[2] = f"{year}{month:02}"
                row[3], row[5], row[6] = "0", "0", "0"
                if row[2] in ("202212", "202401"):
                    row[3], row[5] = "31", "1"
                if row[2] == "202307":
                    row[column] = value
                rows.append(",".join(row))
        with ZipFile(tmp_path / f"ogora{year}delimit.zip", "w") as archive:
            archive.writestr("part.txt", "\n".join(rows))
    for name, member in [
        ("BoreholeRawData", "mv_boreholes_all"),
        ("eWellEORRawData", "mv_eor_mainquery"),
    ]:
        with ZipFile(tmp_path / f"{name}.zip", "w") as archive:
            archive.write(FIXTURE / f"{member}.csv", f"{member}.txt")
    out = tmp_path / "results"
    build(tmp_path, out, years=np.arange(2022, 2025, dtype=np.int32))
    wells = pd.read_csv(out / "wells.csv")
    assert wells.missing_months.tolist() == [1] * len(cases) + [0]
    overall = pd.read_csv(out / "overall.csv").set_index("scenario")
    assert overall.loc["split_12m", "median_pct"] == pytest.approx(6200 / 427)
    annual = pd.read_csv(out / "annual.csv")
    assert annual.query("year == 2023 and scenario == 'split_12m'").wells.item() == len(
        cases
    )


def test_unknown_overlapping_interval_prevents_a_split():
    rows = [(A, "2022-12", 1, 0, 31), (A, "2024-01", 1, 0, 31)]
    rows += [(A, f"2023-{m:02}", 0, 0, 0) for m in range(1, 13)]
    rows.append((A, "2023-07", 0, np.nan, 0))
    wells, _, overall = analyse(rows)
    assert overall.set_index("scenario").loc[
        "split_12m", "median_pct"
    ] == pytest.approx(6200 / 427)
    assert wells.missing_months.item() == 1


@pytest.mark.parametrize("column", ["MON_O_PROD_VOL", "MON_G_PROD_VOL", "DAYS_ON_PROD"])
def test_only_real_nonnegative_measurements_or_numeric_text_count(column):
    from worldenergydata.bsee.analysis.gulf_uptime import well_months

    bad = [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "ns"),
        pd.Timedelta(0),
        np.datetime64("2023-01-01"),
        pd.Timestamp("2023-01-01"),
        0j,
        1 + 2j,
        np.inf,
        -1,
        "1x",
        '0"0',
        "",
    ]
    values = [*bad, np.int32(1), " 01 "]
    rows = [
        (A, date, int(column == "DAYS_ON_PROD"), 0, 1)
        for date in pd.date_range("2023-01", periods=len(values), freq="MS")
    ]
    prod, _, _ = inputs(rows, [], [])
    prod[column] = pd.Series(values, dtype=object)
    months = well_months(prod)
    assert months.missing.tolist() == [True] * len(bad) + [False, False]
    assert months.DAYS_ON_PROD.fillna(0).tolist() == [0] * len(bad) + [1, 1]
    prod[column] = pd.NA
    assert well_months(prod).missing.all()
    with pytest.raises(KeyError, match=column):
        well_months(prod.drop(columns=column))


def test_build_checks_years_before_opening_files(tmp_path):
    from scripts.bsee.build_gulf_uptime import build

    for years in (
        [],
        [2022, 2024],
        [2022, 2022],
        [2022, True],
        [np.timedelta64(2023, "ns")],
    ):
        with pytest.raises(ValueError, match="year"):
            build(tmp_path, tmp_path / "results", years=years)


def test_month_keys_must_be_complete_month_starts():
    from worldenergydata.bsee.analysis.gulf_uptime import well_months

    prod, _, _ = inputs([(A, "2023-01", 1, 0, 31)], [], [])
    for date in [
        pd.Timestamp("2023-01-01 12:00"),
        pd.NaT,
        True,
        "2023-01-01",
        np.timedelta64(0),
    ]:
        with pytest.raises(ValueError, match="month"):
            well_months(prod.assign(date=date))


@pytest.mark.parametrize("column", [5, 6, 3], ids=["oil", "gas", "days"])
def test_archive_rounding_cannot_confirm_zero_or_whole_days(tmp_path, column):
    from scripts.bsee.build_gulf_uptime import _year

    template = (FIXTURE / "ogoradelimit.csv").read_text().splitlines()[0].split(",")
    rows = []
    for month, value in enumerate(
        ["-1e-999", "1e-999", "0.0", "1.00000000000000001"], 1
    ):
        row = template.copy()
        row[2] = f"2026{month:02}"
        row[3], row[5], row[6] = "0", "0", "0"
        if column == 3:
            row[5] = "1"
        row[column] = value
        rows.append(",".join(row))
    path = tmp_path / "ogoradelimit.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("part.txt", "\n".join(rows))
    months = _year(path, np.int32(2026))
    assert months.missing.tolist() == [True, True, False, column == 3]


def test_invalid_inputs_are_refused_before_archive_or_calendar_work():
    from worldenergydata.bsee.analysis.gulf_uptime import well_months
    from worldenergydata.lower_tertiary.v30_reproducer import load_ogor_files

    prod, _, _ = inputs([(A, "2023-01", 1, 0, 31)], [], [])
    with pytest.raises(TypeError, match="DataFrame"):
        well_months(prod.to_dict("series"))
    for bad in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "ns"),
        pd.Timedelta(0),
        np.datetime64("2023-01-02"),
        pd.Timestamp("2023-01-02"),
        0j,
        1 + 2j,
        "invalid",
    ):
        with pytest.raises(TypeError, match="DataFrame"):
            well_months(bad)
        with pytest.raises(ValueError, match="API"):
            well_months(prod.assign(API_WELL_NUMBER=pd.Series([bad], dtype=object)))
        with pytest.raises(ValueError, match="month"):
            well_months(prod.assign(date=bad))
        with pytest.raises(TypeError, match="Path"):
            load_ogor_files([bad])
        with pytest.raises(ValueError, match="oil_policy"):
            load_ogor_files([], oil_policy=bad)
