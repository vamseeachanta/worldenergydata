"""Synthetic, offline checks for the interventions example's data steps.

The verifier test copies the delivered output tables to a temporary
directory; no test reads raw archives or the network.
"""

import hashlib
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/bsee/interventions_by_depth"
sys.path.insert(0, str(EXAMPLE))
from count_interventions import (
    BANDS,
    attach_depth,
    band_from_feet,
    classify_operation,
    dedupe_permits,
    full_year_average,
    gulf_only,
    normalize_api,
    rate_per_100,
    standing_wells,
)
from estimate_costs import estimate, event_cost


@pytest.mark.parametrize(
    "metres,expected",
    [(0, 0), (99.999, 0), (100, 1), (499.999, 1), (500, 2), (1499.999, 2), (1500, 3)],
)
def test_band_edges(metres, expected):
    assert band_from_feet(metres / 0.3048) == BANDS[expected]


def test_conversion_and_unknown():
    assert band_from_feet(1000) == BANDS[1]
    for value in [None, -1, float("nan"), float("inf")]:
        assert band_from_feet(value) == "no depth"


def test_api_and_fallback():
    assert normalize_api(
        pd.Series([608174087500.0, " 6081740875 ", None])
    ).tolist() == ["608174087500", "6081740875", ""]
    bore = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608174087500", "608174087501"],
            "WATER_DEPTH": [1000, 1000],
        }
    )
    result = attach_depth(
        pd.DataFrame(
            {"API_WELL_NUMBER": ["608174087599", "608174087500", "999999999999"]}
        ),
        bore,
    )
    assert result.band.tolist() == [BANDS[1], BANDS[1], "no depth"]
    assert result.depth_join.tolist() == ["api10", "api12", "missing"]
    bore.loc[1, "WATER_DEPTH"] = 2000
    assert (
        attach_depth(
            pd.DataFrame({"API_WELL_NUMBER": ["608174087599"]}), bore
        ).band.iloc[0]
        == "no depth"
    )


def test_region_precedence():
    bore = pd.DataFrame(
        {"API_WELL_NUMBER": ["608174087500", "301234567800"], "REGION_CODE": ["G", "P"]}
    )
    f = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608174087599", "301234567800", "", ""],
            "SURF_LEASE_NUM": ["", "G12345", "G12345", "P12345"],
        }
    )
    assert gulf_only(f, bore).region.tolist() == ["G", "P", "G", "unknown"]


def test_dedupe_and_conflict():
    f = pd.DataFrame(
        {
            "SN_APM": ["1", "1", "2"],
            "API_WELL_NUMBER": ["a", "a", "b"],
            "ACC_STATUS_DATE": ["1/1/2025"] * 3,
            "APM_OP_CD": ["WORKOVER"] * 3,
        }
    )
    assert len(dedupe_permits(f)) == 2
    f.loc[1, "APM_OP_CD"] = "ENHANCE"
    with pytest.raises(ValueError, match="conflicting"):
        dedupe_permits(f)


@pytest.mark.parametrize(
    "code,subcodes,group",
    [
        ("WORKOVER", set(), "workover and recompletion"),
        ("COMP", {"ZONE"}, "workover and recompletion"),
        ("COMP", {"INITCOMP"}, "initial completion excluded"),
        ("ENHANCE", {"ACIDIZE"}, "production enhancement"),
        ("ABANDON", {"TEMPABAN"}, "temporary abandonment"),
        ("ABANDON", {"PERMABAN", "TEMPABAN"}, "permanent abandonment"),
        ("ABANDON", set(), "abandonment unspecified"),
        ("OTHER", set(), "other well work"),
        ("ABANDON", {"PLUGBACK"}, "new hole excluded"),
        ("SIDETRACK", set(), "new hole excluded"),
        ("BYPASS", set(), "new hole excluded"),
        ("DEEPEN", set(), "new hole excluded"),
    ],
)
def test_mapping(code, subcodes, group):
    assert classify_operation(code, subcodes) == group


def test_new_hole_narratives_and_false_positives():
    assert (
        classify_operation("OTHER", set(), "Deepening of original batch set well")
        == "new hole excluded"
    )
    assert (
        classify_operation(
            "OTHER",
            set(),
            "APM in lieu of Application for Permit to Drill to sidetrack",
        )
        == "new hole excluded"
    )
    assert (
        classify_operation(
            "ABANDON", {"TEMPABAN"}, "TA now, deepen under a subsequent permit"
        )
        == "temporary abandonment"
    )
    assert (
        classify_operation("ENHANCE", set(), "deepen gas lift injection point")
        == "production enhancement"
    )
    assert (
        classify_operation("OTHER", set(), "bypass scale obstruction")
        == "other well work"
    )


