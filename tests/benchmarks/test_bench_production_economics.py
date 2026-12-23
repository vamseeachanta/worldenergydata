"""Production and economics benchmark: every case in benchmarks/production_economics/cases.yaml.

Each case runs through the public API (benchmarks/production_economics/run.py)
and is compared with a published example, a standard or a hand-checked closed
form. A case that disagrees is a finding with an open issue; it is marked
xfail (strict) here until the module is fixed, so a fix shows up as XPASS.
"""

from __future__ import annotations

import importlib
import importlib.util
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "benchmarks" / "production_economics" / "run.py"

_spec = importlib.util.spec_from_file_location("bench_production_economics_run", RUNNER)
run = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = run
_spec.loader.exec_module(run)

CASES = run.load_cases()

# Import every scored module once at collection, so first-import time (plotly,
# scipy, pandas) is not charged to whichever case happens to run first.
for _module in sorted({c["function"].partition(":")[0] for c in CASES}):
    importlib.import_module(_module)

# Case id -> issue for a known discrepancy (do not change the module here).
KNOWN_GAPS: dict[str, str] = {
    "decline-nan-time-refused": "#2648: common.decline returns NaN for a NaN time",
    "units-gallon-to-litre": "#2649: UNIT_CONVERSIONS GAL->L is 3.785, not 3.785411784",
    "units-litre-to-barrel": "#2649: UNIT_CONVERSIONS L->BBL is 0.00629, not 0.0062898",
    "units-pound-to-kilogram": "#2649: UNIT_CONVERSIONS LB->KG is 0.4536, not 0.45359237",
    "units-short-ton-to-tonne": (
        "#2649: UNIT_CONVERSIONS SHORT_TON->TONNE is 0.9072, not 0.90718474"
    ),
    "units-btu-to-mwh": "#2649: UNIT_CONVERSIONS BTU->MWH is 2.931e-7, not 2.9307107e-7",
    "units-registry-bbl-to-tonne-oil": "#2650: BBL_TO_TONNE 0.136428 is not 1/7.33 = 0.1364256",
    "npv-fdas-rate-minus-one-refused": (
        "#2651: calculate_npv at -1.0 raises ValueError, "
        "not FinancialCalculationError"
    ),
    "npv-mid-year-nan-rate-refused": "#2652: mid_year_npv returns NaN for a NaN rate",
    "npv-mid-year-nan-cash-flow-refused": "#2652: mid_year_npv returns NaN for a missing year",
    "mirr-dcf-nan-finance-rate-refused": (
        "#2653: calculate_mirr returns a finite MIRR for a NaN finance rate"
    ),
}

SOURCE_TYPES = {
    "textbook",
    "standard",
    "regulator",
    "published_example",
    "hand_calculation",
}

# Topics the benchmark must keep covering (case id prefix -> minimum count).
TOPICS = {
    "decline-": 10,
    "eur-": 8,
    "fit-": 3,
    "fdas-": 3,
    "eia-": 2,
    "mhyp-": 3,
    "units-": 12,
    "npv-": 10,
    "irr-": 8,
    "mirr-": 5,
    "payback-": 5,
    "escalation-": 5,
}


def _param(case):
    marks = []
    if case["id"] in KNOWN_GAPS:
        marks.append(pytest.mark.xfail(reason=KNOWN_GAPS[case["id"]], strict=True))
    return pytest.param(case, id=case["id"], marks=marks)


@pytest.mark.parametrize("case", [_param(c) for c in CASES])
def test_case_matches_reference(case):
    result = run.run_case(case)
    failures = [
        f"{row['output']}: expected {row['expected']!r}, got {row['actual']!r}"
        for row in result["rows"]
        if not row["passes"]
    ]
    assert result["passes"], "; ".join(failures)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_is_documented(case):
    source = case["source"]
    assert source["type"] in SOURCE_TYPES
    assert source["ref"].strip()
    assert case.get("hand_calculation", "").strip(), "show the arithmetic"
    assert case["function"].count(":") == 1
    assert case["expected"]
    run._check_units(case)  # every input and output carries a unit


def test_case_count_in_range():
    assert 40 <= len(CASES) <= 100


def test_unusual_inputs_are_covered():
    """Limits and unusual inputs: zero, NaN, NumPy integers, b = 0 and b = 1."""
    text = (RUNNER.parent / "cases.yaml").read_text(encoding="utf-8")
    assert text.count("{nan: true}") >= 10
    assert text.count("int64") >= 10
    assert sum("zero" in c["id"] for c in CASES) >= 4
    assert any(c["id"].endswith("harmonic-b1") for c in CASES)
    assert any(c["id"].endswith("b0-is-exponential") for c in CASES)


def test_error_cases_name_an_exception():
    for case in CASES:
        if "error" in case["expected"]:
            assert case["expected"]["error"].endswith(("Error", "Applicable")), case[
                "id"
            ]


def test_topics_are_covered():
    for prefix, minimum in TOPICS.items():
        count = sum(c["id"].startswith(prefix) for c in CASES)
        assert count >= minimum, f"{prefix}: {count} cases, want {minimum}"


def test_known_gaps_name_existing_cases():
    ids = {c["id"] for c in CASES}
    assert set(KNOWN_GAPS) <= ids


def test_runner_prints_pass_count():
    out = io.StringIO()
    results = run.run(CASES)
    passed = run.report(results, out=out)
    assert f"{passed}/{len(CASES)} cases pass" in out.getvalue()
    assert passed == len(CASES) - len(KNOWN_GAPS)


# Worked calculations the second reader re-derived: (case id, expression as
# printed in hand_calculation, Python form). The printed expression must stay
# in the case and must reproduce the stored answer within the case tolerance.
DERIVATIONS = [
    (
        "decline-b2-above-harmonic",
        "1000/sqrt(1 + 2 x 0.1 x 12)",
        "1000 / (1 + 2 * 0.1 * 12) ** 0.5",
        "q",
    ),
    (
        "irr-numpy-financial-negative-rate",
        "r = 0.74^(1/3) - 1",
        "0.74 ** (1 / 3) - 1",
        "irr",
    ),
    (
        "mirr-excel-five-years",
        "(217,297.49504/120,000)^(1/5) - 1",
        "(217297.49504 / 120000) ** (1 / 5) - 1",
        "mirr",
    ),
    (
        "mirr-dcf-schedule-excel-five-years",
        "(217,297.49504/120,000)^(1/5) - 1",
        "(217297.49504 / 120000) ** (1 / 5) - 1",
        "mirr",
    ),
]


@pytest.mark.parametrize("case_id, printed, expr, output", DERIVATIONS)
def test_worked_calculation_reproduces_answer(case_id, printed, expr, output):
    case = next(c for c in CASES if c["id"] == case_id)
    text = case["hand_calculation"] + " " + case["source"]["ref"]
    assert printed in " ".join(text.split()), f"{case_id}: derivation not shown"
    value = eval(expr, {"__builtins__": {}})  # literal arithmetic only
    assert value == pytest.approx(
        case["expected"][output], rel=case["tolerance"]["rel"]
    )
