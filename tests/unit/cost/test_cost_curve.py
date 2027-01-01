"""Cost curves use one observation per project and keep the observed tails."""

import csv
import json
from pathlib import Path

import numpy as np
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


@pytest.mark.parametrize("missing", ["absent", None, float("nan"), []])
def test_source_url_rescues_a_missing_sources_cell(missing):
    rows = cc.estimate(500, "offshore")["projects"][:3]
    rows = [dict(r) for r in rows]
    row = rows[-1]
    row["source_url"] = row.pop("sources")[0]["url"]
    if missing != "absent":
        row["sources"] = missing
    result = cc.cost_curve(rows, "size", cost_column="usd_2026")
    assert result["count"] == 3
    assert result["median"] == pytest.approx(17.684120, abs=1e-6)
    row["sources"] = np.float32("nan")
    assert cc.cost_curve(rows, "size", cost_column="usd_2026")["count"] == 3


@pytest.mark.parametrize(
    "sources, url",
    [
        (None, None),
        (float("nan"), float("nan")),
        (None, ""),
        ([], "ftp://example.org/x"),
        ([{"title": "no url"}], "https://example.org/x"),
        ("https://example.org/x", "https://example.org/x"),
        (True, "https://example.org/x"),
        (np.timedelta64(1, "D"), "https://example.org/x"),
        (1 + 0j, "https://example.org/x"),
        (["https://example.org/x"], None),
    ],
)
def test_observations_without_a_valid_citation_are_refused(sources, url):
    rows = _sample(3)
    rows[1]["sources"], rows[1]["source_url"] = sources, url
    with pytest.raises(ValueError):
        cc.cost_curve(rows, "mw")


@pytest.fixture(scope="module")
def report():
    return cc.report(root=ROOT)


def test_offshore_hand_run_keeps_gross_phases_and_excludes_net_and_revisions(report):
    result = report["groups"]["offshore"]
    assert result["count"] == 72
    curve = result["usd_2026"]
    assert [round(curve[k], 1) for k in ("p10", "p50", "p90")] == [8.6, 16.1, 26.3]
    assert curve["validation"]["covered"] == 56
    assert curve["validation"]["median_absolute_error_pct"] == pytest.approx(
        28.118, abs=0.001
    )
    names = [r["project"] for r in result["projects"]]
    assert names.count("Kraken") == 1
    assert {"Liza Phase 1", "Liza Phase 2", "Tiber-Guadalupe"} <= set(names)
    assert "Tolmount Main" not in names and not any("GWF-4" in n for n in names)
    oda = next(r for r in result["projects"] if r["project"] == "Oda")
    assert oda["nominal"] == pytest.approx(5400 / 8.3936)
    assert any("AEXNOUS" in s["url"] for s in oda["sources"])


@pytest.fixture(params=["registers", "world"])
def offshore_estimate(request, tmp_path):
    if request.param == "registers":
        return cc.estimate(500, "offshore", root=ROOT)

    # The world join has the later Oda volume and credits only the Kraken
    # cost. Exercise that input without relying on local staging files.
    path = tmp_path / "data/modules/cost/world/world_projects.csv"
    path.parent.mkdir(parents=True)
    rows = []
    for name, volume, cost, year, url in (
        (
            "Oda",
            32.7,
            5400 / 8.3936,
            2016,
            "https://www.lse.co.uk/rns/FPM/oda-field-development-plan-submission-"
            "ocf2oq94t2nbbul.html",
        ),
        (
            "Kraken",
            137,
            3200,
            2013,
            "https://www.enquest.com/media/press-releases/article/kraken-first-oil",
        ),
        (
            "Wassana field redevelopment (Licence G10/48)",
            20.5,
            120,
            2025,
            "https://example.org/facilities",
        ),
        (
            "Utgard",
            40,
            3500 / 8.3936,
            2016,
            "https://www.equinor.com/news/archive/2019-09-17-utgard-stream",
        ),
        ("Other field", 500, 5000, 2026, "https://example.org/field"),
    ):
        rows.append(
            dict(
                PROJECT=name,
                COST_GROSS_NET="gross",
                COST_INCLUDES_LNG_PLANT="False",
                RECOVERABLE_RESOURCE_MMBOE=volume,
                COST_USD_MM=cost,
                COST_USD_MM_2026=cost,
                COST_STATEMENT_YEAR=year,
                COST_BASIS="gross",
                ESCALATION_INDEX="identity",
                ESCALATION_FACTOR=1,
                SOURCE_TITLE=name,
                SOURCE_URL=url,
                COST_SOURCE_URL=url,
                ACCESSED_DATE="2026-12-01",
            )
        )
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return cc.estimate(500, "offshore", root=tmp_path)


