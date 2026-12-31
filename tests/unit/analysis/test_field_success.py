"""Public field study. Model fixtures are synthetic, publication checks use public data."""

import sys
from functools import partialmethod
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.field_success import (
    FACTORS,
    evaluate,
    paired_npv,
    production_window,
    share,
)

INVALID_INPUTS = (
    True,
    np.bool_(False),
    np.ma.masked,
    np.nan,
    None,
    np.timedelta64(1, "D"),
    np.datetime64("2000-01-01"),
    1 + 0j,
    "bad",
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
            f"observation_date,{name}\n2023-01-01,{value}\n2024-01-01,{2*value}\n",
            encoding="utf-8",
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


def test_sixty_month_sales_keep_costs_and_reject_incomplete_windows(monkeypatch):
    from scripts.cost import field_success as study

    months = pd.period_range("2000-01", "2005-12", freq="M")
    raw = pd.DataFrame(
        dict(
            prfNpdidInformationCarrier=2,
            prfInformationCarrierKind="FIELD",
            prfYear=months.year,
            prfMonth=months.month,
            prfPrdOilNetMillSm3=0.0,
            prfPrdGasNetBillSm3=0.0,
            prfPrdNGLNetMillSm3=0.0,
            prfPrdCondensateNetMillSm3=0.0,
        )
    )
    # December startup, reported shut-ins, final sale and a large month 61.
    raw.loc[[11, 70, 71], "prfPrdOilNetMillSm3"] = [1, 2, 100]
    annual = raw.groupby("prfYear", as_index=False).first()
    annual.loc[0, "prfPrdOilNetMillSm3"] = 1
    monkeypatch.setattr(study, "facts", lambda *_: annual)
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
                status="Producing",
            )
        ],
        index=[2],
    )
    spend = pd.DataFrame(
        dict(
            field_id=2,
            in_history=True,
            year=range(1999, 2006),
            nominal_mnok=[10, 0, 0, 0, 0, 0, 999],
        )
    )
    prices = pd.DataFrame(dict(oil=1.0, gas=1.0, nok=1.0), index=range(1999, 2006))
    prices.at[2005, "oil"] = 3

    def run(rows, status="Producing"):
        monthly = study.norway_months(rows)
        norway["status"] = status
        return next(study.investment_panel(None, norway, spend, prices, monthly))

    result = run(raw)
    assert result["calendar_months"] == 49
    assert result["positive_real"] == 0
    assert result["positive60_real"] == 1
    assert result["spend60_real"] == pytest.approx(6.2898 * (1 / 1.1 + 6 / 1.1**6) - 10)
    assert result["spend60_fixed"] == pytest.approx(
        6.2898 * (1 / 1.1 + 2 / 1.1**6) - 10
    )
    for incomplete in (raw.drop(30), raw.drop(70)):
        row = run(incomplete)
        assert row["positive_real"] == 0
        assert pd.isna(row["positive60_real"])
    raw.loc[11, "prfPrdOilNetMillSm3"] = 0
    raw.loc[0, "prfPrdOilNetMillSm3"] = 1
    assert run(raw)["calendar_months"] == 60

    # Reports stop in May 2003 (rows 0-40). Only a shut-down field counts the
    # later months as zero sales: 1 MSm3 in December 2000 = 6.2898 MMbbl.
    ended = raw.loc[:40].copy()
    ended.loc[[0, 11], "prfPrdOilNetMillSm3"] = [0, 1]
    assert pd.isna(run(ended)["positive60_real"])
    for row in (run(ended, "Shut down"),):
        assert row["calendar_months"] == 49
        assert row["positive60_real"] == row["positive60_fixed"] == 0
        assert row["spend60_real"] == pytest.approx(6.2898 / 1.1 - 10)
        assert row["spend60_fixed"] == pytest.approx(6.2898 / 1.1 - 10)
    # A gap before the last report still leaves the window incomplete.
    assert pd.isna(run(ended.drop(30), "Shut down")["positive60_real"])


def test_sixty_month_window_refuses_inputs_outside_its_domain():
    from scripts.cost import field_success as study

    months = pd.period_range("2000-01", periods=60, freq="M")
    monthly = pd.DataFrame(dict(code="2", month=months, oil=1.0, liquids=1.0, gas=0.0))
    costs = pd.Series([1.0], index=[1999])
    prices = pd.DataFrame(dict(oil=1.0, gas=1.0), index=range(1999, 2005))
    good = dict(
        monthly=monthly,
        field=2,
        start=2000,
        approval=1999,
        costs=costs,
        prices=prices,
        status="Producing",
    )
    # 12 MMbbl a year at $1, discounted 1-5 years to 1999, less $1 paid in 1999.
    expected = sum(12 / 1.1**t for t in range(1, 6)) - 1
    assert study.equal_window(**good)["spend60_real"] == pytest.approx(expected)
    numpy_ints = dict(field=np.int32(2), start=np.int32(2000), approval=np.int64(1999))
    assert study.equal_window(**{**good, **numpy_ints})["positive60_real"] == 1
    assert study.equal_window(**{**good, "field": "2"})["positive60_real"] == 1
    bad = {
        key: [*INVALID_INPUTS, 2000.0, pd.NaT, pd.NA]
        for key in ("field", "start", "approval", "status")
    }
    bad["field"] += [0, -2, "2.0", " 2"]
    bad["start"] += [1991, 2021, "2000"]
    bad["approval"] += [1991, "1999"]
    bad["status"] += [1, "shut down", "Shut down ", ""]
    for key in ("monthly", "costs", "prices"):
        bad[key] = [None, np.nan, "bad", monthly.drop(columns="gas")[:0]]
    for key, values in bad.items():
        for value in values:
            with pytest.raises(ValueError, match="60-month|tables"):
                study.equal_window(**{**good, key: value})


