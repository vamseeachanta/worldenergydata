"""Hand-calculated checks on the offshore wind cost basis, IRENA 2025 series,
limits table and the EIA against DOE capacity series.

Each shape test fails if a stored table changes columns, row count or year range.
"""

import csv
import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.wind import cost_basis as cb

DATA = Path(__file__).resolve().parents[3] / "data" / "modules" / "wind"


def read(name):
    with (DATA / name).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def inputs():
    return json.loads((DATA / cb.INPUTS_FILE).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def basis(inputs):
    return cb.build_cost_basis(inputs)


# ---- cost basis ----------------------------------------------------------


def test_nrel_steps_by_hand(basis):
    rows = [r for r in basis if r["figure_id"] == "NREL_fixed_bottom"]
    # 5411 - 167 (lease) = 5244; - 240 (financing) = 5004; - 145 (decommissioning) = 4859
    assert [r["value_after"] for r in rows[:4]] == [5411, 5244, 5004, 4859]
    # 4859 x 313.689 / 304.702 = 5002.313247... (CPI-U 2023 to 2024)
    assert rows[4]["value_after"] == pytest.approx(4859 * 313.689 / 304.702)
    assert rows[4]["value_after"] == pytest.approx(5002.3, abs=0.05)


def test_bvg_steps_by_hand(basis):
    final = cb.final_values(basis)
    # 3,470,000 GBP/MW / 1000 = 3470 GBP/kW; same price year; / 0.783 GBP per USD = 4431.67
    assert final["BVG_UK_reference"] == pytest.approx(3470 / 0.783)
    assert final["BVG_UK_reference"] == pytest.approx(4431.7, abs=0.05)


def test_irena_is_unchanged_and_says_why(basis):
    rows = [r for r in basis if r["figure_id"] == "IRENA_global_2024"]
    assert cb.final_values(basis)["IRENA_global_2024"] == 2852
    unsourced = [r for r in rows if r["kind"] == "scope_unsourced"]
    assert {r["item"] for r in unsourced} == {
        "Lease price",
        "Construction financing",
        "Decommissioning",
        "Transmission assets",
    }
    assert all("unadjusted" in r["note"] for r in unsourced)


def test_each_factor_is_sourced_and_unknown_scope_is_visible(basis):
    last = {}
    for row in basis:
        key = row["figure_id"]
        assert row["source"].strip()
        assert row["factor"] != ""
        if row["kind"] == "scope_unsourced":
            assert row["factor"] == row["input_value"] == "not established"
            assert row["value_after"] == last[key]["value_after"]
        else:
            before = last[key]["value_after"] if key in last else row["input_value"]
            assert before * row["factor"] == pytest.approx(row["value_after"])
        last[key] = row
    strict = {key: row["strict_scope_usd_per_kw"] for key, row in last.items()}
    assert strict == {
        "NREL_fixed_bottom": pytest.approx((5411 - 552) * 313.689 / 304.702),
        "BVG_UK_reference": "not established",
        "IRENA_global_2024": "not established",
    }


@pytest.mark.parametrize(
    "figure,keep",
    [
        ("NREL_fixed_bottom", [1, 2]),
        ("NREL_fixed_bottom", [0, 2]),
        ("NREL_fixed_bottom", [0, 1]),
        ("NREL_fixed_bottom", []),
        ("BVG_UK_reference", [1, 2]),
    ],
)
def test_incomplete_scope_has_no_strict_cost(inputs, figure, keep):
    fig = next(f for f in inputs["figures"] if f["id"] == figure)
    partial = dict(fig, scope_steps=[fig["scope_steps"][i] for i in keep])
    rows = cb.build_cost_basis(dict(inputs, figures=[partial]))
    assert rows[-1]["strict_scope_usd_per_kw"] == cb.UNKNOWN


def test_irena_needs_transmission_evidence_even_if_exclusions_are_resolved(inputs):
    fig = next(f for f in inputs["figures"] if f["id"] == "IRENA_global_2024")
    steps = [dict(item, action="none") for item in fig["scope_steps"][:3]]
    rows = cb.build_cost_basis(dict(inputs, figures=[dict(fig, scope_steps=steps)]))
    assert rows[-1]["strict_scope_usd_per_kw"] == cb.UNKNOWN


@pytest.mark.parametrize(
    "figure_id",
    [
        "IRENA_global_2024 ",
        " irena_global_2024",
        "IRENA_GLOBAL_2024\t",
        "\uff29RENA_global_2024",
        "IRENA_global_ 2024",
        "IRENA_global_\t2024",
        "IRENA global 2024",
        "IRENA-global-2024",
    ],
)
def test_irena_identifier_variants_still_need_transmission_evidence(inputs, figure_id):
    fig = deepcopy(inputs["figures"][2])
    fig["scope_steps"] = [dict(step, action="none") for step in fig["scope_steps"][:3]]
    fig["id"] = figure_id
    rows = cb.build_cost_basis(dict(inputs, figures=[fig]))
    assert rows[-1]["strict_scope_usd_per_kw"] == cb.UNKNOWN


@pytest.mark.parametrize("figure_id", ["IRENA_global_2024\u200b", "IRENA\x00global"])
def test_unprintable_figure_identifier_is_refused(inputs, figure_id):
    fig = dict(inputs["figures"][2], id=figure_id)
    with pytest.raises(cb.BasisError, match="identity"):
        cb.build_cost_basis(dict(inputs, figures=[fig]))


@pytest.mark.parametrize(
    "index,name",
    [
        (1, "Construction financing"),
        (1, " construction FINANCING "),
        (1, "ConstructionFinancing"),
        (1, "Construction\tfinancing"),
        (1, "\uff23onstruction financing"),
        (1, "Construction-financing"),
        (0, "LeasePrice"),
        (2, "De commissioning"),
    ],
)
def test_duplicate_scope_deduction_is_refused(inputs, index, name):
    fig = inputs["figures"][0]
    steps = fig["scope_steps"]
    duplicate = dict(fig, scope_steps=[*steps, dict(steps[index], item=name)])
    with pytest.raises(cb.BasisError, match="duplicate"):
        cb.build_cost_basis(dict(inputs, figures=[duplicate]))


SLIDE_65 = "NREL slide 65, https://docs.nlr.gov/docs/fy25osti/91775.pdf#page=65"


# NREL slide 37 says "Construction financing" and "Decommissioning"; slide 65
# says "Construction finance" and "Decommissioning bond" for the same 240 and
# 145 USD/kW. Before the fix they certified 4,755.2 and 4,853.0 USD/kW.
@pytest.mark.parametrize(
    "index,name", [(1, "Construction finance"), (2, "Decommissioning bond")]
)
def test_published_alias_is_a_duplicate_and_preserves_csv(
    inputs, tmp_path, index, name
):
    bad = deepcopy(inputs)
    steps = bad["figures"][0]["scope_steps"]
    steps.append(dict(steps[index], item=name, source=SLIDE_65))
    with pytest.raises(cb.BasisError, match="duplicate"):
        cb.build_cost_basis(bad)
    (tmp_path / cb.INPUTS_FILE).write_text(json.dumps(bad))
    output = tmp_path / cb.OUTPUT_FILE
    output.write_text("previous output")
    with pytest.raises(cb.BasisError, match="duplicate"):
        cb.main(["cost_basis", str(tmp_path)])
    assert output.read_text() == "previous output"


@pytest.mark.parametrize(
    "index,name", [(1, "Construction finance"), (2, "Decommissioning bond")]
)
def test_published_alias_completes_the_scope(inputs, index, name):
    fig = deepcopy(inputs["figures"][0])
    fig["scope_steps"][index].update(item=name, source=SLIDE_65)
    rows = cb.build_cost_basis(dict(inputs, figures=[fig]))
    expected = (5411 - 167 - 240 - 145) * 313.689 / 304.702
    assert rows[-1]["strict_scope_usd_per_kw"] == pytest.approx(expected)
    assert round(expected, 1) == 5002.3


def test_commissioning_is_not_decommissioning(inputs):
    fig = deepcopy(inputs["figures"][0])
    fig["scope_steps"].append(
        dict(action="none", item="Commissioning", source=SLIDE_65)
    )
    rows = cb.build_cost_basis(dict(inputs, figures=[fig]))
    assert rows[-1]["strict_scope_usd_per_kw"] == pytest.approx(5002.313247, abs=1e-6)


@pytest.mark.parametrize("label", [None, "", " \t ", float("nan")])
def test_unidentified_unsourced_lease_keeps_reported_cost(inputs, label):
    bvg = deepcopy(inputs["figures"][1])
    bvg["scope_steps"][0]["item"] = label
    rows = cb.build_cost_basis(dict(inputs, figures=[bvg]))
    assert rows[1]["kind"] == "scope_unsourced"
    assert rows[1]["item"] == cb.UNKNOWN
    assert rows[-1]["value_after"] == pytest.approx(3470 / 0.783)
    assert rows[-1]["strict_scope_usd_per_kw"] == cb.UNKNOWN


def test_all_unsourced_labels_missing_do_not_count_as_duplicates(inputs):
    irena = deepcopy(inputs["figures"][2])
    for step in irena["scope_steps"]:
        del step["item"]
    rows = cb.build_cost_basis(dict(inputs, figures=[irena]))
    assert [row["item"] for row in rows[1:-1]] == [cb.UNKNOWN] * 4
    assert rows[-1]["value_after"] == 2852
    assert rows[-1]["strict_scope_usd_per_kw"] == cb.UNKNOWN


@pytest.mark.parametrize("action", ["remove", "add"])
@pytest.mark.parametrize(
    "label",
    [
        "",
        " \t ",
        None,
        float("nan"),
        np.int32(240),
        cb.UNKNOWN,
        "Not-Established",
        "\u200b",
        "--",
    ],
)
def test_unidentified_adjustment_is_refused(inputs, action, label):
    nrel = deepcopy(inputs["figures"][0])
    steps = nrel["scope_steps"]
    steps.append(dict(steps[1], action=action, item=label))
    with pytest.raises(cb.BasisError, match="scope item"):
        cb.build_cost_basis(dict(inputs, figures=[nrel]))


def test_missing_adjustment_label_preserves_existing_csv(inputs, tmp_path):
    bad = deepcopy(inputs)
    del bad["figures"][0]["scope_steps"][1]["item"]
    (tmp_path / cb.INPUTS_FILE).write_text(json.dumps(bad))
    output = tmp_path / cb.OUTPUT_FILE
    output.write_text("previous output")
    with pytest.raises(cb.BasisError, match="scope item"):
        cb.main(["cost_basis", str(tmp_path)])
    assert output.read_text() == "previous output"


@pytest.mark.parametrize(
    "path",
    [
        ("figures", 0, "scope_steps", 1, "item"),
        ("figures", 0, "value"),
        ("figures", 0, "scope_steps", 1, "value"),
        ("price_indices", "USD", "values", "2023"),
        ("exchange_rates", "GBP", "units_per_usd"),
        ("figures", 1, "price_year"),
        ("target", "price_year"),
        ("exchange_rates", "GBP", "year"),
        ("figures", 0, "id"),
        ("figures", 0, "label"),
        ("figures", 0, "note"),
        ("figures", 0, "scope_steps"),
        ("figures", 0, "scope_steps", 1),
        ("figures", 0, "scope_steps", 1, "source"),
        ("price_indices", "USD"),
        ("price_indices", "USD", "values"),
        ("price_indices", "USD", "name"),
        ("exchange_rates", "GBP"),
        ("exchange_rates", "GBP", "source"),
        ("figures", 0),
        ("target",),
        ("price_indices",),
        ("exchange_rates",),
    ],
)
def test_invalid_cost_basis_inputs_are_refused(inputs, path):
    bad = deepcopy(inputs)
    row = bad
    for key in path[:-1]:
        row = row[key]
    for invalid in (
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(2024, "ns"),
        datetime(2024, 1, 1),
        np.datetime64("2024-01-01"),
        1 + 2j,
        np.complex128(1 + 2j),
        "\ud800",
    ):
        row[path[-1]] = invalid
        with pytest.raises(cb.BasisError):
            cb.build_cost_basis(bad)


def test_integer_scalars_keep_the_complete_scope_cost(inputs, basis):
    data = deepcopy(inputs)
    nrel = data["figures"][0]
    nrel["value"] = np.int32(nrel["value"])
    nrel["price_year"] = np.int32(nrel["price_year"])
    for step in nrel["scope_steps"]:
        step["value"] = np.int32(step["value"])
    assert cb.build_cost_basis(data) == basis


@pytest.mark.parametrize("error", ["wrong year", "no source", "missing index year"])
def test_cannot_silently_change_the_basis(inputs, error):
    bad = json.loads(json.dumps(inputs))
    if error == "wrong year":
        bad["exchange_rates"]["GBP"]["year"] = 2023
    elif error == "no source":
        bad["price_indices"]["USD"]["source"] = ""
    else:
        del bad["price_indices"]["USD"]["values"]["2024"]
    with pytest.raises(cb.BasisError):
        cb.build_cost_basis(bad)


def test_stored_csv_matches_the_function(basis, tmp_path):
    out = tmp_path / "x.csv"
    cb.write_csv(basis, out)
    assert out.read_text(encoding="utf-8") == (DATA / cb.OUTPUT_FILE).read_text(
        encoding="utf-8"
    )
    assert list(read(cb.OUTPUT_FILE)[0]) == list(cb.COLUMNS)


def test_missing_price_index_stops_the_run(inputs):
    bad = json.loads(json.dumps(inputs))
    bad["figures"][0]["price_year"] = 2020
    bad["price_indices"] = {}
    with pytest.raises(cb.BasisError):
        cb.build_cost_basis(bad)


def test_missing_exchange_rate_stops_the_run(inputs):
    bad = json.loads(json.dumps(inputs))
    bad["exchange_rates"] = {}
    with pytest.raises(cb.BasisError):
        cb.build_cost_basis(bad)


# ---- IRENA 2025 edition series --------------------------------------------


def test_irena_2025_shape_and_text_checks():
    rows = read("irena_offshore_installed_cost_2010_2025_usd2025.csv")
    assert list(rows[0]) == ["year", "usd_per_kw_2025"]
    assert [int(r["year"]) for r in rows] == list(range(2010, 2026))
    v = {int(r["year"]): int(r["usd_per_kw_2025"]) for r in rows}
    assert v[2025] == 2931  # section 4.3 text
    # 1 - 2931 / 5653 = 0.4815, which the report states as a 48% decline on 2010
    assert round(100 * (1 - v[2025] / v[2010])) == 48
    # The 2025 edition restates 2024: 2921 in 2025 USD, not 2852 in 2024 USD.
    assert v[2024] == 2921


def test_irena_sidecar_counts_rows():
    side = json.loads(
        (DATA / "irena_offshore_installed_cost_2010_2025_usd2025.json").read_text()
    )
    assert side["row_count"] == 16
    assert len(side["sources"][0]["sha256"]) == 64


# ---- limits ---------------------------------------------------------------


def test_limits_shape_and_dates():
    rows = read("offshore_wind_limits_2026.csv")
    assert len(rows) == 10
    assert list(rows[0]) == [
        "limit",
        "role",
        "latest_figure",
        "publication_date",
        "publisher",
        "source_url",
        "source_type",
        "newer_than_2025_12_19",
        "comparable_with_part_1d",
        "note",
    ]
    assert {r["limit"] for r in rows} == {
        "Grid connection",
        "Transformers",
        "Installation vessels",
        "Ports",
        "Permits",
        "Turbine supply chain",
    }
    for r in rows:
        assert "2025-12-20" < r["publication_date"] <= "2026-12-20"
        assert r["source_url"].startswith("https://")


def test_each_limit_has_one_latest_row():
    rows = read("offshore_wind_limits_2026.csv")
    for limit in {r["limit"] for r in rows}:
        latest = [
            r for r in rows if r["limit"] == limit and r["role"].startswith("latest")
        ]
        assert len(latest) == 1, limit


def test_part_1d_limits_are_distinct_from_the_ports_appendix():
    rows = read("offshore_wind_limits_2026.csv")
    latest = {r["limit"]: r for r in rows if r["role"] == "latest"}
    assert set(latest) == {
        "Grid connection",
        "Transformers",
        "Installation vessels",
        "Turbine supply chain",
        "Permits",
    }
    assert "162 weeks" in latest["Transformers"]["latest_figure"]
    assert latest["Transformers"]["comparable_with_part_1d"] == "partial"
    # December 2017 to May 2021 = 4 * 12 + 5 - 12 months (PNNL timeline).
    assert "41 months" in latest["Permits"]["latest_figure"]
    assert "0.1%" in latest["Turbine supply chain"]["latest_figure"]
    assert "715 million" in latest["Installation vessels"]["latest_figure"]
    assert all(r["source_type"] == "primary" for r in latest.values())


def test_policy_updates_keep_application_and_award_separate():
    rows = read("offshore_wind_policy_events.csv")
    updates = {(r["date"], r["region"]): r for r in rows}
    assert "hearing" in updates["2026-11-02", "Germany"]["event"]
    assert "2027" in updates["2026-12-07", "UK"]["event"]
    assert "1 June to 1 August 2027" in updates["2026-12-10", "Germany"]["event"]
    assert "1 GW" in updates["2026-12", "Denmark"]["event"]
    assert "cancel" in updates["2026-12", "Denmark"]["event"]
    assert "separate" in updates["2026-12-14", "US"]["event"]
    assert "1.8 GW" in updates["2026-08-04", "Denmark"]["event"]
    side = json.loads((DATA / "offshore_wind_policy_events.json").read_text())
    assert len(rows) == side["row_count"]
    urls = {source["url"] for source in side["sources"]}
    for row in rows:
        if row["date"] >= "2026-11":
            assert urls.intersection(row["source_urls"].split())


# ---- EIA against DOE ------------------------------------------------------


def test_capacity_shape():
    rows = read("us_wind_capacity_eia_vs_doe_2000_2026.csv")
    assert [int(r["year"]) for r in rows] == list(range(2000, 2027))
    assert len(rows) == 27
    assert list(rows[0]) == [
        "year",
        "eia_onshore_mw",
        "eia_offshore_mw",
        "eia_total_mw",
        "doe_total_mw",
        "difference_mw",
        "difference_pct",
        "above_1_pct",
        "explanation",
        "explanation_basis",
    ]
    assert sum(1 for r in rows if r["doe_total_mw"]) == 26


def test_early_years_against_doe_2024_edition():
    # Read independently from the *2024* Land-Based Wind Market Report data
    # file, Wind Capacity Growth, A31:B54, in GW. The CSV uses the 2026 edition.
    doe_gw = (
        2.502,
        4.195,
        4.603,
        6.268,
        6.665,
        9.046,
        11.512,
        16.765,
        25.135,
        35.130,
        40.346,
        46.779,
        60.067,
        61.137,
        65.874,
        73.891,
        82.037,
        88.964,
        96.383,
        105.591,
        122.464,
        135.886,
        144.173,
        150.492,
    )
    rows = read("us_wind_capacity_eia_vs_doe_2000_2026.csv")
    for year, gw in enumerate(doe_gw, 2000):
        row = rows[year - 2000]
        assert int(row["year"]) == year
        assert float(row["doe_total_mw"]) == pytest.approx(1000 * gw)
    assert [int(r["year"]) for r in rows if r["above_1_pct"] == "true"] == [
        2000,
        2001,
        2005,
        2020,
        2021,
        2022,
        2023,
    ]
    assert all(
        float(r["difference_mw"]) < 0 for r in rows if r["above_1_pct"] == "true"
    )
    # October is a partial year. A blank in numeric fields must not become zero.
    assert rows[-1]["year"] == "2026"
    assert all(
        not rows[-1][k]
        for k in ("doe_total_mw", "difference_mw", "difference_pct", "above_1_pct")
    )
    assert rows[-1]["explanation_basis"] == "not established"


def test_2000_archive_is_a_check_and_does_not_replace_eia_or_doe():
    # EIA-860A and B, Existing Generators tabs, kW by non-retired status.
    utility = 70627 + 200 + 150
    nonutility = 2273992 + 15510 + 23400 + 9800
    archive_mw = (utility + nonutility) / 1000
    row = read("us_wind_capacity_eia_vs_doe_2000_2026.csv")[0]
    assert f"{archive_mw:,.3f} MW" in row["explanation"]
    assert float(row["eia_total_mw"]) - archive_mw == pytest.approx(9.921)
    assert float(row["difference_mw"]) == pytest.approx(2403.6 - 2502)
    assert row["explanation_basis"] == "not established"


def test_capacity_2025_by_hand():
    r = {int(x["year"]): x for x in read("us_wind_capacity_eia_vs_doe_2000_2026.csv")}[
        2025
    ]
    # EIA: 159,574.0 onshore + 172.0 offshore = 159,746.0 MW
    assert float(r["eia_total_mw"]) == pytest.approx(159574.0 + 172.0)
    # DOE: 161.055 GW x 1000 = 161,055 MW
    assert float(r["doe_total_mw"]) == pytest.approx(161.055 * 1000)
    # difference 159,746.0 - 161,055.0 = -1,309.0 MW, i.e. -0.81 %
    assert float(r["difference_mw"]) == pytest.approx(-1309.0)
    assert float(r["difference_pct"]) == pytest.approx(
        -1309.0 / 161055 * 100, abs=0.005
    )
    assert r["above_1_pct"] == "false"


def test_capacity_every_row_is_consistent_and_explained():
    for r in read("us_wind_capacity_eia_vs_doe_2000_2026.csv"):
        total = float(r["eia_onshore_mw"]) + float(r["eia_offshore_mw"])
        assert float(r["eia_total_mw"]) == pytest.approx(total, abs=0.11)
        if not r["doe_total_mw"]:
            continue
        pct = (
            (float(r["eia_total_mw"]) - float(r["doe_total_mw"]))
            / float(r["doe_total_mw"])
            * 100
        )
        assert float(r["difference_pct"]) == pytest.approx(pct, abs=0.006)
        assert (r["above_1_pct"] == "true") == (abs(pct) > 1)
        if r["above_1_pct"] == "true":
            assert r["explanation"]
            assert r["explanation_basis"]


def test_sidecars_have_sources_and_counts():
    for stem, rows in (
        ("offshore_wind_cost_basis_2024usd", 18),
        ("offshore_wind_limits_2026", 10),
        ("us_wind_capacity_eia_vs_doe_2000_2026", 27),
    ):
        side = json.loads((DATA / f"{stem}.json").read_text())
        assert side["row_count"] == rows
        assert side["retrieved"] == "2026-12-20"
        assert side["columns"] == list(read(side["file"])[0])
        if stem == "offshore_wind_limits_2026":
            assert {r["source_url"] for r in read(side["file"])} <= {
                source["url"] for source in side["sources"]
            }
        for s in side["sources"]:
            assert s["url"].startswith("https://")
            assert s["licence_or_terms"]
            assert len(s["sha256"]) == 64


@pytest.mark.parametrize("value", [True, -4000, 0, float("nan"), float("inf")])
def test_invalid_unadjusted_cost_is_refused(inputs, value):
    fig = dict(inputs["figures"][0], value=value, price_year=2024, scope_steps=[])
    with pytest.raises(cb.BasisError):
        cb.convert_figure(fig, inputs["target"], {}, {})


@pytest.mark.parametrize("field", ["scope", "2023", "2024", "fx"])
def test_boolean_adjustment_is_refused(inputs, field):
    bad = json.loads(json.dumps(inputs))
    if field == "scope":
        bad["figures"][0]["scope_steps"][0]["value"] = True
    elif field == "fx":
        bad["exchange_rates"]["GBP"]["units_per_usd"] = True
    else:
        bad["price_indices"]["USD"]["values"][field] = True
    with pytest.raises(cb.BasisError):
        cb.build_cost_basis(bad)


def test_2023_prices_cannot_overwrite_2024_file(inputs, tmp_path):
    data = dict(
        inputs,
        figures=inputs["figures"][:1],
        target=dict(inputs["target"], price_year=2023),
    )
    (tmp_path / cb.INPUTS_FILE).write_text(json.dumps(data))
    with pytest.raises(cb.BasisError, match="2024"):
        cb.main(["cost_basis", str(tmp_path)])
    assert not (tmp_path / cb.OUTPUT_FILE).exists()
