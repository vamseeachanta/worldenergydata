"""Public field study. All examples are invented for these tests."""

import pandas as pd
import pytest

from worldenergydata.analysis.field_success import (
    FACTORS,
    evaluate,
    paired_npv,
    production_window,
    share,
)


def test_age_window_requires_every_code_and_keeps_signed_production():
    months = pd.period_range("2019-12", periods=14, freq="M")
    rows = pd.DataFrame(
        [(code, m, 1, 2, 6) for code in ("A", "B") for m in months],
        columns=["code", "month", "oil", "liquids", "gas"],
    )
    rows.loc[1, "oil"] = -1
    window = production_window(rows, "A+B", "2020-01", 1)
    assert share(window, 10, "oil bbl") == pytest.approx(2.2)
    assert share(window, 100, "boe") == pytest.approx(0.72)
    assert share(window, None, "boe") is None
    assert production_window(rows.drop(2), "A+B", "2020-01", 1) is None
    assert production_window(rows, "A+B", "2020-01", 5) is None
    with pytest.raises(ValueError, match="duplicate"):
        production_window(pd.concat([rows, rows]), "A+B", "2020-01", 1)


def test_price_paths_share_cost_timing_and_use_first_approval():
    prices = pd.DataFrame(
        {"oil": [30, 50, 60], "gas": [2, 4, 5]}, index=[2001, 2002, 2003]
    )
    volumes = pd.DataFrame({"liquids": [1, 2], "gas": [3, 0]}, index=[2002, 2003])
    costs = pd.Series({2000: 1, 2001: 10, 2002: 5})
    fixed, real = paired_npv(2001, volumes, costs, prices)
    assert fixed == pytest.approx(-1.1 - 10 + 31 / 1.1 + 60 / 1.1**2)
    assert real == pytest.approx(-1.1 - 10 + 57 / 1.1 + 120 / 1.1**2)
    assert paired_npv(2001, volumes, costs, prices.drop(2002)) is None
    assert paired_npv(2001, volumes, costs.drop(2001), prices) is None


def sample():
    return pd.DataFrame(
        {
            "field": list("abcdefghij"),
            "region": ["A"] * 8 + ["B"] * 2,
            "size": range(10),
            "host": ["x"] * 5 + ["y"] * 4 + ["z"],
            "depth": [None] * 2 + [1] * 8,
            "wells": [None, None] + list(range(8)),
            "lead": [None] * 3 + list(range(7)),
            "share1": range(10),
        }
    )


def test_folds_use_only_other_fields_and_compare_the_same_rows():
    data = sample()
    result = evaluate(data, ["share1"], permutations=99)
    all_rows = result.loc["All", "share1"]
    assert set(all_rows.index) == {*FACTORS, "joint"}
    assert all_rows.loc["size", "rho"] == pytest.approx(1)
    assert all_rows.loc["size", "guess"] == pytest.approx(3)
    assert all_rows.loc["wells", "guess"] == pytest.approx(2.5)
    assert all_rows.loc["wells", "n"] == 8
    assert all_rows.loc["joint", "n"] == 10
    assert all_rows.loc["size", "error"] < 3
    assert all_rows.loc["host", "error"] < 3
    assert pd.isna(all_rows.loc["host", "rho"])
    assert pd.isna(all_rows.loc["depth", "error"])
    assert pd.isna(all_rows.loc["lead", "error"])
    assert set(result.index.get_level_values("group")) == {"All", "A"}
    assert pd.isna(result.loc[("A", "share1", "wells"), "error"])


def test_permutation_correction_is_reproducible_and_rejects_noise():
    data = sample()
    data["price"] = [1, 9, 3, 7, 4, 5, 6, 2, 8, 0]
    result = evaluate(data, ["share1"], permutations=199)
    pd.testing.assert_frame_equal(result, evaluate(data, ["share1"], permutations=199))
    price = result.loc["All", "share1", "price"]
    assert price.error >= price.guess
    assert price.verdict == "not shown"
    size = result.loc["All", "share1", "size"]
    assert size.p_adjusted == pytest.approx(min(size.p * result.p.count(), 1))
    assert size.p > 0
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(pd.concat([data, data]), ["share1"])


def test_branch_tables_are_read_by_revision_and_nonfields_are_excluded(monkeypatch):
    from scripts.cost import field_success as study

    seen = []

    def read(command):
        assert command[:2] == ["git", "show"]
        revision, path = command[2].split(":")
        seen.append(revision)
        if path.endswith(".md"):
            return b"| US GOM - Example | new_host_tlp | 1 | 10.00 |"
        if "megaprojects" in path:
            return b"ID,KIND\n1,refinery_petrochemical\n"
        if path.endswith("fields.csv"):
            return b"field_id,field_name\n22,A\n"
        if path.endswith("investment_yearly.csv"):
            return b"field_id,year\n22,1999\n"
        return b"PROJECT,FID_YEAR,REGION,DEVELOPMENT_TYPE\nA,1999,US GOM - Example,new_host_tlp\n"

    monkeypatch.setattr(study.subprocess, "check_output", read)
    register, fields, spend = study.branch_tables()
    assert set(seen) == set(study.HEADS.values())
    assert register.loc[0, "cost_group_n"] == 1
    assert list(register.PROJECT) == ["A"]
    assert fields.field_id.tolist() == [22]
    assert spend.year.tolist() == [1999]