def test_monthly_fetch_reads_past_the_sodir_page_limit(monkeypatch, tmp_path):
    from scripts.cost import field_success as study

    offsets = []

    class Page:
        def raise_for_status(self):
            pass

        def json(self):
            return dict(
                features=[dict(attributes=dict(OBJECTID=len(offsets)))],
                exceededTransferLimit=len(offsets) == 1,
            )

    def get(url, params, timeout):
        assert url.endswith("/7300/query")
        assert "prfMonth > 0" in params["where"]
        assert params["orderByFields"] == "OBJECTID"
        offsets.append(params["resultOffset"])
        return Page()

    monkeypatch.setattr(study.requests, "get", get)
    study.fetch_months(tmp_path)
    assert offsets == [0, 1]
    assert study.facts(tmp_path, "field_months").OBJECTID.tolist() == [1, 2]

    for invalid in (*INVALID_INPUTS, tmp_path / "missing"):
        with pytest.raises(ValueError, match="directory"):
            study.fetch_months(invalid)
    assert offsets == [0, 1]


def test_within_region_null_preserves_pure_region_signal():
    data = sample()[["field"]]
    data["region"] = ["A", "B"] * 5
    data["size"] = data["share1"] = [0, 1] * 5
    scores = evaluate(data, ["share1"], permutations=999)
    size = scores.loc["All", "share1", "size"]
    assert size.p_adjusted < 0.05
    assert size.p_within == size.p_within_adjusted == 1
    mixed = evaluate(sample(), ["share1"], permutations=999)
    pooled = mixed.loc["All", "share1", "size"]
    assert pooled.p_within < 1
    assert pooled.p_within_adjusted == pytest.approx(
        min(1, pooled.p_within * mixed.p.count())
    )
    assert pd.isna(mixed.loc[("A", "share1", "size"), "p_within"])


@pytest.mark.slow
def test_calendar_power_is_limited_even_with_one_complete_predictor():
    from worldenergydata.analysis.field_success import coverage_power

    assert coverage_power(76, 53, 164, 0.28) == pytest.approx(0.80, abs=0.05)
    assert coverage_power(76, 53, 164, 0.5) < 0.3


@pytest.mark.parametrize(
    "required",
    [
        "No tested factor met the adjusted significance threshold for five-year gross capital coverage. The small samples leave substantial predictive effects unresolved.",
        "| 60 months from startup | 56/76 | 60/76 |",
        "last reports in May 2018 and July 2017",
        "| Startup year plus four | 53/76 | 58/76 |",
        "49 to 60 months (median 54.5)",
        "80% power only for an odds ratio near 0.28 per standard deviation",
        "0.686 and 0.948",
        "5,000,000 shuffles",
        "merged [#2955]",
    ],
)
def test_report_distinguishes_the_review_sensitivity_from_the_calendar_test(required):
    doc = Path("docs/modules/cost/FIELD_SUCCESS.md").read_text(encoding="utf-8")
    assert required in doc


def test_no_pooled_decade_estimate(capsys):
    from scripts.cost import field_success as study

    data = pd.DataFrame(dict(region=["US Gulf"] * 4, share10=[0.754] * 4))
    study.print_summary(data, ["share10"])
    output = capsys.readouterr().out
    assert "median" not in output
    assert "US Gulf share10 4 fields" in output
    doc = Path("docs/modules/cost/FIELD_SUCCESS.md").read_text(encoding="utf-8")
    assert "75.4%" not in doc


def test_report_small_samples_match_the_public_approval_register():
    from worldenergydata.analysis.field_success import MIN_FIELDS

    projects = pd.read_csv("data/modules/cost/promised_delivered.csv")
    matched = projects[projects.promised_million.notna() & (projects.field != "Utgard")]
    decade = matched[matched.years_on_production >= 10]
    gulf = matched[(matched.country == "USA") & (matched.years_on_production >= 1)]
    budgets = gulf[gulf.cost_2026_usd_m.notna() & (gulf.field != "Atlantis")]
    assert len(budgets) == 7 < MIN_FIELDS
    assert len(decade) == 4 < MIN_FIELDS and set(decade.country) == {"USA"}
    doc = Path("docs/modules/cost/FIELD_SUCCESS.md").read_text(encoding="utf-8")
    assert "seven Gulf fields" in doc and "ineligible" in doc
    assert "four Gulf fields and no Norwegian fields" in doc


