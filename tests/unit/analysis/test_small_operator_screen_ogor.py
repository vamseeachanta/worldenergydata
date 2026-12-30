"""OGOR-A input bridge and top-row report for the small-operator screen.

Fixture ``fixtures/ogor_small_sample.csv`` is a fixed synthetic extract in the
headerless BSEE OGOR-A layout (19 columns). Operator names are fictional.
Expected values are worked by hand below; calendar days are 31, 29 and 31
for January to March 2024.

* Well ...001 (operator 00001, field XX001): two completions summed give
  310, 145, 62 bbl -> 10, 5, 2 bopd. An April row lies after the cutoff.
* Wells ...002 and ...003 (field XX001): 310, 290, 310 bbl -> 10 bopd flat.
  Well ...003 was reported by 00003 in January and by 00002 afterwards.
* Well ...004 (00002, field XX002): 310 bbl in January, then two reported
  zero months under product code U -> idle 2 months after 10 bopd.
* Well ...005 is a gas well (product G) and is not screened for oil.
* Well ...006 has no first production date -> excluded, missing vintage.

Well ...001 matches the worked example in the method document: deficit
1 - 2/10 = 0.8, decline excess 0.8, step excess 1 - 2/5 = 0.6, CV about 0.70,
so four signals at unit weight give score 4. Operator 00001 adds HHI 1 -> 5.
Operator 00002 supplies wells ...002, ...003, ...004 with scores 0, 0, 1:
mean 1/3; fields 2 and 1 give HHI (2/3)^2 + (1/3)^2 = 5/9; score 8/9.
"""

import datetime as dt
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.small_operator_screen.ogor_input import (
    read_ogor_csv,
    screen_data_from_ogor,
)
from worldenergydata.analysis.small_operator_screen.report import top_rows_markdown
from worldenergydata.analysis.small_operator_screen.screen import run_screen
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import load_ogor_bin

FIXTURE = Path(__file__).parent / "fixtures" / "ogor_small_sample.csv"


# Independent synthetic well records, separate from the OGOR-A extract.
WELL_DATES = {
    "608000000001": "20210301",
    "608000000002": "20200615",
    "608000000003": "20230101",
    "608000000004": "20200101",
}


def config():
    """Synthetic policy inputs; not field acceptance limits."""
    return {
        "as_of": "2024-03",
        "history_months": 3,
        "min_operator_wells": 1,
        "max_operator_wells": 10,
        "peer_group": {"vintage_years": 5, "depth_band_ft": None},
        "sensitivity_peer_group": {"vintage_years": 1, "depth_band_ft": None},
        "min_peers": 2,
        "thresholds": {
            "underperformance": 0.4,
            "decline": 0.3,
            "step_change": 0.3,
            "idle": 1,
            "erratic": 0.2,
        },
        "min_prior_rate_bopd": 1,
        "weights": {
            name: 1
            for name in (
                "underperformance",
                "decline",
                "step_change",
                "idle",
                "erratic",
            )
        },
        "concentration_weight": 1,
        "policy_source": "Synthetic arithmetic example in test docstrings, 2026",
        "validation": {"min_recall": 1, "max_false_positive_rate": 0},
    }


@pytest.fixture
def data():
    return screen_data_from_ogor(
        read_ogor_csv(FIXTURE), "2024-03", well_first_production_dates=WELL_DATES
    )


def test_wells_are_attributed_by_api_with_completions_summed(data):
    wells = {well["well_key"]: well for well in data["wells"]}
    assert sorted(wells) == [
        "608000000001",
        "608000000002",
        "608000000003",
        "608000000004",
        "608000000006",
    ]
    first = wells["608000000001"]
    assert [row["oil_bbl"] for row in first["production"]] == [310, 145, 62]
    assert [row["month"] for row in first["production"]] == [
        "2024-01",
        "2024-02",
        "2024-03",
    ]
    assert first["first_production_year"] == 2021
    assert first["field_key"] == "BSEE:XX001"
    assert first["production_basis"] == "well"
    assert first["depth_ft"] is None
    assert wells["608000000004"]["production"][1:] == [
        {"month": "2024-02", "oil_bbl": 0},
        {"month": "2024-03", "oil_bbl": 0},
    ]
    assert wells["608000000006"]["first_production_year"] is None


def test_registry_uses_operator_of_record_at_cutoff(data):
    registry = {row["operator_no"]: row for row in data["registry"]}
    assert sorted(registry) == ["00001", "00002"]
    assert registry["00002"]["well_count_total"] == 4
    assert registry["00002"]["operator_name"] == "OPERATOR BETA SYNTHETIC"
    wells = {well["well_key"]: well for well in data["wells"]}
    assert wells["608000000003"]["operator_no"] == "00002"