@pytest.mark.parametrize(
    "code,subcodes,narrative,group",
    [
        # Future drilling under another permit: the current permit is the TA/PA.
        (
            "ABANDON",
            {"TEMPABAN"},
            "Temporarily abandon now; drill a new sidetrack under a subsequent permit.",
            "temporary abandonment",
        ),
        (
            "ABANDON",
            {"TEMPABAN"},
            "TA well. Future plans: drill sidetrack in 2027.",
            "temporary abandonment",
        ),
        (
            "ABANDON",
            {"TEMPABAN"},
            "TA the wellbore. Will drill a bypass under a separate APD.",
            "temporary abandonment",
        ),
        (
            "ABANDON",
            {"TEMPABAN"},
            "Set plugs; drilling a new sidetrack at a later date.",
            "temporary abandonment",
        ),
        # Negated drilling.
        (
            "ABANDON",
            {"TEMPABAN"},
            "Do not drill a new sidetrack. Temporarily abandon the well.",
            "temporary abandonment",
        ),
        (
            "ABANDON",
            {"PERMABAN"},
            "Permanently abandon; operator will not drill a sidetrack.",
            "permanent abandonment",
        ),
        (
            "ABANDON",
            {"PERMABAN"},
            "Permanently abandon without drilling a bypass.",
            "permanent abandonment",
        ),
        (
            "ABANDON",
            set(),
            "No plans to drill a sidetrack; abandon the wellbore.",
            "abandonment unspecified",
        ),
        # Line-wrapped descriptions keep their negation and future context.
        (
            "ABANDON",
            {"TEMPABAN"},
            "Do not\ndrill a new\nsidetrack.\nTemporarily abandon.",
            "temporary abandonment",
        ),
        (
            "ABANDON",
            {"TEMPABAN"},
            "TA now; drill a new sidetrack under a\nsubsequent permit.",
            "temporary abandonment",
        ),
        ("OTHER", set(), "Deepen under a future permit.", "other well work"),
    ],
)
def test_negated_or_future_drilling_keeps_structured_codes(
    code, subcodes, narrative, group
):
    assert classify_operation(code, subcodes, narrative) == group


@pytest.mark.parametrize(
    "code,subcodes,narrative",
    [
        ("ABANDON", {"TEMPABAN"}, "Abandon lower bore and drill a new sidetrack."),
        ("ABANDON", {"PERMABAN"}, "Plug back; drilling a bypass from 9,800 ft."),
        ("ABANDON", {"TEMPABAN"}, "APM for Sidetrack"),
        ("ENHANCE", set(), "Well was inadvertently sidetrack during milling."),
        # One negated clause does not hide a current one.
        (
            "ABANDON",
            {"TEMPABAN"},
            "Do not drill a bypass. Drill a new sidetrack from 10,000 ft.",
        ),
        ("ABANDON", {"TEMPABAN"}, "Drill a new\nsidetrack from the 9-5/8 in. casing."),
        # Past narration is not deferral.
        (
            "ABANDON",
            {"PERMABAN"},
            "Hole had closed up and we subsequently started drilling a bypass hole.",
        ),
        # Another document filed alongside does not defer the current work.
        ("OTHER", set(), "Reenter and deepen well. Separate paper APD also submitted."),
    ],
)
def test_current_drilling_narratives_remain_excluded(code, subcodes, narrative):
    assert classify_operation(code, subcodes, narrative) == "new hole excluded"


def test_exclusion_basis_names_every_new_hole_route():
    from count_interventions import exclusion_basis

    assert exclusion_basis("ABANDON", {"PLUGBACK"}, "") == "PLUGBACK subcode"
    assert exclusion_basis("SIDETRACK", set(), "") == "primary new-hole code"
    assert (
        exclusion_basis("ABANDON", {"TEMPABAN"}, "Drill a new sidetrack.")
        == "explicit new-hole narrative"
    )
    assert (
        exclusion_basis("ABANDON", {"TEMPABAN"}, "Do not drill a new sidetrack.")
        == "included"
    )
    assert exclusion_basis("COMP", set(), "") == "completion without ZONE"
    assert exclusion_basis("WORKOVER", set(), "") == "included"