def test_wassana_facilities_only_budget_is_excluded(offshore_estimate):
    assert not any(
        p["project"].startswith("Wassana") for p in offshore_estimate["projects"]
    )
    (entry,) = [
        p for p in offshore_estimate["excluded"] if p["project"].startswith("Wassana")
    ]
    assert "facilities" in entry["reason"] and "drilling" in entry["reason"]
    assert any("valeuraenergy.com/" in s["url"] for s in entry["sources"])


def test_oda_uses_the_resource_from_the_budget_announcement(offshore_estimate):
    (oda,) = [p for p in offshore_estimate["projects"] if p["project"] == "Oda"]
    assert (oda["money_year"], oda["size"]) == (2016, 42)
    assert oda["nominal"] == pytest.approx(5400 / 8.3936)
    assert any(
        "oda-field-development-plan-submission" in s["url"] for s in oda["sources"]
    )


def test_utgard_pairs_the_plan_budget_with_the_plan_volume(offshore_estimate):
    # The 2019 start-up release repeats the NOK 3.5 billion plan budget but
    # gives the later 40 MMboe; the 2016 plan pairs that budget with 56.4.
    (utgard,) = [p for p in offshore_estimate["projects"] if p["project"] == "Utgard"]
    assert (utgard["money_year"], utgard["size"]) == (2016, 56.4)
    assert utgard["nominal"] == pytest.approx(3500 / 8.3936)
    urls = [s["url"] for s in utgard["sources"]]
    assert any(u.endswith("2019-09-17-utgard-stream") for u in urls)
    assert any("statoil-outlines-plan-for-utgard" in u for u in urls)


def test_kraken_credits_both_sanction_reserves_and_restatement(offshore_estimate):
    (kraken,) = [p for p in offshore_estimate["projects"] if p["project"] == "Kraken"]
    assert (kraken["nominal"], kraken["money_year"], kraken["size"]) == (
        3200,
        2013,
        137,
    )
    sources = kraken["sources"]
    assert any(s["url"].endswith("kraken-first-oil") for s in sources)
    assert any("c9498808" in s["url"] and "137 MMboe" in s["title"] for s in sources)


def test_balder_uses_the_budget_and_volume_from_the_same_plan(report):
    rows = report["groups"]["offshore"]["projects"]
    (balder,) = [r for r in rows if r["project"] == "Balder X / Balder Future"]
    assert (balder["size"], balder["money_year"]) == (136, 2019)
    assert balder["nominal"] == pytest.approx(19600 / 8.8001)
    assert balder["usd_2026"] / balder["size"] == pytest.approx(19.3957294)
    assert any("plan-to-extend-production" in s["url"] for s in balder["sources"])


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
        COST_STATEMENT_YEAR_BASIS="stated",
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
        writer.writerow(base)
        writer.writerow(
            dict(base, PROJECT="Phase 2", COST_STATEMENT_YEAR_BASIS="fid_year_fallback")
        )
        writer.writerow(
            dict(base, PROJECT="Oseberg Vestflanken 2", COST_STATEMENT_YEAR="2018")
        )
        writer.writerow(
            dict(
                base,
                PROJECT="Balder X / Balder Future",
                RECOVERABLE_RESOURCE_MMBOE="143",
                COST_STATEMENT_YEAR="2019",
                COST_USD_MM=str(19600 / 8.8001),
                COST_USD_MM_2026="2637.819199",
                COST_SOURCE_URL=(
                    "https://varenergi.no/news/plan-to-extend-production-from-the-"
                    "balder-area-in-the-north-sea-to-2045/"
                ),
            )
        )
        writer.writerow(dict(base, PROJECT="Net", COST_GROSS_NET="net"))
        writer.writerow(dict(base, PROJECT="Plant", COST_INCLUDES_LNG_PLANT="True"))
    result = cc.estimate(50, "offshore", root=tmp_path)
    assert result["size_range"] == [50, 136]
    assert [p["project"] for p in result["excluded"]] == ["Oseberg Vestflanken 2"]
    assert result["count"] == 3
    assert "For 1 of 3 the money year is the FID year" in result["note"]
    assert [p["money_year_basis"] for p in result["projects"]] == [
        "cost statement year",
        "inferred from the FID year; cost statement year not established",
        "cost statement year",
    ]
    assert result["usd_2026"]["total"] == pytest.approx(
        {"low": 500, "middle": 500, "high": 50 * 2637.819199 / 136}
    )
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
        "campus_unknown": 18,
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
    assert campus["usd_2026"]["validation"]["coverage_pct"] == pytest.approx(1200 / 18)
    assert "FAIL" in campus["usd_2026"]["validation"]["status"]
    assert campus["nominal"]["total"]["middle"] == pytest.approx(1134.008195)