def test_screen_ranks_ogor_wells_and_operators_with_reasons(data):
    result = run_screen(data, config())
    wells = {row["well_key"]: row for row in result["wells"]}
    top = result["wells"][0]
    assert top["well_key"] == "608000000001"
    assert top["score"] == 4
    signals = top["signals"]
    assert math.isclose(signals["underperformance"]["value"], 0.8)
    assert signals["underperformance"]["observed"] == 2
    assert signals["underperformance"]["peer_median"] == 10
    assert math.isclose(signals["decline"]["value"], 0.8)
    assert math.isclose(signals["step_change"]["value"], 0.6)
    cv = math.sqrt(49 / 3) / (17 / 3)
    assert math.isclose(signals["erratic"]["value"], cv)
    idle = wells["608000000004"]["signals"]["idle"]
    assert idle["value"] == 2 and idle["prior_rate_bopd"] == 10
    assert wells["608000000004"]["rank"] == 2
    assert result["excluded"] == [
        {"well_key": "608000000006", "reason": "missing_field_or_vintage"}
    ]
    operators = {row["operator_no"]: row for row in result["operators"]}
    assert operators["00001"]["rank"] == 1
    assert math.isclose(operators["00001"]["score"], 5)
    assert math.isclose(operators["00002"]["concentration"]["hhi"], 5 / 9)
    assert math.isclose(operators["00002"]["score"], 1 / 3 + 5 / 9)
    # One-year vintage buckets separate 2020, 2021 and 2023 wells: no peers.
    assert (
        top["sensitivity"]["signals"]["underperformance"]["status"] == "NOT_EVALUATED"
    )


def test_wr627_example_dates_match_first_oil_and_restore_screen():
    root = Path(__file__).resolve().parents[3]
    policy = root / "examples/analysis/small_operator_screen_ogor_config.json"
    payload = json.loads(policy.read_text())
    raw = root / "data/economics/julia_life_to_date/raw"
    frame = read_ogor_csv(sorted(raw.glob("ogora20*.csv")))
    dates = payload.get("data", {}).get("well_first_production_dates", {})
    data = screen_data_from_ogor(
        frame, payload["config"]["as_of"], well_first_production_dates=dates
    )
    result = run_screen(data, payload["config"])
    assert len(result["wells"]) == 5
    assert result["excluded"] == []
    assert result["operators"][0]["score"] == 1
    for well in data["wells"]:
        api = well["well_key"]
        rows = frame[frame.API_WELL_NUMBER == api]
        assert set(rows.FIRST_PROD_DATE) - {""} == {dates[api]}
        first_oil = rows.loc[
            rows.MON_O_PROD_VOL.astype(int) > 0, "PRODUCTION_DATE"
        ].min()
        assert dates[api][:6] == first_oil


def test_operators_without_well_dates_have_no_rank():
    data = screen_data_from_ogor(read_ogor_csv(FIXTURE), "2024-03")
    result = run_screen(data, config())
    assert len(result["operators"]) == 2
    for row in result["operators"]:
        assert row["score"] is None
        assert row["rank"] is None
        assert row["sensitivity"]["rank"] is None
        assert row["sensitivity"]["rank_delta"] is None
    assert top_rows_markdown(result, 2, 2).count("| not ranked |") == 2


def test_report_lists_inputs_behind_top_rows(data):
    text = top_rows_markdown(run_screen(data, config()), wells=2, operators=2)
    assert "| 1 | 608000000001 | 00001 | BSEE:XX001 | 4 |" in text
    assert "0.80 ≥ 0.40 → +1 (own 2.00, peer median 10.00, n=2)" in text
    assert "2 ≥ 1 → +1 (prior 10.0 bopd)" in text
    assert "OPERATOR ALPHA SYNTHETIC" in text
    assert "608000000002" not in text  # only the top two wells are shown


def test_rejects_duplicate_completion_month(tmp_path):
    # PRO-140: an exact copy is dropped and counted; the same record with a
    # different volume is rejected.
    lines = FIXTURE.read_text().splitlines()
    copy = tmp_path / "dup.csv"
    copy.write_text("\n".join([*lines, lines[0]]) + "\n")
    assert screen_data_from_ogor(read_ogor_csv(copy), "2024-03") == (
        screen_data_from_ogor(read_ogor_csv(FIXTURE), "2024-03")
    )
    conflict = lines[0].replace('"000000155"', '"000000156"')
    copy.write_text("\n".join([*lines, conflict]) + "\n")
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        screen_data_from_ogor(read_ogor_csv(copy), "2024-03")