def test_standing_wells_at_start_of_year():
    b = pd.DataFrame(
        {
            "API_WELL_NUMBER": [
                "608000000100",
                "608000000101",
                "608000000200",
                "608000000300",
                "608000000400",
            ],
            "WELL_NAME_SUFFIX": [
                "ST00BP00",
                "ST01BP00",
                "ST00BP00",
                "ST00BP00",
                "ST00BP00",
            ],
            "WELL_SPUD_DATE": [
                "1/1/2020",
                "1/1/2020",
                "1/1/2026",
                "1/1/2020",
                "1/1/2020",
            ],
            "BOREHOLE_STAT_CD": ["COM", "COM", "COM", "PA", "PA"],
            "BOREHOLE_STAT_DT": ["1/1/2020"] * 3 + ["12/31/2025", "1/1/2026"],
            "WATER_DEPTH": [100] * 5,
            "REGION_CODE": ["G"] * 5,
        }
    )
    assert standing_wells(b, [2025]).standing_wells.sum() == 3
    assert standing_wells(b, [2026]).standing_wells.sum() == 2


def test_rate_zero_is_missing():
    assert rate_per_100(5, 20) == 25
    assert pd.isna(rate_per_100(5, 0))


def test_inventory_duplicate_original_suffix_and_snapshot_cutoff():
    b = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608000000100", "608000000170", "608000000200"],
            "WELL_NAME_SUFFIX": ["ST00BP00"] * 3,
            "WELL_SPUD_DATE": ["1/1/2020", "1/1/2021", "12/1/2026"],
            "BOREHOLE_STAT_CD": ["COM"] * 3,
            "BOREHOLE_STAT_DT": [""] * 3,
            "WATER_DEPTH": [100] * 3,
            "REGION_CODE": ["G"] * 3,
        }
    )
    assert standing_wells(b, [2026], as_of="2026-11-12").standing_wells.sum() == 1


def test_cost_and_mobilisation():
    assert event_cost(100, 5, 200) == 700
    assert [
        event_cost(r, d, m) for r, d, m in [(100, 2, 0), (200, 3, 10), (300, 4, 20)]
    ] == [200, 610, 1220]
    with pytest.raises(ValueError):
        event_cost(-1, 5, 0)


def test_partial_never_in_average():
    f = pd.DataFrame({"year": [2024, 2025, 2026], "count": [10, 20, 1000]})
    assert full_year_average(f, "count", 2025) == 15


def well_bores(statuses, status_dates, spuds=None):
    return pd.DataFrame(
        {
            "API_WELL_NUMBER": [f"6080000001{i:02d}" for i in range(len(statuses))],
            "WELL_NAME_SUFFIX": ["ST00BP00"] + ["ST01BP00"] * (len(statuses) - 1),
            "WELL_SPUD_DATE": spuds or ["2020-01-01"] * len(statuses),
            "BOREHOLE_STAT_CD": statuses,
            "BOREHOLE_STAT_DT": status_dates,
            "WATER_DEPTH": [100] * len(statuses),
            "REGION_CODE": ["G"] * len(statuses),
        }
    )


def test_superseded_original_with_abandoned_sidetrack():
    b = well_bores(["ST", "PA"], ["2021-01-01", "2025-06-01"])
    assert standing_wells(b, [2025]).standing_wells.sum() == 1
    assert standing_wells(b, [2026]).standing_wells.sum() == 0
    assert standing_wells(b, [2025], at="year_end").standing_wells.sum() == 0


def test_superseded_original_with_live_sidetrack():
    b = well_bores(["ST", "COM"], ["2021-01-01", "2022-01-01"])
    assert standing_wells(b, [2026]).standing_wells.sum() == 1


def test_cancelled_bore_ignored_in_status_and_first_spud():
    b = well_bores(["CNL", "PA"], ["", "2025-06-01"], ["2000-01-01", "2020-01-01"])
    assert standing_wells(b, [2010]).standing_wells.sum() == 0
    assert standing_wells(b, [2026]).standing_wells.sum() == 0
    assert standing_wells(b.iloc[:1], [2025]).standing_wells.sum() == 0


@pytest.mark.parametrize(
    "statuses, dates_", [(["ST", "BP"], ["", ""]), (["ST", "PA"], ["2021-01-01", ""])]
)
def test_unresolved_terminal_status_kept_and_counted(statuses, dates_):
    f = standing_wells(well_bores(statuses, dates_), [2026])
    assert f.standing_wells.sum() == 1
    assert f.assumed_standing.sum() == 1


def test_all_terminal_bores_must_be_abandoned_and_dates_inclusive():
    b = well_bores(["ST", "PA", "PA"], ["2020-01-01", "2024-01-01", "2026-01-01"])
    assert standing_wells(b, [2025]).standing_wells.sum() == 1
    assert standing_wells(b, [2026]).standing_wells.sum() == 0