def test_size_guard_includes_endpoints_and_names_the_range():
    for size in (10, 2200):
        result = cc.estimate(size, "offshore", root=ROOT)
        assert result["usd_2026"]["total"]["middle"] == pytest.approx(16.118330 * size)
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


def test_non_sanction_offshore_costs_are_listed_but_not_forecast():
    result = cc.estimate(500, "offshore", root=ROOT)
    names = {r["project"] for r in result["projects"]}
    assert {"Atlantis (Phase 1)", "Tahiti (Phase 1)"}.isdisjoint(names)
    assert result["count"] == 72
    assert {e["project"] for e in result["excluded"]} == {
        "Atlantis (Phase 1)",
        "Tahiti (Phase 1)",
        "Oseberg Vestflanken 2",
        "Wassana field redevelopment (Licence G10/48)",
    }
    assert all(e["reason"] and e["sources"] for e in result["excluded"])
    curve = result["usd_2026"]
    assert [round(curve[k], 3) for k in ("p10", "p50", "p90")] == [
        8.591,
        16.118,
        26.290,
    ]
    assert curve["total"] == pytest.approx(
        {"low": 4295.49, "middle": 8059.17, "high": 13145.07}, abs=0.005
    )
    assert "pre-sanction" in result["note"].lower() and "first-oil" in result["note"]


def test_campus_with_mismatched_cost_and_capacity_scope_is_not_forecast(report):
    result = cc.estimate(100, "campus_unknown", root=ROOT)
    excluded = {e["project"]: e for e in result["excluded"]}
    assert set(excluded) == {
        "Microsoft Fairwater (Mount Pleasant)",
        "AWS New Carlisle (Project Rainier)",
    }
    assert set(excluded).isdisjoint(r["project"] for r in result["projects"])
    aws = excluded["AWS New Carlisle (Project Rainier)"]
    assert "2024" in aws["reason"] and "1925 MW" in aws["reason"]
    assert {"Indiana Economic Development Corporation", "Epoch AI"} <= {
        s["title"] for s in aws["sources"]
    }
    for basis, median, high, error in (
        ("usd_2026", 11.432228, 42.275283, 29.240656),
        ("nominal", 11.340082, 41.771429, 29.555556),
    ):
        curve = result[basis]
        check = curve["validation"]
        assert (check["covered"], check["tested"]) == (12, 18)
        assert "FAIL" in check["status"]
        assert check["median_absolute_error_pct"] == pytest.approx(error)
        assert curve["total"]["low"] == pytest.approx(654.17, abs=0.005)
        assert (curve["p50"], curve["p90"]) == pytest.approx((median, high))
    # The mixed hand check still reproduces the 22-campus calculation.
    assert report["checks"]["campuses"]["count"] == 22


def test_fallback_money_years_are_marked_as_inferred():
    rows = list(cc._load(ROOT, "offshore"))
    frade = next(r for r in rows if r["project"] == "Frade (BC-4)")
    assert frade["money_year"] == 2006
    assert "inferred" in frade["money_year_basis"]
    oda = next(r for r in rows if r["project"] == "Oda")
    assert oda["money_year_basis"] == "cost statement year"
    note = cc.estimate(500, "offshore", root=ROOT)["note"]
    assert "For 32 of 72 the money year is the FID year" in note


