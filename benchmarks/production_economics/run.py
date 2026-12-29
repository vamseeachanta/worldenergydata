"""Run the production and economics benchmark.

Topics: decline, EUR, units, NPV, IRR, MIRR, payback and escalation.

Every case in ``cases.yaml`` goes through the public API of its module. The
script prints one line per case (PASS or FAIL, worst error against tolerance)
and a pass count.

Usage::

    python benchmarks/production_economics/run.py [--cases PATH] [--id CASE_ID ...]

Exit status is 0 when the run completes, whatever the pass count: a failing
case is a finding to report, not a broken benchmark. ``--strict`` exits 1 when
any case fails.

Case format (see cases.yaml for the full description):

* ``call``: ``"package.module:function"`` or ``"package.module:Class.method"``.
* ``instance``: constructor spec for a method call.
* ``args`` / ``kwargs``: inputs. A value ``{new: "module:Callable", args, kwargs}``
  calls a class or function and passes the result; ``{const: "module:NAME"}``
  reads a module constant; ``{array: [...]}`` is a float numpy array;
  ``{int_array: [...]}`` an int64 numpy array; ``{int64: n}`` is a
  ``numpy.int64`` and ``{float64: x}`` a ``numpy.float64``; ``{nan: true}`` is
  ``float("nan")``.
* ``adapter``: name of an adapter below, for cases whose inputs need more than
  one call; it takes ``inputs`` and returns a dict of outputs.
* ``outputs``: output name -> path into the result. Path steps are separated
  by ``.``; a step is an attribute, a mapping key, a column of a DataFrame or
  an integer index (into a list, tuple, array or pandas Series). An empty path
  is the result itself.
* ``expected``: output name -> expected value (number, string, bool or null).
  ``.inf`` is matched exactly and ``.nan`` expects NaN. The output name
  ``error`` expects the call to raise: its value is an exception class name
  (for example ``ValueError``); the raised exception passes when that name is
  its class or one of its base classes.
* ``tolerance``: ``{rel: x}`` and/or ``{abs: x}``; a mapping keyed by output
  name overrides it for that output.
* ``units``: unit of every kwarg or adapter input and every expected output.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import math
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_CASES = HERE / "cases.yaml"


# ---------------------------------------------------------------------------
# Resolution of the case description into calls
# ---------------------------------------------------------------------------
def _resolve(target: str) -> Any:
    module_name, _, attr = target.partition(":")
    if not attr:
        raise ValueError(f"target {target!r} must be 'module:name'")
    obj: Any = importlib.import_module(module_name)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


def _build(value: Any) -> Any:
    if isinstance(value, dict):
        if "new" in value:
            factory = _resolve(value["new"])
            return factory(
                *[_build(v) for v in value.get("args", [])],
                **{k: _build(v) for k, v in value.get("kwargs", {}).items()},
            )
        if "const" in value:
            return _resolve(value["const"])
        if "array" in value:
            return np.asarray([_build(v) for v in value["array"]], dtype=float)
        if "int_array" in value:
            return np.asarray(value["int_array"], dtype=np.int64)
        if "int64" in value:
            return np.int64(value["int64"])
        if "float64" in value:
            return np.float64(value["float64"])
        if "nan" in value:
            return float("nan")
        return {k: _build(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_build(v) for v in value]
    return value


def _step(obj: Any, step: str) -> Any:
    if step.lstrip("-").isdigit():
        if isinstance(obj, (list, tuple, np.ndarray)):
            return obj[int(step)]
        if hasattr(obj, "iloc"):  # pandas Series
            return obj.iloc[int(step)]
    if isinstance(obj, dict):
        return obj[step]
    if hasattr(obj, "columns") and step in obj.columns:  # pandas DataFrame
        return obj[step]
    return getattr(obj, step)


def _extract(result: Any, path: str) -> Any:
    value = result
    for step in path.split("."):
        if step:
            value = _step(value, step)
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.reshape(-1)[0]
    if isinstance(value, np.generic):
        value = value.item()
    return value


# ---------------------------------------------------------------------------
# Adapters: cases that need more than one call
# ---------------------------------------------------------------------------
ADAPTERS: dict[str, tuple[Callable[[dict], dict], dict]] = {}


def adapter(name: str, units: dict[str, str]):
    def register(fn):
        ADAPTERS[name] = (fn, units)
        return fn

    return register


_FIT_UNITS = {
    "model": "-",
    "b": "-",
    "qi": "bbl/month",
    "Di": "1/month",
    "n_months": "-",
    "economic_limit": "bbl/month",
    "qi_fit": "bbl/month",
    "Di_fit": "1/month",
    "b_fit": "-",
    "eur_bbl": "bbl",
    "r_squared": "-",
}


@adapter("arps_fit", _FIT_UNITS)
def _arps_fit(inp: dict) -> dict:
    """Exact Arps history (closed-form month-end rates, months 1..n) fitted by
    ArpsDeclineCurve.fit. A correct fit returns the generating qi, Di and b."""
    import pandas as pd

    from worldenergydata.production.forecast.decline import ArpsDeclineCurve

    b = {"exponential": 0.0, "harmonic": 1.0}.get(inp["model"], inp.get("b"))
    t = np.arange(1, int(inp["n_months"]) + 1, dtype=float)
    if b == 0.0:
        q = inp["qi"] * np.exp(-inp["Di"] * t)
    else:
        q = inp["qi"] / (1.0 + b * inp["Di"] * t) ** (1.0 / b)
    history = pd.DataFrame({"month": t.astype(int), "rate_bbl": q})
    fit = ArpsDeclineCurve().fit(
        history, model=inp["model"], economic_limit=inp["economic_limit"]
    )
    return {
        "qi_fit": fit.qi,
        "Di_fit": fit.Di,
        "b_fit": fit.b,
        "eur_bbl": fit.eur_bbl,
        "r_squared": fit.r_squared,
    }


_ESC_UNITS = {"base_year": "yr", "target_year": "yr", "factor": "-"}


@functools.lru_cache(maxsize=1)
def _held_escalator():
    from worldenergydata.cost.escalation import CostEscalator
    from worldenergydata.cost.escalation_mcp import DATASET, PUBLIC_COMPONENTS
    from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

    rows = [
        row
        for row in read_timeseries_csv(ROOT / DATASET)
        if row.component.value in PUBLIC_COMPONENTS
    ]
    return CostEscalator(rows)


@adapter("escalation_held_ppi", _ESC_UNITS)
def _escalation_held_ppi(inp: dict) -> dict:
    """CostEscalator.factor(public_only=True) on the held public BLS PPI rows."""
    base = inp["base_year"]
    target = inp["target_year"]
    if inp.get("numpy_years"):
        base, target = np.int64(base), np.int64(target)
    return {"factor": _held_escalator().factor(base, target, public_only=True).factor}


_MCP_UNITS = {
    "amount_usd": "USD",
    "base_year": "yr",
    "target_year": "yr",
    "round_trip_factor": "-",
}


@adapter("escalation_mcp_round_trip", _MCP_UNITS)
def _escalation_mcp_round_trip(inp: dict) -> dict:
    """cost_escalation_factor there and back: the product of the two factors."""
    from worldenergydata.cost.escalation_mcp import mcp_tool

    there = mcp_tool(
        {
            "amount_usd": inp["amount_usd"],
            "base_year": inp["base_year"],
            "target_year": inp["target_year"],
        }
    )
    back = mcp_tool(
        {
            "amount_usd": inp["amount_usd"],
            "base_year": inp["target_year"],
            "target_year": inp["base_year"],
        }
    )
    return {"round_trip_factor": there["factor"] * back["factor"]}


# ---------------------------------------------------------------------------
# Comparison and reporting
# ---------------------------------------------------------------------------
def _within(actual: Any, expected: Any, tol: dict) -> tuple[bool, float | None]:
    if isinstance(expected, (bool, str)) or expected is None:
        return actual == expected, None
    if isinstance(expected, float) and math.isnan(expected):
        ok = isinstance(actual, (int, float)) and math.isnan(float(actual))
        return ok, None
    if isinstance(expected, float) and math.isinf(expected):
        return actual == expected, None
    if actual is None or isinstance(actual, (str, bool)):
        return False, None
    actual = float(actual)
    if not math.isfinite(actual):
        return False, math.inf
    error = actual - expected
    rel = abs(error) / abs(expected) if expected else (math.inf if error else 0.0)
    ok = ("abs" in tol and abs(error) <= tol["abs"]) or (
        "rel" in tol and rel <= tol["rel"]
    )
    return ok, rel


def _tolerance_for(case: dict, name: str) -> dict:
    tol = case.get("tolerance", {"rel": 1e-9})
    if name in tol and isinstance(tol[name], dict):
        return tol[name]
    return {k: v for k, v in tol.items() if k in ("rel", "abs")}


def _check_units(case: dict) -> None:
    units = case.get("units") or {}
    keys = set(case.get("expected", {})) - {"error"}
    if "adapter" in case:
        keys |= set(case.get("inputs", {}))
        _, declared = ADAPTERS[case["adapter"]]
        for key in keys:
            if key in units and key in declared and units[key] != declared[key]:
                raise ValueError(
                    f"unit of {key!r} is {units[key]!r}; adapter takes {declared[key]!r}"
                )
    else:
        keys |= set(case.get("kwargs", {}))
    missing = sorted(k for k in keys if k not in units)
    if missing:
        raise ValueError(f"units missing for {missing}")


def _no_numeric_strings(value: Any, where: str) -> None:
    """PyYAML reads 1.0e8 (no exponent sign) as a string; refuse it."""
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return
        raise ValueError(f"{where}: {value!r} is a string; write numbers like 1.0e+8")
    if isinstance(value, dict):
        for key, item in value.items():
            _no_numeric_strings(item, f"{where}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _no_numeric_strings(item, f"{where}[{index}]")


def _call(case: dict) -> Any:
    """Run the case's call (or adapter) and return the raw result."""
    if "adapter" in case:
        fn, _ = ADAPTERS[case["adapter"]]
        return fn(dict(case["inputs"]))
    target = case["call"]
    args = [_build(v) for v in case.get("args", [])]
    kwargs = {k: _build(v) for k, v in case.get("kwargs", {}).items()}
    if "instance" in case:
        member = target.partition(":")[2].rpartition(".")[2]
        return getattr(_build(case["instance"]), member)(*args, **kwargs)
    return _resolve(target)(*args, **kwargs)