def test_command_line_builds_inputs_from_ogor(tmp_path):
    policy = tmp_path / "policy.json"
    policy.write_text(
        json.dumps(
            {"config": config(), "data": {"well_first_production_dates": WELL_DATES}}
        )
    )
    output, report = tmp_path / "out.json", tmp_path / "top.md"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "worldenergydata.analysis.small_operator_screen",
            "--input",
            str(policy),
            "--ogor-csv",
            str(FIXTURE),
            "--output",
            str(output),
            "--report",
            str(report),
            "--top",
            "3",
        ],
        check=False,
    )
    assert completed.returncode == 2  # no validation cases supplied
    assert json.loads(output.read_text())["wells"][0]["well_key"] == "608000000001"
    assert "608000000004" in report.read_text()


@pytest.mark.parametrize("reported", ["19900101", "20241201"])
def test_ogor_date_alone_cannot_establish_well_vintage(reported):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.API_WELL_NUMBER == "608000000001", "FIRST_PROD_DATE"] = reported
    data = screen_data_from_ogor(frame, "2024-03")
    assert data["wells"][0]["first_production_year"] is None
    data["validation_cases"] = [
        {"well_key": "608000000001", "known_good": True, "source": "synthetic"},
        {"well_key": "608000000002", "known_good": False, "source": "synthetic"},
    ]
    result = run_screen(data, config())
    assert result["coverage"]["peer_pool_wells"] == 0
    assert result["validation"]["status"] == "NOT_EVALUATED"


@pytest.mark.parametrize("reported", ["20240231", "202402", "2024bad!"])
def test_invalid_first_production_date_is_rejected(reported):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[0, "FIRST_PROD_DATE"] = reported
    with pytest.raises(ValueError, match="FIRST_PROD_DATE"):
        screen_data_from_ogor(frame, "2024-03")


@pytest.mark.parametrize("api", ["", pd.NA])
def test_unattributed_completion_cannot_disappear(api):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.MON_O_PROD_VOL == "000000062", "API_WELL_NUMBER"] = api
    with pytest.raises(ValueError, match="API_WELL_NUMBER"):
        screen_data_from_ogor(frame, "2024-03")


def test_missing_fields_do_not_create_peers():
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.BOEM_FIELD == "XX001", "BOEM_FIELD"] = pd.NA
    data = screen_data_from_ogor(frame, "2024-03")
    assert all(well["field_key"] is None for well in data["wells"][:3])
    for well in data["wells"]:
        well["first_production_year"] = 2021
    assert run_screen(data, config())["coverage"]["peer_pool_wells"] == 1


def test_field_markers_supply_no_evidence_alongside_real_codes(data):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[:4, "BOEM_FIELD"] = [None, np.nan, " NaT ", '"<NA>"', "null"]
    assert (
        screen_data_from_ogor(frame, "2024-03", well_first_production_dates=WELL_DATES)
        == data
    )


def test_field_code_requires_an_identifier_within_the_layout_width():
    frame = read_ogor_csv(FIXTURE)
    for invalid in (np.inf, 1.5, "XX0012345", "XX\x0001"):
        with pytest.raises(ValueError, match="BOEM_FIELD"):
            screen_data_from_ogor(frame.assign(BOEM_FIELD=invalid), "2024-03")
    for code in ("XX001234", np.int32(123)):
        data = screen_data_from_ogor(frame.assign(BOEM_FIELD=code), "2024-03")
        assert data["wells"][0]["field_key"] == f"BSEE:{code}"


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_latest_operators_are_rejected_in_either_order(reverse):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.MON_O_PROD_VOL == "000000062", "OPERATOR_NUM"] = "00002"
    with pytest.raises(ValueError, match="conflicting operators"):
        screen_data_from_ogor(frame.iloc[::-1] if reverse else frame, "2024-03")


@pytest.mark.parametrize("operator", ["00000", "0000X", "100000", pd.NA])
def test_invalid_operator_cannot_enter_registry(operator):
    frame = read_ogor_csv(FIXTURE)
    frame["OPERATOR_NUM"] = operator
    with pytest.raises(ValueError, match="OPERATOR_NUM"):
        screen_data_from_ogor(frame, "2024-03")


@pytest.mark.parametrize("month", ["202400", "202413"])
def test_impossible_month_cannot_hide_a_completion(month):
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.MON_O_PROD_VOL == "000000062", "PRODUCTION_DATE"] = month
    with pytest.raises(ValueError, match="month"):
        screen_data_from_ogor(frame, "2024-03")