def test_unit_type_mapping():
    from count_interventions import unit_category

    assert unit_category("DS", "DRILLSHIP", "1") == "drillship / semisubmersible"
    assert unit_category("SD", "SEMI", "2") == "drillship / semisubmersible"
    assert unit_category("CT", "COILED TUBING", "3") == "coiled tubing"
    assert unit_category("SB", "SNUBBING", "4") == "hydraulic workover / snubbing"
    assert unit_category("NR", "NON RIG PA", "5") == "non-rig operation (recorded)"
    assert unit_category("", "", "") == "none named"
    assert unit_category("UNKNOWN", "UNKNOWN RIG", "6") == "other"
    assert unit_category("", "", "999") == "other"


@pytest.mark.parametrize(
    "scenario_id,case,expected",
    [
        ("platform_casing_work", "low_usd", 554454),  # 68,424 x 7 + 75,486 = 554,454
        ("platform_rigless_pa", "low_usd", 269076),  # 64,530 x 3 + 75,486 = 269,076
        ("subsea_work", "low_usd", 4722200),  # 674,600 x 7 + 0 = 4,722,200
        ("deep_platform_pa", "high_usd", 1374570),  # Table 8-4, 5,000 ft
    ],
)
def test_real_cost_literals_from_yaml(scenario_id, case, expected):
    basis = yaml.safe_load((EXAMPLE / "cost_basis.yml").read_text(encoding="utf-8"))
    assert estimate(basis).set_index("scenario_id").loc[scenario_id, case] == expected


def test_deep_platform_work_is_unpriced():
    basis = yaml.safe_load((EXAMPLE / "cost_basis.yml").read_text(encoding="utf-8"))
    row = estimate(basis).set_index("scenario_id").loc["deep_platform_work"]
    assert pd.isna(row.low_usd)
    assert row.pricing_method == "not priced"


@pytest.fixture
def output_copy(tmp_path):
    out = tmp_path / "output"
    shutil.copytree(EXAMPLE / "output", out)
    return out


def summary_of(out):
    return json.loads((out / "summary.json").read_text(encoding="utf-8"))


def test_verifier_passes_on_the_delivered_outputs(output_copy):
    import verify_outputs

    (output_copy / "verification.json").unlink()
    verify_outputs.verify(output_copy)
    receipt = json.loads((output_copy / "verification.json").read_text())
    assert len(receipt["checks"]) == 16


def test_full_year_bounds_follow_feed_start_and_file_date():
    from count_interventions import full_year_bounds

    approvals = pd.to_datetime(pd.Series(["2004-04-02", "2004-05-01", "2026-11-10"]))
    assert full_year_bounds(approvals, date(2026, 11, 13)) == (2005, 2025)
    january = pd.to_datetime(pd.Series(["2004-01-05"]))
    assert full_year_bounds(january, date(2026, 12, 31)) == (2004, 2026)


def test_download_snapshot_name_is_validated_before_any_request():
    import download_data

    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        download_data.main(["--snapshot", "13-11-2026"])


@pytest.mark.parametrize("eor", ["omitted", "failed"])
def test_unverified_eor_archive_is_never_read(tmp_path, eor):
    import count_interventions

    from tests.unit.bsee import interventions_archives as fixture

    # The EOR archive is on disk and carries a YES subsea flag, but its
    # manifest receipt is missing or failed, so its bytes are not verified.
    data = fixture.build(tmp_path / "2026-11-13", eor=eor)
    out = tmp_path / "output"
    summary = count_interventions.run(data, out)
    assert summary["status"] == "insufficient inputs"
    assert fixture.EOR in summary["unavailable"]
    for name in ["subsea_completion_shares", "eor_by_year_band", "unit_type_shares"]:
        assert not (out / f"{name}.csv").exists(), name


def test_verified_eor_archive_supplies_the_subsea_flag(tmp_path):
    import count_interventions

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "2026-11-13")
    out = tmp_path / "output"
    count_interventions.run(data, out)
    shares = pd.read_csv(out / "subsea_completion_shares.csv")
    deep = shares.period.eq("2025") & shares.band.eq(BANDS[3])
    assert (
        shares.loc[deep & shares.event.eq("well work"), "subsea_flag_yes"].item() == 1
    )