def run_case(case: dict) -> dict:
    """Run one case; return its outputs, comparison rows and verdict."""
    _check_units(case)
    for key in ("args", "kwargs", "inputs", "instance"):
        _no_numeric_strings(case.get(key), key)
    expected = case["expected"]
    if "error" in expected:
        try:
            returned = _call(case)
        except Exception as exc:  # the expected outcome: the call refuses the input
            names = {cls.__name__ for cls in type(exc).__mro__}
            outputs = {
                "error": (
                    expected["error"]
                    if expected["error"] in names
                    else type(exc).__name__
                )
            }
        else:
            outputs = {"error": f"no error (returned {returned!r})"}
    else:
        result = _call(case)
        if "adapter" in case:
            outputs = {name: result[name] for name in expected}
        else:
            paths = case.get("outputs", {})
            outputs = {
                name: _extract(result, paths.get(name, name if paths else ""))
                for name in expected
            }
    rows = []
    for name, value in expected.items():
        ok, rel = _within(outputs[name], value, _tolerance_for(case, name))
        rows.append(
            {
                "output": name,
                "expected": value,
                "actual": outputs[name],
                "rel_error": rel,
                "passes": ok,
            }
        )
    return {"id": case["id"], "passes": all(r["passes"] for r in rows), "rows": rows}


