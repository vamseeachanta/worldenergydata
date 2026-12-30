"""Cost curves use one observation per project and keep the observed tails."""

import csv
import json
from pathlib import Path

import pytest

from worldenergydata.cost import cost_curve as cc
from worldenergydata.cost.escalation import CostEscalator
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

ROOT = Path(__file__).resolve().parents[3]


def _sample(n):
    # Costs per unit are 1 through n, each with a different size.
    return [
        {
            "project": f"P{i}",
            "source_url": f"https://example.org/{i}",
            "cost": i * i,
            "mw": i,
        }
        for i in range(1, n + 1)
    ]


def test_filtered_curve_uses_cost_per_unit_and_credits_each_project():
    result = cc.cost_curve(_sample(12), "mw", lambda row: row["mw"] < 12)
    assert result["count"] == 11
    assert result["size_range"] == [1, 11]
    assert [result[k] for k in ("minimum", "p10", "p50", "p90", "maximum")] == [
        1,
        2,
        6,
        10,
        11,
    ]
    assert result["projects"] == _sample(11)
    assert "rough estimate" in result["label"]


def test_whole_project_left_out_even_at_extreme_sizes():
    check = cc.cost_curve(_sample(11), "mw")["validation"]
    # Only rates 3 through 9 are inside. Leaving 2 out gives P10 = 2.8.
    assert (check["covered"], check["tested"]) == (7, 11)
    assert check["coverage_pct"] == pytest.approx(700 / 11)
    assert check["median_absolute_error_pct"] == pytest.approx(45)
    assert "FAIL" in check["status"] and "70%" in check["status"]


def test_sparse_thresholds_and_invalid_values():
    for n in (0, 1, 2):
        assert cc.cost_curve(_sample(n), "mw") == {"count": n}
    for n in (3, 9):
        rows = _sample(n) + [dict(_sample(1)[0], mw=0), dict(_sample(1)[0], cost=None)]
        result = cc.cost_curve(rows, "mw")
        assert (result["minimum"], result["median"], result["maximum"]) == (
            1,
            (n + 1) / 2,
            n,
        )
        assert {"p10", "p50", "p90"}.isdisjoint(result)
        assert "fewer than 10" in result["label"]
        assert result["validation"]["coverage_pct"] is None
    assert cc.cost_curve(_sample(10), "mw")["p10"] == pytest.approx(1.9)


def test_duplicate_or_uncredited_observations_cannot_enter_the_curve():
    rows = _sample(10)
    with pytest.raises(ValueError, match="duplicate"):
        cc.cost_curve(rows + [rows[0]], "mw")
    rows[2]["source_url"] = ""
    with pytest.raises(ValueError, match="source"):
        cc.cost_curve(rows, "mw")


@pytest.fixture(scope="module")
def report():
    return cc.report(root=ROOT)


def test_offshore_hand_run_keeps_gross_phases_and_excludes_net_and_revisions(report):
    result = report["groups"]["offshore"]
    assert result["count"] == 76
    curve = result["usd_2026"]
    assert [round(curve[k], 1) for k in ("p10", "p50", "p90")] == [7.6, 15.5, 26.0]
    assert curve["validation"]["covered"] == 60
    assert curve["validation"]["median_absolute_error_pct"] == pytest.approx(
        28.588, abs=0.001
    )
    names = [r["project"] for r in result["projects"]]
    assert names.count("Kraken") == 1
    assert {"Liza Phase 1", "Liza Phase 2", "Tiber-Guadalupe"} <= set(names)
    assert "Tolmount Main" not in names and not any("GWF-4" in n for n in names)
    oda = next(r for r in result["projects"] if r["project"] == "Oda")
    assert oda["nominal"] == pytest.approx(5400 / 8.3936)
    assert any("AEXNOUS" in s["url"] for s in oda["sources"])


def test_world_table_takes_precedence_and_respects_explicit_scope(tmp_path):
    path = tmp_path / "data/modules/cost/world/world_projects.csv"
    path.parent.mkdir(parents=True)
    base = dict(
        PROJECT="Field",
        COST_GROSS_NET="gross",
        COST_INCLUDES_LNG_PLANT="False",
        RECOVERABLE_RESOURCE_MMBOE="50",
        COST_USD_MM_2026="500",
        COST_USD_MM="500",
        COST_STATEMENT_YEAR="2026",
        COST_BASIS="whole field",
        ESCALATION_INDEX="identity",
        ESCALATION_FACTOR="1",
        SOURCE_TITLE="Operator",
        SOURCE_URL="https://example.org/field",
        COST_SOURCE_URL="https://example.org/cost",
        ACCESSED_DATE="2026-12-01",
    )
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=base)
        writer.writeheader()
        for i in range(3):
            writer.writerow(dict(base, PROJECT=f"Phase {i}"))
        writer.writerow(dict(base, PROJECT="Net", COST_GROSS_NET="net"))
        writer.writerow(dict(base, PROJECT="Plant", COST_INCLUDES_LNG_PLANT="True"))
    result = cc.estimate(50, "offshore", root=tmp_path)
    assert result["count"] == 3
    assert result["usd_2026"]["total"] == {"low": 500, "middle": 500, "high": 500}
    assert {s["url"] for s in result["projects"][0]["sources"]} == {
        base["COST_SOURCE_URL"],
        base["SOURCE_URL"],
    }