def publish(data, out):
    """Run every data and chart step on one snapshot, then the verifier."""
    import count_interventions
    import plot_charts
    import plot_life_cycle
    import verify_outputs
    import well_life_cycle

    count_interventions.run(data, out)
    well_life_cycle.run(data, out)
    basis = yaml.safe_load((EXAMPLE / "cost_basis.yml").read_text(encoding="utf-8"))
    estimate(basis).to_csv(out / "cost_table.csv", index=False, lineterminator="\n")
    plot_charts.plot(out)
    plot_life_cycle.plot(out)
    verify_outputs.verify(out)
    return json.loads((out / "verification.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("war", ["omitted", "failed"])
def test_unverified_war_removes_stale_table(tmp_path, war):
    """Check the stale output directly, without publishing two chart sets."""
    import count_interventions

    from tests.unit.bsee import interventions_archives as fixture

    out = tmp_path / "output"
    out.mkdir()
    stale = out / "war_duration_crosscheck.csv"
    stale.write_text("stale\n", encoding="utf-8")
    data = fixture.build(tmp_path / "2026-11-14", war=war)
    count_interventions.run(data, out)
    assert not stale.exists()
    assert "war_rows" not in summary_of(out)


@pytest.mark.nightly_only
@pytest.mark.parametrize("war", ["omitted", "failed"])
def test_reused_output_folder_drops_stale_war_statistics(tmp_path, war):
    import verify_outputs

    from tests.unit.bsee import interventions_archives as fixture

    out = tmp_path / "output"
    publish(fixture.build(tmp_path / "2026-11-13", war="downloaded"), out)
    stale = (out / "war_duration_crosscheck.csv").read_bytes()
    # A later snapshot in the same folder whose WAR receipt is missing or
    # failed: the earlier WAR table must not survive or be verified afresh.
    receipt = publish(fixture.build(tmp_path / "2026-11-14", war=war), out)
    assert not (out / "war_duration_crosscheck.csv").exists()
    assert "war_duration_crosscheck.csv" not in receipt["files"]
    assert "war_rows" not in summary_of(out)
    # A WAR table without a WAR read in this summary is not verified either.
    (out / "war_duration_crosscheck.csv").write_bytes(stale)
    with pytest.raises(AssertionError, match="WAR"):
        verify_outputs.verify(out)


def test_year_end_snapshot_adds_no_unobserved_year(tmp_path):
    from tests.unit.bsee import interventions_archives as fixture

    # File date 31 December 2026: 2026 is the last full year and no part of
    # 2027 has been observed.
    data = fixture.build(tmp_path / "2026-12-31", page_updated="12/31/2026 4:31:20 AM")
    out = tmp_path / "output"
    receipt = publish(data, out)
    summary = summary_of(out)
    assert summary["last_full_year"] == 2026
    assert summary["partial_year"] is None
    for name in [
        "counts_by_year_band_group",
        "standing_wells",
        "standing_wells_year_end",
        "rates",
        "eor_by_year_band",
        "intervention_weight_by_year",
    ]:
        table = pd.read_csv(out / f"{name}.csv")
        assert table.year.max() == 2026, name
    assert not pd.read_csv(out / "rates.csv").partial_year.any()
    life = json.loads((out / "life_cycle_summary.json").read_text(encoding="utf-8"))
    assert life["window"] == "2020-2026"
    assert len(receipt["checks"]) == 16


@pytest.fixture
def adjacent_reports(tmp_path):
    from tests.unit.bsee import interventions_archives as fixture

    members = fixture._members_war()
    for key, frame in members.items():
        members[key] = pd.concat([frame, frame.assign(SN_WAR="W2")], ignore_index=True)
    main = members["mv_war_main"]
    main["WAR_START_DT"] = ["04/16/2023 12:00", "04/23/2023 00:01"]
    main["WAR_END_DT"] = ["04/22/2023", "04/29/2023"]
    fixture.write_archive(tmp_path / fixture.WAR, members)
    return tmp_path


def test_adjacent_weekly_reports_count_calendar_days(adjacent_reports):
    import count_interventions as ci

    from tests.unit.bsee import interventions_archives as fixture

    tmp_path = adjacent_reports
    result = ci.war_crosscheck(
        tmp_path, fixture.boreholes(), tmp_path, np.int32(2023), np.int32(2023)
    )
    assert result["proxy_episodes"] == 1
    assert result["war_calendar_days"] is True
    path = tmp_path / "war_duration_crosscheck.csv"
    assert result.get("war_csv_sha256") == hashlib.sha256(path.read_bytes()).hexdigest()
    assert (
        pd.read_csv(tmp_path / "war_duration_crosscheck.csv").median_days.eq(14).all()
    )


def test_seven_day_median_comes_from_the_draft_eis():
    import build_cost_basis

    title = build_cost_basis.SOURCES["boem2016"]["title"]
    assert "2016-018" in title and "Draft EIS" in title
    assert title in (EXAMPLE / "cost_basis.yml").read_text()
    assert (
        "Draft EIS" in (EXAMPLE / "article/gom-well-interventions-r4.html").read_text()
    )


def test_platform_abandonment_duration_depends_on_complexity():
    import build_cost_basis

    scenarios = build_cost_basis.build()["scenarios"]
    for name in ["platform_rigless_pa", "platform_casing_pa"]:
        scenario = next(s for s in scenarios if s["scenario_id"] == name)
        for case, days in zip(["low", "base", "high"], [3, 4, 8]):
            duration = scenario[case]["duration"]
            assert duration["value"] == days
            text = duration["interpretation"]
            assert "complexity" in text and "trouble-free" not in text
            assert "transfer" in text


def _replace_archive(data, archive, members):
    from tests.unit.bsee import interventions_archives as fixture

    fixture.write_archive(data / archive, members)
    path = data / "manifest.json"
    manifest = json.loads(path.read_bytes())
    for entry in manifest["files"]:
        if entry["name"] == archive:
            entry.update(fixture.receipt(data, archive))
    path.write_text(json.dumps(manifest))


def test_time_only_approval_has_no_calendar_date(tmp_path):
    import count_interventions as ci

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "data")
    members = fixture._members_apm()
    members["mv_apm_main"].loc[2, "ACC_STATUS_DATE"] = "12:00:00"
    _replace_archive(data, fixture.APM, members)
    out = tmp_path / "output"
    ci.run(data, out)
    assert summary_of(out)["invalid_approval_dates"] == 1
    assert pd.read_csv(out / "coverage_by_month.csv").approved_permits.sum() == 4


def test_inventory_includes_whole_cutoff_day():
    from tests.unit.bsee import interventions_archives as fixture

    bore = fixture.boreholes(first_spud="01/01/2025 12:00")
    bore.loc[1, "BOREHOLE_STAT_DT"] = "01/01/2025 12:00"
    stock = standing_wells(bore, [2025]).set_index("band")
    assert stock.loc[BANDS[0], "standing_wells"] == 0
    assert stock.loc[BANDS[3], "standing_wells"] == 1


def test_zero_opening_stock_has_no_intervention_rate(tmp_path):
    import count_interventions as ci
    import well_life_cycle

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "data")
    bore = fixture.boreholes().assign(WELL_SPUD_DATE="01/08/2024")
    _replace_archive(data, fixture.BOREHOLE, {"mv_boreholes_all": bore})
    out = tmp_path / "output"
    ci.run(data, out)
    well_life_cycle.run(data, out)
    weights = pd.read_csv(out / "intervention_weight_by_year.csv")
    row = weights[weights.year.eq(2024) & weights.weight.eq("light")].iloc[0]
    assert row.approvals == 1 and row.standing_wells == 0
    assert pd.isna(row.per_100_standing_wells)