def test_norway_uses_first_approval_and_prior_operator_history_only():
    from scripts.cost.field_success import first_approvals

    plans = pd.DataFrame(
        {"fldNpdidField": [1, 2, 2, 3], "fldPudApproved": [1000, 2000, 4000, 3000]}
    )
    operators = pd.DataFrame(
        {
            "fldNpdidField": [1, 2, 3, 2],
            "cmpNpdidCompany": [10, 10, 10, 20],
            "fldOperatorFrom": [0, 2000, 2500, 3500],
            "fldOperatorTo": [None, 3499, None, None],
        }
    )
    areas = pd.Series({1: "North", 2: "North", 3: "South"})
    result = first_approvals(plans, operators, areas)
    assert result.loc[2, "fldPudApproved"] == 2000
    assert result.loc[2, "experience"] == 1
    assert result.loc[3, "experience"] == 0


def test_sodir_units_do_not_double_count_equivalents_or_fill_missing_gas():
    from scripts.cost.field_success import products

    rows = pd.DataFrame(
        {
            "prfPrdOilNetMillSm3": [2, 1],
            "prfPrdNGLNetMillSm3": [1, 0],
            "prfPrdCondensateNetMillSm3": [3, 0],
            "prfPrdGasNetBillSm3": [1, None],
            "prfPrdOeNetMillSm3": [999, 999],
        }
    )
    result = products(rows)
    assert result.loc[0, "liquids"] == pytest.approx(6 * 6.2898)
    assert result.loc[0, "gas"] == pytest.approx(35.3147)
    assert pd.isna(result.loc[1, "gas"])


def test_binary_risk_must_beat_the_training_rate_and_median():
    data = sample()
    data["region"] = "A"
    data["positive_real"] = [0] * 3 + [1] * 7
    result = evaluate(data, ["positive_real"], permutations=39)
    assert set(result.index.get_level_values("group")) == {"A"}
    size = result.loc["A", "positive_real", "size"]
    assert size.guess == pytest.approx(0.3)
    assert size.base_rate_error == pytest.approx(
        (3 * (7 / 9) ** 2 + 7 * (3 / 9) ** 2) / 10
    )
    assert size.error < size.base_rate_error
    assert result.loc[("A", "positive_real", "price"), "verdict"] == "not shown"


def test_investment_panel_rejects_a_gap_and_never_uses_post_window_spend(monkeypatch):
    from scripts.cost import field_success as study

    years = list(range(2000, 2005))
    raw = pd.DataFrame(
        {
            "prfInformationCarrierKind": "FIELD",
            "prfNpdidInformationCarrier": 2,
            "prfYear": years,
            "prfPrdOilNetMillSm3": 1,
            "prfPrdGasNetBillSm3": 0,
            "prfPrdNGLNetMillSm3": 0,
            "prfPrdCondensateNetMillSm3": 0,
        }
    )
    monkeypatch.setattr(study, "facts", lambda *_: raw)
    norway = pd.DataFrame(
        [
            dict(
                field_name="A",
                first_production_year=2000,
                first_spend_year=1999,
                approval=1999,
                size=3,
                water_depth_m=30,
                host="fixed",
                distance=None,
                experience=0,
                reservoir=None,
            )
        ],
        index=[2],
    )
    spend = pd.DataFrame(
        {
            "field_id": 2,
            "in_history": True,
            "year": [1999, *years, 2005],
            "nominal_mnok": [10, 0, 0, 0, 0, 0, 999],
        }
    )
    prices = pd.DataFrame({"oil": 1, "gas": 1, "nok": 0.5}, index=[1999, *years])

    def run(cost):
        return list(study.investment_panel(None, norway, cost, prices))

    assert run(spend)[0]["spend_real"] == pytest.approx(
        sum(6.2898 / 1.1**t for t in range(1, 6)) - 5
    )
    assert run(spend.drop(3)) == []
    assert run(spend[spend.year < 2004]) == []


def test_norway_prices_use_brent_and_european_gas_with_common_real_basis(tmp_path):
    from scripts.cost.field_success import annual_prices

    for name, value in [
        ("CPIAUCNS", 2),
        ("AEXNOUS", 10),
        ("MCOILBRENTEU", 60),
        ("PNGASEUUSDM", 4),
        ("MHHNGSP", 1),
    ]:
        (tmp_path / f"{name}.csv").write_text(
            f"observation_date,{name}\n2023-01-01,{value}\n2024-01-01,{2*value}\n"
        )
    prices = annual_prices(tmp_path, "Norway")
    assert prices.at[2023, "oil"] == 120
    assert prices.at[2023, "gas"] == 8
    assert prices.at[2023, "nok"] == 0.2
    assert annual_prices(tmp_path, "US Gulf").at[2023, "gas"] == 2


def test_ogor_filters_on_field_and_preserves_distinct_intervals(tmp_path):
    from zipfile import ZipFile

    from scripts.cost.field_success import gulf_months

    line = "G01,A,202401,31,O,10,60,999,123,08,GC 999,01,OP,GC743,0,S01,,,\n"
    with ZipFile(tmp_path / "ogora2024delimit.zip", "w") as archive:
        archive.writestr(
            "file.txt",
            line * 2 + line.replace("S01", "S02") + line.replace("GC743", "GC111"),
        )
    result = gulf_months(tmp_path, ["GC743"], years=[2024])
    assert result.code.tolist() == ["GC743"]
    assert result.oil.iloc[0] == pytest.approx(20e-6)
    assert result.gas.iloc[0] == pytest.approx(120e-6)