def test_lng_and_campus_hand_checks_are_separate_from_estimate_groups(report):
    checks = report["checks"]
    assert checks["lng_usd"]["count"] == 43
    assert round(checks["lng_usd"]["nominal"]["p50"]) == 1117
    assert checks["data_center_usd"]["count"] == 23
    assert round(checks["data_center_usd"]["nominal"]["p50"], 1) == 11.1
    assert checks["campuses"]["count"] == 22
    assert round(checks["campuses"]["nominal"]["p50"], 2) == 11.34
    groups = report["groups"]
    assert {k: v["count"] for k, v in groups.items() if k != "offshore"} == {
        "lng_plant": 14,
        "lng_with_field": 13,
        "lng_unknown": 14,
        "lng_epc_only": 2,
        "campus_with_it": 1,
        "campus_without_it": 1,
        "campus_unknown": 20,
    }
    for key in ("campus_with_it", "campus_without_it", "lng_epc_only"):
        assert groups[key] == {"count": groups[key]["count"]}
    assert cc.estimate(100, "campus_with_it", root=ROOT) == {"count": 1}
    with pytest.raises(ValueError, match="group"):
        cc.estimate(100, "data_center_usd", root=ROOT)


def test_escalation_uses_the_selected_costs_money_year_and_keeps_sources(report):
    escalator = CostEscalator(
        read_timeseries_csv(
            ROOT / "data/modules/cost/curated/cost_component_timeseries.csv"
        )
    )
    for group, name, nominal, year in (
        ("lng_plant", "Freeport LNG Trains 1 to 3", 13500, 2020),
        ("campus_unknown", "Nevada NV1", 3000, 2025),
    ):
        sample = report["groups"][group]["projects"]
        row = next(r for r in sample if r["project"] == name)
        assert (row["nominal"], row["money_year"]) == (nominal, year)
        factor = escalator.factor(year, 2026, public_only=True)
        assert row["usd_2026"] == pytest.approx(nominal * factor.factor)
        assert row["index"] == factor.index_used
    for group in report["groups"].values():
        for project in group.get("projects", []):
            assert project["sources"]
            for source in project["sources"]:
                assert source["url"].startswith(("http://", "https://"))
                assert source["accessed_date"] and source["title"]
    assert any(
        s.get("status") == "unconfirmed"
        for p in report["groups"]["lng_unknown"]["projects"]
        for s in p["sources"]
    )


def test_estimates_scale_both_curves_and_show_failure_per_basis():
    result = cc.estimate(5, "lng_with_field", root=ROOT)
    assert (result["size_unit"], result["total_unit"]) == ("Mtpa", "USD million")
    assert "rough estimate" in result["label"]
    for basis, middle in (("nominal", 2371.794872), ("usd_2026", 2701.072504)):
        curve = result[basis]
        assert curve["total"]["middle"] == pytest.approx(5 * middle)
        assert curve["total"]["low"] == pytest.approx(5 * curve["p10"])
        assert curve["total"]["high"] == pytest.approx(5 * curve["p90"])
        assert curve["validation"]["coverage_pct"] == pytest.approx(900 / 13)
        assert "FAIL" in curve["validation"]["status"]
    campus = cc.estimate(100, "campus_unknown", root=ROOT)
    assert campus["usd_2026"]["validation"]["coverage_pct"] == 70
    assert "FAIL" not in campus["usd_2026"]["validation"]["status"]
    assert campus["nominal"]["total"]["middle"] == pytest.approx(1105.555556)


def test_size_guard_includes_endpoints_and_names_the_range():
    for size in (10, 2200):
        result = cc.estimate(size, "offshore", root=ROOT)
        assert result["usd_2026"]["total"]["middle"] == pytest.approx(15.535568 * size)
    for size in (9.9, 2201, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match=r"size.*10.*2200.*MMboe"):
            cc.estimate(size, "offshore", root=ROOT)


def test_cli_emits_json_and_rejects_extrapolation(capsys):
    cc.main(["lng_plant", "5", "--root", str(ROOT)])
    result = json.loads(capsys.readouterr().out)
    assert result["usd_2026"]["validation"]["covered"] == 10
    with pytest.raises(SystemExit) as err:
        cc.main(["lng_plant", "2", "--root", str(ROOT)])
    assert err.value.code == 2
    assert "3.3 to 17.6 Mtpa" in capsys.readouterr().err


def test_staging_prose_preserves_gross_projects_and_excludes_net_and_lng():
    assert cc._eligible("Gross project", "includes platform (partner net share $8m)")
    assert cc._eligible("gross", "field only, excluding LNG plant")
    assert not cc._eligible("operator net", "gross not stated")
    assert not cc._eligible("gross", "platform plus onshore liquefaction plant")
    assert not cc._eligible("gross", "includes LNG train, excludes shipping")
    assert not cc._eligible("operator share", "50% interest")


def test_missing_or_malformed_size_does_not_return_an_unscaled_curve():
    for size in (None, "five"):
        with pytest.raises(ValueError, match="3.3 to 17.6 Mtpa"):
            cc.estimate(size, "lng_plant", root=ROOT)


def test_index_sources_and_scope_notes_travel_with_the_estimate():
    result = cc.estimate(5, "lng_unknown", root=ROOT)
    assert "unknown" in result["note"].lower()
    assert "unconfirmed" in result["note"].lower()
    assert sum(bool(row["unconfirmed_inputs"]) for row in result["projects"]) == 6
    assert {s["url"].split("/")[-1] for s in result["index_sources"]} == {
        "PCU333132333132",
        "PCU213111213111",
    }
    assert "FAIL" in result["usd_2026"]["validation"]["status"]
    assert result["nominal"]["validation"]["status"] == "PASS"