@pytest.mark.parametrize("change", ["rate", "stock", "missing", "rebalanced"])
def test_verifier_reconciles_published_cohorts(output_copy, change):
    import verify_outputs

    if change == "rate":
        path = output_copy / "intervention_weight_by_year.csv"
        frame = pd.read_csv(path)
        frame.loc[0, "per_100_standing_wells"] = float("inf")
    elif change == "stock":
        path = output_copy / "standing_wells.csv"
        frame = pd.read_csv(path)
        frame.loc[frame.year.eq(2025) & frame.band.eq(BANDS[0]), "standing_wells"] = (
            2875
        )
    else:
        path = output_copy / "unit_type_shares.csv"
        frame = pd.read_csv(path)
        cohort = (
            frame.period.eq("2025")
            & frame.band.eq(BANDS[0])
            & frame.event.eq("well work")
        )
        if change == "missing":
            frame = frame[~cohort]
        else:
            frame.loc[cohort & frame.unit_category.eq("wireline unit"), "approvals"] = 0
            frame.loc[cohort, "total_approvals"] = 87
            frame.loc[cohort, "share_percent"] = (
                frame.loc[cohort, "approvals"] / 87 * 100
            )
    frame.to_csv(path, index=False)
    with pytest.raises(AssertionError):
        verify_outputs.verify(output_copy)


@pytest.mark.parametrize("case", ["empty", "undated", "excluded", "no_bores"])
def test_unavailable_cohort(tmp_path, case):
    import count_interventions as ci
    import well_life_cycle

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "data")
    out = tmp_path / "output"
    if case == "no_bores":
        _replace_archive(
            data, fixture.BOREHOLE, {"mv_boreholes_all": fixture.boreholes().iloc[:0]}
        )
    else:
        members = fixture._members_apm()
        main = members["mv_apm_main"]
        if case == "empty":
            members["mv_apm_main"] = main.iloc[:0]
        elif case == "undated":
            main["ACC_STATUS_DATE"] = ""
        else:
            main["APM_OP_CD"] = "COMP"
        _replace_archive(data, fixture.APM, members)
    ci.run(data, out)
    summary = summary_of(out)
    if case in ("empty", "undated", "no_bores"):
        assert summary["status"] == "insufficient inputs"
        assert well_life_cycle.run(data, out) == summary
    else:
        assert summary["events_with_depth_fraction"] is None
        well_life_cycle.run(data, out)


