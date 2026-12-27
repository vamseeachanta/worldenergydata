"""EIA against DOE wind capacity: the late-date rule, the stored lists and the hand sums."""

import csv
import json
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.wind import capacity_gap as cg

DATA = Path(__file__).resolve().parents[3] / "data" / "modules" / "wind"


def read(name):
    with (DATA / name).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def units(*rows):
    cols = ["plant", "name", "state", "mw", "year", "month", "retired"]
    return pd.DataFrame(rows, columns=cols)


def turbines(*rows):
    return pd.DataFrame(rows, columns=["eia_id", "p_year", "t_cap"])


def test_late_project_counts_the_smaller_capacity():
    u = units((1, "A", "TX", 100.0, 2021, 3, None))
    t = turbines((1, 2020, 60_000), (1, 2020, 30_000), (1, 2021, 10_000))
    (row,) = cg.late_projects(u, t, 2020).to_dict("records")
    # Two turbines by 2020: 60 + 30 = 90 MW, below EIA's 100 MW.
    assert (row["counted_mw"], row["eia_in_service"]) == (90.0, "2021-03")
    # By 2021 EIA has it in service, so there is nothing to count.
    assert cg.late_projects(u, t, 2021).empty


@pytest.mark.parametrize(
    "unit, cap_kw",
    [
        ((1, "already in service", "TX", 100.0, 2019, 3, None), 100_000),
        ((1, "rebuilt, has a retired unit", "TX", 100.0, 2021, 3, 2020), 100_000),
        ((1, "below 5 MW", "TX", 100.0, 2021, 3, None), 4_000),
        ((2, "no USWTDB match", "TX", 100.0, 2021, 3, None), 100_000),
    ],
)
def test_rows_the_rule_leaves_out(unit, cap_kw):
    assert cg.late_projects(units(unit), turbines((1, 2020, cap_kw)), 2020).empty


def test_stored_sums_and_findings():
    years = {int(r["year"]): r for r in read(cg.BY_YEAR)}
    assert tuple(years) == cg.GAP_YEARS
    projects = pd.read_csv(DATA / cg.PROJECTS)
    series = pd.read_csv(DATA / cg.SERIES, index_col="year")
    again = cg.gap_by_year(series, projects).astype({"year": int})
    stored = pd.read_csv(DATA / cg.BY_YEAR)
    pd.testing.assert_frame_equal(again, stored, check_dtype=False)
    # 2005 by hand: 120.6 + 64.5 + 7.5 = 192.6; 9,046.0 - 8,756.1 = 289.9; 289.9 - 192.6 = 97.3.
    assert float(years[2005]["later_mw"]) == pytest.approx(192.6)
    assert float(years[2005]["left_mw"]) == pytest.approx(97.3)
    assert years[2000]["finding"] == "not established"
    assert {years[y]["finding"] for y in (2001, 2005)} == {"partly explained"}
    for y in (2020, 2021, 2022, 2023):
        assert abs(float(years[y]["left_pct_of_doe"])) < 1


def test_stored_uswtdb_capacity_matches_the_archive():
    standing = cg.read_uswtdb(DATA / "uswtdbCSV.zip").dropna(subset=["eia_id"])
    for r in read(cg.PROJECTS):
        if not r["uswtdb_mw_by_year_end"]:
            assert int(r["year"]) < 2020
            continue
        mine = standing[
            (standing["eia_id"] == int(r["eia_plant_code"]))
            & (standing["p_year"] <= int(r["year"]))
        ]
        mw = mine["t_cap"].sum() / 1000
        assert mw == pytest.approx(float(r["uswtdb_mw_by_year_end"]))
        assert float(r["counted_mw"]) == pytest.approx(min(mw, float(r["eia_mw"])))