@pytest.mark.parametrize("cutoff", ["2024-3", "2024-13", "202403"])
def test_invalid_cutoff_cannot_admit_future_production(cutoff):
    with pytest.raises(ValueError, match="month"):
        screen_data_from_ogor(read_ogor_csv(FIXTURE), cutoff)


def test_production_before_verified_vintage_cannot_create_a_validation_pass():
    api = "608000000001"
    frame = read_ogor_csv(FIXTURE)
    frame.loc[frame.API_WELL_NUMBER == api, "FIRST_PROD_DATE"] = "20190101"
    early = frame.iloc[[0]].assign(PRODUCTION_DATE="201912", DAYS_ON_PROD="31")
    frame = pd.concat([frame, early], ignore_index=True)
    cases = [
        {"well_key": api, "known_good": True, "source": "synthetic positive"},
        {
            "well_key": "608000000002",
            "known_good": False,
            "source": "synthetic control",
        },
    ]
    data = screen_data_from_ogor(
        frame, "2024-03", well_first_production_dates=WELL_DATES
    )
    result = run_screen({**data, "validation_cases": cases}, config())
    assert result["validation"]["status"] == "NOT_EVALUATED"
    assert api in result["validation"]["unevaluated_cases"]
    assert {"well_key": api, "reason": "missing_field_or_vintage"} in result["excluded"]
    assert data["wells"][0]["production"][0] == {"month": "2019-12", "oil_bbl": 155}

    # 2019 // 5 = 403. The two possible peers are in 2020 // 5 = 404.
    corrected = screen_data_from_ogor(
        frame, "2024-03", well_first_production_dates={**WELL_DATES, api: "20191201"}
    )
    result = run_screen({**corrected, "validation_cases": cases}, config())
    well = next(row for row in result["wells"] if row["well_key"] == api)
    assert well["peer_group"][1] == 403
    assert well["signals"]["underperformance"]["peer_count"] == 0
    assert well["score"] == 0
    assert result["validation"]["status"] == "NOT_EVALUATED"


@pytest.mark.parametrize("api", ["6080000000", "60800000000100"])
@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_api_lengths_cannot_split_production_history(api, reverse):
    frame = read_ogor_csv(FIXTURE)
    early = frame.iloc[[0]].assign(
        PRODUCTION_DATE="201912", DAYS_ON_PROD="31", API_WELL_NUMBER=api
    )
    rows = pd.concat([frame, early], ignore_index=True)
    with pytest.raises(ValueError, match="API_WELL_NUMBER"):
        screen_data_from_ogor(
            rows.iloc[::-1] if reverse else rows,
            "2024-03",
            well_first_production_dates=WELL_DATES,
        )


@pytest.mark.parametrize("api", ["6080000000", "60800000000100"])
def test_well_dates_require_ogor_api_length(api):
    with pytest.raises(ValueError, match="API_WELL_NUMBER"):
        screen_data_from_ogor(
            read_ogor_csv(FIXTURE),
            "2024-03",
            well_first_production_dates={**WELL_DATES, api: "20191201"},
        )


@pytest.mark.parametrize("count", [6, None])
def test_binary_loader_matches_text_with_inferred_numeric_columns(tmp_path, count):
    path = tmp_path / "ogor.bin"
    pd.read_csv(FIXTURE, header=None, nrows=count).to_pickle(path)
    rows = load_ogor_bin(path)
    expected = read_ogor_csv(FIXTURE).iloc[:count]
    assert screen_data_from_ogor(
        rows, "2024-03", well_first_production_dates=WELL_DATES
    ) == screen_data_from_ogor(
        expected, "2024-03", well_first_production_dates=WELL_DATES
    )


def test_numeric_operator_and_date_require_integral_values():
    frame = read_ogor_csv(FIXTURE)
    frame["FIRST_PROD_DATE"] = np.nan
    frame.at[4, "OPERATOR_NUM"] = np.int32(1)
    frame.at[5, "OPERATOR_NUM"] = 1.0
    dates = {"608000000001": np.float64(20210301)}
    data = screen_data_from_ogor(frame, "2024-03", well_first_production_dates=dates)
    assert data["wells"][0]["first_production_year"] == 2021
    assert data["wells"][0]["operator_no"] == "00001"
    frame["OPERATOR_NUM"] = 99999.0
    assert (
        screen_data_from_ogor(frame, "2024-03")["registry"][0]["operator_no"] == "99999"
    )
    for bad in (0, -1, 1.5, 100000, np.nan, np.inf, None, "1", "00001.0"):
        with pytest.raises(ValueError, match="OPERATOR_NUM"):
            screen_data_from_ogor(frame.assign(OPERATOR_NUM=bad), "2024-03")
    for bad in (20210301.5, 20210229.0, np.inf, "20210301.0"):
        with pytest.raises(ValueError, match="FIRST_PROD_DATE"):
            screen_data_from_ogor(frame.assign(FIRST_PROD_DATE=bad), "2024-03")