def test_legacy_weekly_results_are_withdrawn(output_copy):
    import verify_outputs
    import write_results_note

    summary = summary_of(output_copy)
    summary.pop("war_calendar_days", None)
    (output_copy / "summary.json").write_text(json.dumps(summary))
    note = write_results_note.weekly_report_section(output_copy, summary, 2005, 2025)
    assert "withdrawn" in note
    assert f"{summary['proxy_episodes']:,}" not in note
    verify_outputs.verify(output_copy)
    assert json.loads((output_copy / "verification.json").read_bytes())["withdrawn"]


@pytest.mark.parametrize("consumer", ["verification", "note"])
@pytest.mark.parametrize(
    "change", ["old_csv", "median", "no_digest", "summary", "zero", "combined", "raw"]
)
def test_weekly_table_must_match_run(adjacent_reports, output_copy, consumer, change):
    import count_interventions as ci
    import verify_outputs
    import write_results_note

    from tests.unit.bsee import interventions_archives as fixture

    summary = summary_of(output_copy)
    summary.update(
        ci.war_crosscheck(
            adjacent_reports, fixture.boreholes(), output_copy, 2005, 2025
        )
    )
    path = output_copy / "war_duration_crosscheck.csv"
    table = pd.read_csv(path)
    combined = table.raw_war_code.eq("selected tokens combined")
    if change == "old_csv":
        # Both reports used to span six elapsed days after truncation.
        table["episodes"] = 2
        table[["q25_days", "median_days", "q75_days"]] = 6
    elif change == "median":
        table["median_days"] = 6
    elif change == "no_digest":
        summary.pop("war_csv_sha256", None)
    elif change in ("summary", "zero"):
        summary["proxy_episodes"] = 2 if change == "summary" else 0
    else:
        table.loc[combined if change == "combined" else ~combined, "episodes"] = 2
    if change in ("old_csv", "median", "combined", "raw"):
        table.to_csv(path, index=False)
    if change in ("combined", "raw"):
        # A matching digest cannot excuse incompatible strata.
        summary["war_csv_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (output_copy / "summary.json").write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="WAR"):
        if consumer == "verification":
            verify_outputs.verify(output_copy)
        else:
            write_results_note.weekly_report_section(output_copy, summary, 2005, 2025)


def test_clock_first_timestamp_retains_workover(tmp_path):
    import count_interventions as ci

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "data")
    members = fixture._members_apm()
    members["mv_apm_main"].loc[2, "ACC_STATUS_DATE"] = "12:00:00 PM 06/01/2025"
    _replace_archive(data, fixture.APM, members)
    out = tmp_path / "output"
    ci.run(data, out)
    assert pd.read_csv(out / "coverage_by_month.csv").approved_permits.sum() == 5
    counts = pd.read_csv(out / "counts_by_year_band_group.csv")
    work = counts.year.eq(2025) & counts.group.eq("workover and recompletion")
    assert counts.loc[work, "permits"].sum() == 1


def test_dates_require_calendar_text():
    from count_interventions import dates

    invalid = pd.Series(
        [
            True,
            np.bool_(False),
            np.ma.masked,
            np.nan,
            None,
            np.int32(2025),
            np.timedelta64(1, "D"),
            np.datetime64("2025-01-01"),
            pd.Timestamp("2025-01-01"),
            pd.Timedelta(days=1),
            1 + 2j,
            "invalid",
            "",
            " 1 pm ",
            "12:00 p.m.",
            "10:30:00.123 AM",
            "11:10:05.123456789",
            "09:00:00+02:00",
            "today",
        ],
        dtype=object,
    )
    assert dates(invalid).isna().all()
    assert dates(pd.Series([None, np.nan])).isna().all()
    assert dates(pd.Series(dtype=str)).empty
    valid = pd.Series(
        [
            "14:03 2025-06-01",
            "06/01/2025 14:03",
            "06/01/2025",
            "12:00 PM June 1st, 2025",
            "2025-06-01T23:30:00-03:00",
        ]
    )
    assert dates(valid).eq(pd.Timestamp("2025-06-01")).all()


