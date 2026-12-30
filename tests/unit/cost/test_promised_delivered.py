"""Offline checks of the production and approval comparison."""

import csv
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

TABLE = Path("data/modules/cost/promised_delivered.csv")


def test_ogor_reads_field_code_not_block_and_counts_each_interval_once(tmp_path):
    from scripts.cost.promised_delivered import gulf_year

    line = "G00123,A,202401,31,O,10,60,999,123456789012,08,GC 999,00001,OP,GC743,0,S01,,,\n"
    with ZipFile(tmp_path / "ogora2024delimit.zip", "w") as z:
        z.writestr("file.txt", line * 2 + line.replace("S01", "S02"))
    monthly = gulf_year(tmp_path, 2024)
    assert monthly.to_dict("records") == [
        {"code": "GC743", "ym": 202401, "oil": 20, "boe": 40}
    ]


def test_sodir_counts_liquids_once_and_gas_at_six_mcf(tmp_path):
    from scripts.cost.promised_delivered import norway

    path = tmp_path / "sodir.csv"
    path.write_text(
        "prfInformationCarrier,prfNpdidInformationCarrier,prfYear,prfMonth,"
        "prfPrdOilNetMillSm3,prfPrdNGLNetMillSm3,prfPrdCondensateNetMillSm3,"
        "prfPrdGasNetBillSm3,prfPrdOeNetMillSm3\n"
        "BAUGE,29446221,2024,1,1,2,3,0.001,999\n"
    )
    row = norway(path).iloc[0]
    assert row.code == "29446221"
    assert row.oil == pytest.approx(6_289_800)
    assert row.boe == pytest.approx(6 * 6_289_800 + 35_314.7 / 6)


def test_full_year_requires_all_months_and_matches_rate_basis():
    from scripts.cost.promised_delivered import production

    rows = [("GC743", 202311, 0, 0), ("GC743", 202312, 1e6, 2e6)]
    rows += [("GC743", 202400 + m, 3050, 6100) for m in range(1, 13)]
    rows += [("GC743", 202500 + m, 1e6, 2e6) for m in range(1, 12)]
    rows += [("GC743", 202609, 1, 1), ("GC743", 202610, 1e8, 1e8)]
    frame = pd.DataFrame(rows, columns=["code", "ym", "oil", "boe"])
    result = production(frame, ("GC743",), "oil")
    assert result["first_production"] == "2023-12"
    assert result["years_on_production"] == pytest.approx(34 / 12)
    assert result["produced_mmboe"] == pytest.approx(24.073201)
    assert result["best_year"] == 2024
    assert result["best_per_day"] == 100
    assert production(frame, ("GC743",), "boe")["best_per_day"] == 200
    assert production(frame.tail(2), ("GC743",), "boe")["best_per_day"] is None


def test_joint_approval_needs_both_codes_and_sums_before_peak():
    from scripts.cost.promised_delivered import production

    rows = [
        (code, y * 100 + m, v, v)
        for code, y, v in [
            ("WR759", 2022, 100),
            ("WR759", 2023, 50),
            ("WR678", 2022, 5),
            ("WR678", 2023, 90),
        ]
        for m in range(1, 13)
    ]
    frame = pd.DataFrame(rows, columns=["code", "ym", "oil", "boe"])
    result = production(frame, ("WR759", "WR678"), "boe")
    assert result["best_per_day"] == pytest.approx(140 * 12 / 365)
    assert result["produced_mmboe"] == pytest.approx(245 * 12 / 1e6)
    with pytest.raises(ValueError, match="WR678"):
        production(frame.iloc[:24], ("WR759", "WR678"), "boe")


def test_medians_require_five_fields_for_each_measure():
    from scripts.cost.promised_delivered import medians

    rows = [
        {"host_group": "semi", "share": v, "peak_ratio": v or None}
        for v in [0, 1, 2, 3, 90]
    ]
    assert medians(rows[:4]) == {}
    group = medians(rows)["semi"]
    assert group["fields"] == 5
    assert group["share"] == (5, 2)
    assert "peak_ratio" not in group