@pytest.mark.parametrize(
    "size",
    [
        None,
        True,
        "500",
        "five",
        float("nan"),
        complex(500, 0),
        "np.bool_",
        "timedelta64",
        "datetime",
        "masked",
    ],
)
def test_size_outside_the_numeric_domain_is_refused(size):
    import datetime as dt

    import numpy as np

    size = (
        {
            "np.bool_": np.bool_(True),
            "timedelta64": np.timedelta64(500, "D"),
            "datetime": dt.datetime(2026, 1, 1),
            "masked": np.ma.masked,
        }.get(size, size)
        if isinstance(size, str)
        else size
    )
    with pytest.raises(ValueError, match=r"size.*10.*2200.*MMboe"):
        cc.estimate(size, "offshore", root=ROOT)


def test_numpy_numbers_are_accepted_as_sizes():
    import numpy as np

    plain = cc.estimate(500, "offshore", root=ROOT)["usd_2026"]["total"]
    for size in (np.int32(500), np.int64(500), np.float32(500), np.float64(500)):
        assert cc.estimate(size, "offshore", root=ROOT)["usd_2026"]["total"] == plain


def test_regional_scope_describes_the_cost_used_in_the_forecast(report):
    rows = report["groups"]["offshore"]["projects"]
    assert not any(r["scope"].startswith("Excluded from acceptance") for r in rows)
    assert "Oseberg Vestflanken 2" not in {r["project"] for r in rows}
    excluded = report["groups"]["offshore"]["excluded"]
    oseberg = next(r for r in excluded if r["project"] == "Oseberg Vestflanken 2")
    assert "2018" in oseberg["reason"] and "2015" in oseberg["reason"]
    assert any(
        "pdo-oseberg-vestflanken2-sanctioned" in s["url"] for s in oseberg["sources"]
    )


def test_input_types_for_offshore_readers_and_group_summary():
    import datetime as dt

    import numpy as np

    directory = ROOT / "data/modules/cost/curated"
    escalator = CostEscalator(
        read_timeseries_csv(directory / "cost_component_timeseries.csv")
    )
    for invalid in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        dt.timedelta(days=1),
        np.timedelta64(1, "D"),
        dt.datetime(2026, 1, 1),
        np.datetime64("2026"),
        1j,
        "bad",
    ):
        for args in ((invalid, ROOT), (ROOT, invalid)):
            with pytest.raises(TypeError):
                list(cc._world(*args))
            with pytest.raises(TypeError):
                list(cc._legacy_offshore(*args, escalator))
        with pytest.raises(TypeError):
            list(cc._legacy_offshore(ROOT, directory, invalid))
        with pytest.raises(TypeError):
            cc._summary(invalid, [], "offshore")
        with pytest.raises(TypeError):
            cc._summary(ROOT, invalid, "offshore")
        with pytest.raises(ValueError):
            cc._summary(ROOT, [], invalid)


@pytest.mark.parametrize("column", ["mw", "cost"])
def test_curve_omits_invalid_numeric_cells_in_either_column(column):
    import datetime as dt

    import numpy as np

    invalid = [
        True,
        np.bool_(True),
        np.ma.masked,
        None,
        np.nan,
        np.inf,
        dt.timedelta(days=1),
        np.timedelta64(1, "ns"),
        dt.datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        complex(2, 0),
        np.complex64(2),
        "bad",
        "2",
    ]
    rows = _sample(len(invalid))
    for row, value in zip(rows, invalid):
        row[column] = value
    assert cc.cost_curve(rows, "mw") == {"count": 0}
    for row in rows:
        row[column] = None
    assert cc.cost_curve(rows, "mw") == {"count": 0}
    for row in rows:
        row[column] = np.int32(2)
    assert cc.cost_curve(rows, "mw")["count"] == len(rows)


def test_curve_checks_table_columns_and_filter_even_when_empty():
    import numpy as np

    for invalid in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2026"),
        1j,
        "",
    ):
        with pytest.raises((TypeError, ValueError)):
            cc.cost_curve(invalid, "mw")
        with pytest.raises((TypeError, ValueError)):
            cc.cost_curve([], invalid)
        with pytest.raises((TypeError, ValueError)):
            cc.cost_curve([], "mw", cost_column=invalid)
        if invalid is not None:
            with pytest.raises((TypeError, ValueError)):
                cc.cost_curve([], "mw", invalid)