def test_equal_month_models_exclude_incomplete_fields_and_keep_binary_scoring():
    from scripts.cost.field_success import OUTCOMES, equal_month_scores

    data = sample()
    for key in OUTCOMES:
        if key not in data:
            data[key] = None
    data["region"] = "Norway"
    for scenario in ("real", "fixed"):
        data[f"spend60_{scenario}"] = [-1, -1, 1, 1, 1, 1, 1, 1, None, None]
        data[f"positive60_{scenario}"] = [0, 0, 1, 1, 1, 1, 1, 1, None, None]
        data[f"positive_{scenario}"] = 1
    scores = equal_month_scores(data, permutations=99)
    size = scores.loc["Norway", "positive_real", "size"]
    assert size.n == 8 and size.guess == 0.25
    assert size.base_rate_error == pytest.approx(12 / 49)
    assert scores.loc[("Norway", "spend_fixed", "size"), "n"] == 8


@pytest.fixture
def coverage_sample():
    data = pd.DataFrame(
        dict(
            calendar_months=np.array([49, 50, 59, 60], dtype=np.int32),
            positive_real=np.array([0, 0, 1, 1], dtype=np.int32),
            positive_fixed=[0, 1, 1, 1],
            positive60_real=[None, 1, 0, 1],
            positive60_fixed=[None, 1, 1, 1],
        )
    )
    report = """49 to 60 months (median 54.5)

| Sales window | Historical prices | Approval-year prices |
|---|---:|---:|
| 60 months from startup | 2/3 | 3/3 |
| Startup year plus four | 2/4 | 3/4 |"""
    return data, report


def test_rebuild_checks_both_price_paths_and_calendar_lengths_against_report(
    coverage_sample,
):
    from scripts.cost.field_success import check_coverage

    data, report = coverage_sample
    check_coverage(data, report)
    for key in data:
        changed = data.copy()
        changed.loc[3, key] = 0
        with pytest.raises(ValueError, match="coverage"):
            check_coverage(changed, report)
    headings = "Historical prices | Approval-year prices"
    reversed_prices = report.replace(
        headings, "Approval-year prices | Historical prices"
    )
    for changed in (
        reversed_prices,
        reversed_prices + "\n\n" + report,
        report.replace("|---|", "\n\n|---|"),
        report.replace("2/3 | 3/3", "3/3 | 2/3"),
        report.replace("49 to", "149 to"),
        report.replace("54.5", "55"),
    ):
        with pytest.raises(ValueError, match="coverage"):
            check_coverage(data, changed)


def test_check_reads_utf8_report_with_windows_default(
    coverage_sample, monkeypatch, tmp_path
):
    from scripts.cost import field_success as study

    data, report = coverage_sample
    monkeypatch.setattr(study, "COST", study.COST.resolve())
    monkeypatch.chdir(tmp_path)
    page = Path("docs/modules/cost/FIELD_SUCCESS.md")
    page.parent.mkdir(parents=True)
    page.write_text(report + "\n\nρ", encoding="utf-8")
    monkeypatch.setattr(
        Path, "read_text", partialmethod(Path.read_text, encoding="cp1252")
    )
    monkeypatch.setattr(sys, "argv", ["field_success", ".", "--check"])
    monkeypatch.setattr(study, "build", lambda *_: data)
    scores = pd.DataFrame(columns=["p", "verdict"])
    monkeypatch.setattr(study, "evaluate", lambda *_: scores)
    monkeypatch.setattr(study, "equal_month_scores", lambda *_: scores)
    monkeypatch.setattr(study, "print_summary", lambda *_: None)
    monkeypatch.setattr(study, "coverage_power", lambda *_: 0.0)
    study.main()


@pytest.mark.parametrize("bad", INVALID_INPUTS)
def test_invalid_coverage_inputs_are_refused(coverage_sample, bad):
    from scripts.cost.field_success import check_coverage

    data, report = coverage_sample
    for key in data:
        changed = data.astype(object)
        changed.at[3, key] = bad
        with pytest.raises(ValueError, match="coverage"):
            check_coverage(changed, report)
    with pytest.raises(ValueError, match="coverage"):
        check_coverage(bad, report)
    with pytest.raises(ValueError, match="coverage"):
        check_coverage(data, bad)


def test_coverage_needs_nonempty_paired_samples(coverage_sample):
    from scripts.cost.field_success import coverage_lines

    data, _ = coverage_sample
    for changed in (
        data.iloc[:0],
        data.drop(columns="positive_fixed"),
        data.assign(calendar_months=np.nan),
        data.assign(positive60_real=np.nan),
        data.assign(positive60_real=np.nan, positive60_fixed=np.nan),
        data.assign(positive_real=[0, 0, 0.5, 1.5]),
        data.assign(calendar_months=[49, 50.5, 58.5, 60]),
    ):
        with pytest.raises(ValueError, match="coverage"):
            list(coverage_lines(changed))