def load_cases(path: Path = DEFAULT_CASES) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    ids = [c["id"] for c in cases]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"duplicate case ids: {sorted(duplicates)}")
    return cases


def run(cases: list[dict]) -> list[dict]:
    results = []
    for case in cases:
        try:
            results.append(run_case(case))
        except Exception as exc:  # a crash is a failing case, reported with its error
            results.append(
                {
                    "id": case["id"],
                    "passes": False,
                    "rows": [],
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return results


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


def report(results: list[dict], out=sys.stdout) -> int:
    passed = sum(r["passes"] for r in results)
    for r in results:
        tag = "PASS" if r["passes"] else "FAIL"
        if "error" in r:
            print(f"{tag}  {r['id']}: {r['error']}", file=out)
            continue
        worst = max((row["rel_error"] or 0.0 for row in r["rows"]), default=0.0)
        print(f"{tag}  {r['id']}  max rel error {worst:.2e}", file=out)
        for row in r["rows"]:
            if not row["passes"]:
                print(
                    f"        {row['output']}: expected {_fmt(row['expected'])}, "
                    f"got {_fmt(row['actual'])}",
                    file=out,
                )
    print(f"\n{passed}/{len(results)} cases pass", file=out)
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--id", action="append", help="run only these case ids")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 if any case fails"
    )
    args = parser.parse_args(argv)
    cases = load_cases(args.cases)
    if args.id:
        cases = [c for c in cases if c["id"] in set(args.id)]
    results = run(cases)
    passed = report(results)
    return 1 if args.strict and passed < len(results) else 0


if __name__ == "__main__":
    sys.exit(main())