@pytest.mark.parametrize("column", ["MON_O_PROD_VOL", "MON_G_PROD_VOL"])
def test_positive_completion_bounds_vintage_even_with_missing_monthly_total(column):
    frame = read_ogor_csv(FIXTURE)
    frame["FIRST_PROD_DATE"] = np.nan
    frame["MON_O_PROD_VOL"] = np.nan
    frame[column] = frame[column].astype(object)
    frame.at[0, column] = np.int32(155)
    dates = {"608000000001": np.int32(20240201)}
    for rows in (frame, frame.iloc[::-1]):
        data = screen_data_from_ogor(rows, "2024-03", well_first_production_dates=dates)
        assert data["wells"][0]["production"][0]["oil_bbl"] is None
        assert data["wells"][0]["first_production_year"] is None


def test_well_vintage_uses_verified_date_through_cutoff():
    frame = read_ogor_csv(FIXTURE)
    frame["FIRST_PROD_DATE"] = "19900101"
    # A zero in January does not date the well. February's first positive
    # volume permits any day that month, but rules out even March 1.
    frame.loc[frame.PRODUCTION_DATE == "202401", "MON_O_PROD_VOL"] = "0"
    for verified, expected in [
        ("20210301", 2021),
        ("20240229", 2024),
        ("20240301", None),
        ("20241201", None),
        (None, None),
        (np.nan, None),
        ("", None),
    ]:
        data = screen_data_from_ogor(
            frame, "2024-03", well_first_production_dates={"608000000001": verified}
        )
        assert data["wells"][0]["first_production_year"] == expected, verified

    # Without observed production, the cutoff itself still limits the date.
    frame["MON_O_PROD_VOL"] = np.nan
    for verified, expected in [(np.int32(20240331), 2024), ("20240401", None)]:
        data = screen_data_from_ogor(
            frame, "2024-03", well_first_production_dates={"608000000001": verified}
        )
        assert data["wells"][0]["first_production_year"] == expected, verified


def test_ogor_rejects_malformed_screen_inputs():
    frame = read_ogor_csv(FIXTURE)
    invalid_scalars = (
        True,
        np.bool_(False),
        np.ma.masked,
        np.timedelta64(20210301, "D"),
        dt.timedelta(days=1),
        dt.datetime(2021, 3, 1),
        np.datetime64("2021-03-01"),
        1 + 0j,
    )
    for value in (*invalid_scalars, '2021"0301'):
        with pytest.raises(ValueError):
            screen_data_from_ogor(
                frame, "2024-03", well_first_production_dates={"608000000001": value}
            )
        for column in (
            "MON_O_PROD_VOL",
            "MON_G_PROD_VOL",
            "API_WELL_NUMBER",
            "FIRST_PROD_DATE",
            "OPERATOR_NUM",
            "PRODUCT_CODE",
            "BOEM_FIELD",
        ):
            invalid = frame.copy()
            invalid.at[4, column] = value
            with pytest.raises(ValueError):
                screen_data_from_ogor(invalid, "2024-03")
    for value in (*invalid_scalars, None, np.nan, " ", "bad\x00text"):
        with pytest.raises(ValueError):
            screen_data_from_ogor(value, "2024-03")
        with pytest.raises(ValueError):
            screen_data_from_ogor(frame, value)
        with pytest.raises(ValueError):
            screen_data_from_ogor(frame, "2024-03", source=value)
        with pytest.raises(ValueError):
            screen_data_from_ogor(frame, "2024-03", products=(value,))
        if value is not None:
            with pytest.raises(ValueError):
                screen_data_from_ogor(
                    frame, "2024-03", well_first_production_dates=value
                )
        if value is not np.ma.masked:  # A masked constant cannot be a dict key.
            with pytest.raises(ValueError):
                screen_data_from_ogor(
                    frame, "2024-03", well_first_production_dates={value: "20210301"}
                )


def test_earlier_operator_conflict_does_not_override_latest_month():
    frame = read_ogor_csv(FIXTURE)
    frame.loc[0, "OPERATOR_NUM"] = "00003"
    for rows in (frame, frame.iloc[::-1]):
        assert (
            screen_data_from_ogor(rows, "2024-03")["wells"][0]["operator_no"] == "00001"
        )