def test_published_hand_checks_and_scope():
    with TABLE.open() as stream:
        rows = list(csv.DictReader(stream))
    by_code = {r["codes"]: r for r in rows}
    assert len(by_code) == len(rows)
    assert "GC640" not in by_code and "GC826" not in by_code
    # Independent OGOR-A sums in bbl and Mcf. Preserve the differences
    # from all six hand checks, including the three outside rounding.
    checks = [
        ("GC743", 578352732, 406451213, 644, 2.095),
        ("GC654", 420442601, 166415186, 445, 3.178),
        ("WR759+WR678", 454213701, 108643274, 472, 0.321),
        ("MC392", 183161848, 116796269, 203, -0.372),
        ("WR029", 84650240, 21735824, 88, 0.273),
        ("GC468", 81873062, 42740896, 88, 0.997),
    ]
    joint = by_code["MC392+MC393"]
    for code, oil, gas, hand, delta in checks:
        if code == "MC392":
            actual = float(joint["by_code_mmboe"].split("+")[0])
        else:
            actual = float(by_code[code]["produced_mmboe"])
        assert actual == pytest.approx((oil + gas / 6) / 1e6, abs=0.00005)
        assert round(actual - hand, 3) == delta
    assert len(rows) == 27
    assert all(
        r["source"].startswith("https://") and r["through"] == "2026-09" for r in rows
    )
    assert float(joint["produced_mmboe"]) == pytest.approx(256.358347)
    assert float(joint["share"]) == pytest.approx(
        float(joint["produced_mmboe"]) / 650, abs=1e-5
    )
    assert by_code["GC743"]["later_phases"]
    assert by_code["GC654"]["later_phases"]
    assert by_code["WR051"]["share"] == ""
    assert by_code["MC940"]["cost_2026_usd_m"] == ""
    assert by_code["29412516"]["promised_million"] == "48"
    assert by_code["42002492"]["best_per_day"] == ""


def test_published_medians_match_table():
    from scripts.cost.promised_delivered import median_table

    with TABLE.open() as stream:
        summary = median_table(list(csv.DictReader(stream)))
    assert summary in Path("docs/modules/cost/PROMISED_DELIVERED.md").read_text()


def test_project_scope_and_cost_basis():
    from scripts.cost.promised_delivered import approvals

    records = {
        a.project: a
        for a in approvals(
            {2016: 8, 2017: 8, 2018: 8, 2020: 8, 2021: 8, 2022: 8, 2023: 8}
        )
    }
    assert records["Oda"].volume == 48
    assert records["Oda"].cost == pytest.approx(5400 / 8 * records["Oda"].factor)
    assert records["Utgard"].volume == 56
    assert records["Johan Sverdrup Phase 2"].cost is None
    assert records["Atlantis (Phase 1)"].cost == pytest.approx(4591.431155)
    assert "Tahiti (Phase 1)" not in records
    assert "Mad Dog Phase 2 (Argos)" not in records


def test_duplicate_or_missing_monthly_value_is_not_zero():
    from scripts.cost.promised_delivered import production

    frame = pd.DataFrame(
        [("GC743", 202501, 1, 2)], columns=["code", "ym", "oil", "boe"]
    )
    with pytest.raises(ValueError, match="Duplicate"):
        production(pd.concat([frame, frame]), ("GC743",), "boe")
    with pytest.raises(ValueError, match="missing"):
        production(frame.assign(boe=None), ("GC743",), "boe")


def test_tieback_uses_receiving_host_and_keeps_its_own_production():
    from scripts.cost.promised_delivered import Approval, compare

    a = Approval("Ballymore", "subsea_tieback", 150, 75000, 1768, "url", 2022, 1.1)
    frame = pd.DataFrame(
        [("MC651", 202504, 10, 20), ("MC743", 202504, 50, 60)],
        columns=["code", "ym", "oil", "boe"],
    )
    row = compare(a, frame, ("MC651",), "Ballymore")
    assert row["host_group"] == "semi"
    assert row["development_type"] == "subsea_tieback"
    assert row["produced_mmboe"] == 0.000020
    assert row["peak_ratio"] is None


def test_incomplete_joint_year_and_signed_adjustments():
    from scripts.cost.promised_delivered import production

    rows = [("A", 202312, -10, -10)] + [
        (c, 202400 + m, 100, 200)
        for c in ("A", "B")
        for m in range(1, 13)
        if (m, c) != (3, "B")
    ]
    frame = pd.DataFrame(rows, columns=["code", "ym", "oil", "boe"])
    result = production(frame, ("A", "B"), "oil")
    assert result["oil_million_bbl"] == pytest.approx(2290 / 1e6)
    assert result["best_per_day"] is None