def test_every_project_is_later_in_eia_and_says_what_eia_said():
    rows = read(cg.PROJECTS)
    assert len(rows) == 40
    for r in rows:
        assert int(r["eia_in_service"][:4]) > int(r["year"])
        assert r["eia_file_at_the_time"]
    in_2020 = [r for r in rows if r["year"] == "2020"]
    assert len(in_2020) == 13
    assert all(
        r["eia_file_at_the_time"].startswith("Planned tab, December 2020")
        for r in in_2020
    )


def test_main_table_explanations_follow_the_gap_table():
    gap = {r["year"]: r for r in read(cg.BY_YEAR)}
    flagged = [r for r in read(cg.SERIES) if r["above_1_pct"] == "true"]
    assert {r["year"] for r in flagged} == set(gap)
    for r in flagged:
        if gap[r["year"]]["finding"] == "not established":
            assert r["explanation"].startswith("Not established")
        else:
            assert f"{float(gap[r['year']]['left_mw']):,.1f} MW" in r["explanation"]


@pytest.mark.parametrize(
    "stem", ["us_wind_capacity_gap_projects", "us_wind_capacity_gap_by_year"]
)
def test_sidecars(stem):
    side = json.loads((DATA / f"{stem}.json").read_text(encoding="utf-8"))
    rows = read(f"{stem}.csv")
    assert side["row_count"] == len(rows)
    assert side["columns"] == list(rows[0])
    for s in side["sources"]:
        assert s["url"].startswith("https://") and s["licence_or_terms"]
        assert len(s["sha256"]) == 64


@pytest.mark.parametrize("year,month", [(None, 3), (2021, None)])
def test_incomplete_operating_date_cannot_establish_late_service(year, month):
    u = units((1, "A", "TX", 50, 2021, 3, None), (1, "A", "TX", 50, year, month, None))
    with pytest.raises(ValueError, match="operating"):
        cg.late_projects(u, turbines((1, 2020, 100_000)), 2020)


def gap_2020(projects, doe=120_000, eia=118_625):
    series = pd.DataFrame(
        {"doe_total_mw": doe, "eia_total_mw": eia}, index=cg.GAP_YEARS
    )
    return cg.gap_by_year(series, projects).set_index("year").loc[2020]


def test_late_capacity_keeps_precision_at_one_percent():
    u = units((1, "A", "TX", 10, 2021, 3, None))
    projects = cg.late_projects(u, turbines(*[(1, 2020, 1660)] * 6), 2020)
    # 1210 - 9.96 = 1200.04 MW, just over 1% of 120,000 MW.
    assert gap_2020(projects, eia=118_790)["finding"] == "partly explained"
    assert projects.iloc[0]["counted_mw"] == pytest.approx(9.96)


@pytest.mark.parametrize("missing", ["turbine", "unit"])
def test_missing_capacity_is_not_a_partial_total(missing):
    mw = None if missing == "unit" else 2.5
    kw = None if missing == "turbine" else 2500
    u = units((1, "A", "TX", 97.5, 2021, 3, None), (1, "A", "TX", mw, 2021, 3, None))
    t = turbines(*[(1, 2020, 2500)] * 39, (1, 2020, kw))
    with pytest.raises(ValueError, match="capacity"):
        cg.late_projects(u, t, 2020)


def test_duplicate_plant_in_year_cannot_explain_gap():
    project = dict(year=2020, eia_plant_code=1, counted_mw=100)
    assert gap_2020(pd.DataFrame([project]))["finding"] == "partly explained"
    with pytest.raises(ValueError, match="Duplicate"):
        gap_2020(pd.DataFrame([project, project]))


@pytest.mark.parametrize(
    "doe,eia,mw",
    [
        (0, 121_050, 100),
        (120_000, float("inf"), 100),
        (120_000, 121_050, -100),
        (120_000, 121_050, float("nan")),
        (120_000, 121_050, 0),
    ],
)
def test_invalid_mw_has_no_finding(doe, eia, mw):
    projects = pd.DataFrame(
        {"year": [2020, 2020], "eia_plant_code": [1, 2], "counted_mw": [200, mw]}
    )
    with pytest.raises(ValueError, match="MW"):
        gap_2020(projects, doe, eia)
