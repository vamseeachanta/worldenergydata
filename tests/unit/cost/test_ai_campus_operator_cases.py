"""Return with other operators' prices: stored results against a second, separate calculation."""

import shutil

import pytest

from worldenergydata.cost import ai_campus_economics as ace
from worldenergydata.cost import ai_campus_operator_cases as oc
from worldenergydata.cost import megaprojects as mp


@pytest.fixture(scope="module")
def results():
    return {r["CASE_ID"]: r for r in oc.load_results()}


def _net(x, price, life, facility, it):
    """After-tax yearly cash in USD billion for 1 GW, written out without the model code."""
    life, n = int(life), 4 + 3 * int(life)
    capex, margin = [0.0] * n, [0.0] * n
    for year, share in enumerate(x["facility_phasing"]):
        capex[year] += share * facility
    power = 1.2 * 8760 * 0.8 * 85.1 / 1e6  # USD million per MW of IT load a year
    for start in (3, 4):  # two blocks of 500 MW, power after three and four years
        for term in range(3):
            capex[start + term * life - 1] += 0.5 * it
        for year in range(start, start + 3 * life):
            margin[year] += 0.5 * (price - power - 0.309)
    deduct = [0.85 * c for c in capex]
    for year, c in enumerate(capex):
        for k in range(5):
            deduct[min(year + k, n - 1)] += 0.15 * c / 5
    return [m - c - 0.21 * (m - d) for m, c, d in zip(margin, capex, deduct)]


def _npv(flows, rate):
    return sum(f / (1 + rate) ** (i + 0.5) for i, f in enumerate(flows))


def test_every_case_by_a_second_calculation(results):
    x = ace.values()
    assert len(results) == 14
    for r in results.values():
        flows = _net(
            x,
            float(r["PRICE_MM_PER_MW_YEAR"]),
            float(r["TERM_YEARS"]),
            float(r["FACILITY_MM_PER_MW"]),
            float(r["IT_MM_PER_MW"]),
        )
        for rate in (8, 10, 12):
            assert _npv(flows, rate / 100) == pytest.approx(
                float(r[f"NPV_{rate}_USD_BN"]), abs=0.051
            )
        # The stored return is rounded to 0.1 %, so the NPV changes sign around it.
        irr = float(r["IRR_PCT"]) / 100
        assert _npv(flows, irr - 0.0006) > 0 > _npv(flows, irr + 0.0006)


def test_breakeven_price_gives_zero_npv(results):
    x = ace.values()
    for r in results.values():
        flows = _net(
            x,
            float(r["BREAKEVEN_10_MM_PER_MW_YEAR"]),
            float(r["TERM_YEARS"]),
            float(r["FACILITY_MM_PER_MW"]),
            float(r["IT_MM_PER_MW"]),
        )
        assert _npv(flows, 0.10) == pytest.approx(0, abs=0.04)


def test_present_cases_are_the_published_ones(results):
    base, late = results["present_base"], results["present_late_2026"]
    assert (base["IRR_PCT"], base["NPV_8_USD_BN"]) == ("5.6", "-4.1")
    assert (late["IRR_PCT"], late["NPV_8_USD_BN"]) == ("15.0", "18.2")
    assert {base["OPERATOR"], late["OPERATOR"]} == {"IREN"}


def test_cases_use_only_stated_prices_and_terms(results):
    stated = {
        (r["OPERATOR"], r["PRICE_MM_PER_MW_YEAR"], r["TERM_YEARS"])
        for r in results.values()
        if r["CONTRACT_ID"]
    }
    assert stated == {
        ("CoreWeave", "20", "4"),
        ("CoreWeave", "20", "5"),
        ("CoreWeave", "25", "4"),
        ("CoreWeave", "25", "5"),
        ("Nebius", "20", "5"),
        ("Nebius", "25", "5"),
    }
    # A floor price stays marked as a floor.
    for r in results.values():
        assert (r["OPERATOR"] == "Nebius") == r["PRICE_MEANING"].startswith("floor")


def _copy(tmp_path):
    target = mp.curated_dir(tmp_path)
    target.mkdir(parents=True)
    for name in (ace.INPUTS_CSV, ace.SOURCES_CSV, oc.CONTRACTS_CSV, oc.RESULTS_CSV):
        shutil.copy(mp.curated_dir() / name, target / name)
    return target


def test_stale_results_are_refused(tmp_path):
    target = _copy(tmp_path)
    path = target / ace.INPUTS_CSV
    old = "it_rate_2026_mm_per_mw,40"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, "it_rate_2026_mm_per_mw,41"), encoding="utf-8")
    with pytest.raises(ValueError, match="IT_MM_PER_MW differs"):
        oc.load_results(tmp_path)


def test_contract_without_a_length_is_refused(tmp_path, monkeypatch):
    _copy(tmp_path)
    row = ("short", "coreweave_short_contracts_2026q3", "LOW", "MAX", "floor", "none")
    monkeypatch.setattr(oc, "STATED", (row,))
    with pytest.raises(ValueError, match="no stated price or contract length"):
        oc.cases(tmp_path)
