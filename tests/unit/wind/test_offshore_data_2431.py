"""Hand-calculated checks on the offshore wind cost basis, IRENA 2025 series,
limits table and the EIA against DOE capacity series.

Each shape test fails if a stored table changes columns, row count or year range.
"""

import csv
import json
from pathlib import Path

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
    # 4859 x 313.689 / 304.702 = 5002.28 (CPI-U 2023 to 2024)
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
    assert len(rows) == 8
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
        "Turbine supply chain",
    }
    for r in rows:
        assert r["publication_date"] > "2025-12-19"  # ISO dates compare as text
        assert r["source_url"].startswith("https://")


def test_each_limit_has_one_latest_row():
    rows = read("offshore_wind_limits_2026.csv")
    for limit in {r["limit"] for r in rows}:
        latest = [
            r for r in rows if r["limit"] == limit and r["role"].startswith("latest")
        ]
        assert len(latest) == 1, limit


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
        ("offshore_wind_limits_2026", 8),
        ("us_wind_capacity_eia_vs_doe_2000_2026", 27),
    ):
        side = json.loads((DATA / f"{stem}.json").read_text())
        assert side["row_count"] == rows
        assert side["retrieved"] == "2026-12-19"
        for s in side["sources"]:
            assert s["url"].startswith("https://")
            assert s["licence_or_terms"]
            assert len(s["sha256"]) == 64