def test_weekly_inputs_are_integer_counts_and_years(adjacent_reports):
    import count_interventions as ci
    import write_results_note

    from tests.unit.bsee import interventions_archives as fixture

    out = adjacent_reports
    bore = fixture.boreholes()
    summary = ci.war_crosscheck(out, bore, out, 2023, 2023)
    summary["proxy_episodes"] = np.int32(1)
    note = write_results_note.weekly_report_section(out, summary, np.int32(2023), 2023)
    assert "14 days" in note
    for value in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        1 + 0j,
        np.timedelta64(1, "D"),
        np.datetime64("2023-01-01"),
        pd.Timedelta(days=1),
        pd.Timestamp("2023-01-01"),
        "bad",
    ):
        for first, last in [(value, 2023), (2023, value)]:
            with pytest.raises(ValueError, match="year"):
                ci.war_crosscheck(out, bore, out, first, last)
            with pytest.raises(ValueError, match="year"):
                write_results_note.weekly_report_section(out, summary, first, last)
        for key in ("proxy_episodes", "war_rows", "selected_valid_rows"):
            with pytest.raises(ValueError, match="WAR"):
                write_results_note.weekly_report_section(
                    out, {**summary, key: value}, 2023, 2023
                )


def test_utc_designators_keep_local_day_and_never_mix_timezones():
    from count_interventions import dates

    # Every supported zone form, mixed in one Series, keeps the written day.
    valid = pd.Series(
        [
            "2025-06-01T12:00:00Z",
            "2025-06-01T12:00:00+00",
            "2025-06-01T12:00:00+0000",
            "2025-06-01T12:00:00+00:00",
            "2025-06-01T23:30:00-05",
            "2025-06-01 00:30:00 +05:30",
            "2025-06-01T12:00Z",
            "2025-06-01 12:00:00 UTC",
            "2025-06-01 12:00:00 GMT",
            "06/01/2025 12:00:00 PM",
        ]
    )
    result = dates(valid)
    assert str(result.dtype) == "datetime64[ns]"
    assert result.eq(pd.Timestamp("2025-06-01")).all()
    clocks = pd.Series(
        ["12:00:00+00", "12:00:00-0500", "12:00:00Z", "12:00 UTC", "12:00:00 +00:00"]
    )
    assert dates(clocks).isna().all()


@pytest.mark.parametrize(
    "stamp",
    ["2025-06-01T12:00:00+00", "12:00:00 UTC 06/01/2025", "20250601T120000Z"],
)
def test_mixed_utc_suffixes_keep_all_approvals(tmp_path, stamp):
    import count_interventions as ci

    from tests.unit.bsee import interventions_archives as fixture

    data = fixture.build(tmp_path / "data")
    members = fixture._members_apm()
    main = members["mv_apm_main"]
    main["ACC_STATUS_DATE"] = pd.to_datetime(
        main.ACC_STATUS_DATE, format="%m/%d/%Y"
    ).dt.strftime("%Y-%m-%dT12:00:00Z")
    main.loc[2, "ACC_STATUS_DATE"] = stamp
    _replace_archive(data, fixture.APM, members)
    out = tmp_path / "output"
    ci.run(data, out)
    assert summary_of(out)["invalid_approval_dates"] == 0
    assert pd.read_csv(out / "coverage_by_month.csv").approved_permits.sum() == 5
    counts = pd.read_csv(out / "counts_by_year_band_group.csv")
    work = counts.year.eq(2025) & counts.group.eq("workover and recompletion")
    assert counts.loc[work, "permits"].sum() == 1


def test_mixed_timestamp_layouts_preserve_written_day():
    from count_interventions import dates

    values = pd.Series(
        [
            "2025-06-02T12:00:00Z",
            "12:00:00 UTC 06/01/2025",
            "20250601T233000-0500",
            "00:30:00+05:30 06/02/2025",
            "20250601T120000Z",
            "06/02/2025",
        ],
        index=[3, 2, 3, 0, 4, 1],
    )
    expected = pd.Series(
        pd.to_datetime(
            [
                "2025-06-02",
                "2025-06-01",
                "2025-06-01",
                "2025-06-02",
                "2025-06-01",
                "2025-06-02",
            ]
        ),
        index=values.index,
    )
    pd.testing.assert_series_equal(dates(values), expected)


def test_zoned_clocks_and_invalid_timestamps_have_no_calendar_day():
    from count_interventions import dates

    values = pd.Series(
        [
            "12:00 UTC+00:00",
            "12:00:00 GMT-05:00",
            "12:00:00.123 UTC+0000",
            "2025-02-29T12:00:00Z",
            "2025-06-01T12:00:00+2400",
            "2025-06-01T12:00:00+05:99",
            "12:00:00-1265 06/01/2025",
            "bad 06/01/2025",
            "2025-06",
        ]
    )
    assert dates(values).isna().all()
