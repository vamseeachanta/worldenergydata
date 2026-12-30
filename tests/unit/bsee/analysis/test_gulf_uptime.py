"""Hand-counted well calendars and a three-well slice of BSEE's 2026 files."""

from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

API = "API_WELL_NUMBER"
A, B, C, D = "177000000001", "177000000002", "177000000003", "177000000004"
FIXTURE = Path(__file__).resolve().parents[3] / "fixtures/bsee/gulf_uptime"


def analyse(rows, boreholes=(), reports=()):
    from worldenergydata.bsee.analysis.gulf_uptime import analyse as calculate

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
    return calculate(prod, bore, eor)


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
