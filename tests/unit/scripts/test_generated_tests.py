"""Exercise the public command and run its output against repository code."""

import io
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.reusable import generated_tests

ROOT = Path(__file__).resolve().parents[3]
SPECS = ROOT / "tests/fixtures/generated_tests"
EXAMPLES = {
    "frozen-inputs": ["frozen_inputs"],
    "mcp-parity": ["mcp_tools"],
    "download-budgets": ["download_clients"],
    "numeric-refusals": ["numeric_columns", "numeric_inputs"],
}


def generate(command, source, target, *flags):
    stdout, stderr = io.StringIO(), io.StringIO()
    code = 0
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            generated_tests.main([command, str(source), "-o", str(target), *flags])
        except SystemExit as error:
            code = error.code
    return SimpleNamespace(
        returncode=code, stdout=stdout.getvalue(), stderr=stderr.getvalue()
    )


@pytest.mark.nightly_only
def test_generated_modules_run_offline(tmp_path):
    outputs = []
    for command, names in EXAMPLES.items():
        for name in names:
            target = tmp_path / f"test_{name}.py"
            run = generate(command, SPECS / f"{name}.yml", target)
            assert run.returncode == 0, run.stderr
            outputs.append(target)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", *outputs],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" not in result.stdout
    assert "passed" in result.stdout


def test_dry_and_repeat_never_replace_a_test(tmp_path):
    target = tmp_path / "test_example.py"
    args = "numeric-refusals", SPECS / "numeric_inputs.yml", target
    preview = generate(*args, "--dry")
    assert preview.returncode == 0, preview.stderr
    assert not target.exists()
    assert generate(*args).returncode == 0
    assert target.read_text() == preview.stdout
    stamp = target.stat().st_mtime_ns
    assert generate(*args).returncode == 0
    assert target.stat().st_mtime_ns == stamp
    target.write_text("# hand written\n")
    assert generate(*args).returncode != 0
    assert target.read_text() == "# hand written\n"


@pytest.mark.parametrize(
    "name,old,new",
    [
        ("numeric_columns", "prohibit_separators: true", "prohibit_separators: false"),
        ("numeric_inputs", "TypeError", "Exception"),
        ("numeric_inputs", "TypeError", "TypeError\n  waiver: yes"),
        ("numeric_inputs", "TypeError", "TypeError\n  exception: ValueError"),
        ("numeric_inputs", "int32", "timedelta64"),
        ("numeric_inputs", "max_bytes: 10", "max_bytes: 12:30"),
        ("numeric_inputs", "max_bytes: 10", "max_bytes: 010"),
        ("numeric_inputs", "max_bytes: 10", "max_bytes: 1_0"),
        ("numeric_columns", "[5.0, 1.0]", "[5.0, 1:30]"),
        ("numeric_columns", "true", "yes"),
        ("download_clients", "raw/gas-production.xlsx", "../other"),
        ("mcp_tools", "bsee_well_status.json", "missing.json"),
        ("mcp_tools", "rel: 0", "rel: .nan"),
        ("frozen_inputs", "write_well_status_snapshot", "__dict__"),
    ],
)
def test_invalid_review_cannot_publish(tmp_path, name, old, new):
    source = tmp_path / "bad.yml"
    body = (SPECS / f"{name}.yml").read_text()
    assert old in body
    source.write_text(body.replace(old, new, 1))
    target = tmp_path / "test_bad.py"
    command = next(key for key, names in EXAMPLES.items() if name in names)
    result = generate(command, source, target)
    assert result.returncode != 0 and "error:" in result.stderr
    assert not target.exists()


@pytest.mark.parametrize("actual", [{"v": True}, {"v": 2}, {"v": 1, "extra": 0}, {}])
def test_exact_json_comparison_rejects_drift(actual):
    with pytest.raises(AssertionError):
        generated_tests.compare(actual, {"v": 1}, rel=0, abs_tol=0)


@pytest.mark.parametrize(
    "command, source",
    [(command, name) for command, names in EXAMPLES.items() for name in names],
)
def test_each_spec_expands_two_targets(command, source, tmp_path):
    target = tmp_path / "test_contract.py"
    result = generate(command, SPECS / f"{source}.yml", target)
    assert result.returncode == 0, result.stderr
    compile(target.read_bytes(), str(target), "exec")
    rows = yaml.safe_load((SPECS / f"{source}.yml").read_text())
    cases = list(generated_tests.cases(command, rows))
    assert len({case.call for _, case, _ in cases}) >= 2
    assert len({name for name, _, _ in cases}) == len(cases)


def test_output_cannot_follow_symlink_or_escape(tmp_path):
    folder = tmp_path / "link"
    folder.symlink_to(tmp_path, target_is_directory=True)
    source = SPECS / "numeric_inputs.yml"
    for dest in (
        folder / "test_link.py",
        folder / ".." / "test_other.py",
        tmp_path / "run.py",
    ):
        assert generate("numeric-refusals", source, dest).returncode != 0
        assert not dest.exists()


def test_float_tolerance_does_not_waive_provenance_or_errors():
    expected = {
        "values": [1.0],
        "source": {"file": "original", "value": 1.0},
        "error": "missing",
    }
    actual = dict(expected, values=[1.0001])
    generated_tests.compare(actual, expected, rel=0.001, abs_tol=0)
    for change in (
        {"source": {"file": "changed", "value": 1.0}},
        {"error": None},
        {"source": {"file": "original", "value": 1.0001}},
    ):
        with pytest.raises(AssertionError):
            generated_tests.compare(actual | change, expected, rel=0.001, abs_tol=0)


def test_refused_cases_require_an_explicit_exception(monkeypatch):
    doc = {
        "cases": [{"input": {}, "expected": {"result": 1}}],
        "refused": [{"input": {"value": None}, "field": "value"}],
    }
    monkeypatch.setattr(generated_tests.Parity, "document", lambda self: doc)
    spec = yaml.safe_load((SPECS / "mcp_tools.yml").read_text())[0]
    spec["dependencies"] = {}
    with pytest.raises(ValueError, match="exception"):
        generated_tests.Parity(**spec).variants()
    case = generated_tests.Parity(**spec, exception="ValueError")

    def refuse(payload):
        error = ValueError("bad value")
        error.field = "value"
        raise error

    monkeypatch.setattr(generated_tests, "resolve", lambda target: refuse)
    case.check(case.variants()[1], None, monkeypatch)


@pytest.mark.parametrize(
    "text",
    [
        "12:30",
        "1:30.5",
        "010",
        "0x10",
        "0b10",
        "1_000",
        "1_0.5",
        ".inf",
        "-.inf",
        ".nan",
        "yes",
        "No",
        "on",
        "OFF",
        "True",
        "!!int 12:30",
        "!!float 1:30",
    ],
)
def test_ambiguous_yaml_scalars_are_refused(text):
    with pytest.raises(ValueError, match="ambiguous YAML"):
        yaml.load(f"value: {text}", Loader=generated_tests.ReviewLoader)


@pytest.mark.parametrize(
    "text,value",
    [
        ("10", 10),
        ("0", 0),
        ("-3", -3),
        ("+7", 7),
        ("0.125", 0.125),
        (".5", 0.5),
        ("1.0e+3", 1000.0),
        ("2.", 2.0),
        ("true", True),
        ("false", False),
        ('"12:30"', "12:30"),
        ("'010'", "010"),
        ("1e5", "1e5"),
        ("~", None),
    ],
)
def test_plain_yaml_scalars_load_unchanged(text, value):
    loaded = yaml.load(f"value: {text}", Loader=generated_tests.ReviewLoader)["value"]
    assert loaded == value and type(loaded) is type(value)


def example(source, name):
    rows = yaml.safe_load((SPECS / f"{source}.yml").read_text())
    return next(row for row in rows if row["id"] == name)


@pytest.mark.parametrize("name", ["ukcs_oil", "brazil_oil"])
def test_empty_production_frame_is_a_configuration_error(name):
    case = generated_tests.Column(**example("numeric_columns", name))
    case.args[1] = []
    with pytest.raises(ValueError, match=f"{name}: factory .* returned no rows"):
        case.check("grouped", None, None)


@pytest.mark.parametrize(
    "records,message",
    [
        ([], "no rows"),
        ([{"other": 1}], "no oil_bbl column"),
        (lambda: __import__("pandas").DataFrame({"other": [1]}), "no oil_bbl column"),
        (lambda: __import__("pandas").DataFrame({"oil_bbl": []}), "no rows"),
    ],
)
def test_column_factory_without_a_mutable_value_is_refused(
    records, message, monkeypatch
):
    case = generated_tests.Column(**example("numeric_columns", "ukcs_oil"))
    make = records if callable(records) else lambda: [dict(r) for r in records]
    loader = SimpleNamespace(**{case.method: lambda frame: None})
    targets = {case.factory: lambda *args: make(), case.call: lambda: loader}
    monkeypatch.setattr(generated_tests, "resolve", targets.__getitem__)
    with pytest.raises(ValueError, match=message):
        case.check("grouped", None, None)


@pytest.mark.parametrize("dtype", ["int32", "int64"])
@pytest.mark.parametrize(
    "name", ["anp_budget", pytest.param("arps_months", marks=pytest.mark.slow)]
)
def test_accepted_numpy_result_must_match_integer(name, dtype, monkeypatch):
    import numpy as np

    case = generated_tests.Duration(**example("numeric_inputs", name))
    original = case.invoke()

    def wrong_result(**kwargs):
        value = kwargs[case.parameter]
        if isinstance(value, np.integer):
            kwargs[case.parameter] = 6 if name == "arps_months" else int(value) * 1000
        return original(**kwargs)

    monkeypatch.setattr(generated_tests.Duration, "invoke", lambda self: wrong_result)
    with pytest.raises(AssertionError):
        case.check(dtype, None, monkeypatch)


@pytest.mark.parametrize("shape", ["empty", "repeated"])
def test_accepted_numpy_result_must_keep_scalar_shape(shape, monkeypatch):
    import numpy as np

    case = generated_tests.Duration(**example("numeric_inputs", "anp_budget"))
    original = case.invoke()

    def array_result(**kwargs):
        value = kwargs[case.parameter]
        if isinstance(value, np.integer):
            result = original(**{**kwargs, case.parameter: int(value)})
            return np.array([]) if shape == "empty" else np.array([result, result])
        return original(**kwargs)

    monkeypatch.setattr(generated_tests.Duration, "invoke", lambda self: array_result)
    with pytest.raises(AssertionError):
        case.check("int32", None, monkeypatch)


@pytest.mark.parametrize(
    "actual",
    [
        "empty",
        "repeated",
        "float_array",
        "nan_array",
        "none",
        "text",
        "bool",
        "numpy_bool",
        "complex",
        "timedelta",
        "masked",
    ],
)
def test_compare_result_refuses_a_missing_or_reshaped_result(actual):
    import numpy as np

    values = {
        "empty": np.array([]),
        "repeated": np.array([10, 10]),
        "float_array": np.array([10.0]),
        "nan_array": np.array([np.nan]),
        "none": None,
        "text": "10",
        "bool": True,
        "numpy_bool": np.True_,
        "complex": 10 + 0j,
        "timedelta": np.timedelta64(10),
        "masked": np.ma.masked,
    }
    expected = 1 if actual in ("bool", "numpy_bool") else 10
    with pytest.raises(AssertionError):
        generated_tests.compare_result(values[actual], expected)


@pytest.mark.parametrize("mask", ["partial", "all"])
@pytest.mark.parametrize("side", ["actual", "expected"])
def test_compare_result_refuses_masked_arrays(mask, side):
    import numpy as np

    complete = np.array([1.0, 2.0, 3.0])
    missing = (
        np.ma.masked_invalid([1.0, np.nan, 3.0])
        if mask == "partial"
        else np.ma.masked_all(complete.shape)
    )
    actual, expected = (missing, complete) if side == "actual" else (complete, missing)
    with pytest.raises(AssertionError):
        generated_tests.compare_result(actual, expected)


@pytest.mark.parametrize("dtype", ["int32", "int64"])
def test_compare_result_accepts_numpy_integer_scalars(dtype):
    import numpy as np

    generated_tests.compare_result(getattr(np, dtype)(10), 10)
    generated_tests.compare_result(np.float64("nan"), float("nan"))


def test_accepted_numpy_uses_integer_control_for_fractional_baseline(monkeypatch):
    row = example("numeric_inputs", "anp_budget")
    case = generated_tests.Duration(**row, control=3)
    case.baseline[case.parameter] = 2.5
    calls = []

    def echo(max_bytes):
        calls.append(type(max_bytes))
        return max_bytes

    monkeypatch.setattr(generated_tests.Duration, "invoke", lambda self: echo)
    case.check("int64", None, monkeypatch)
    assert int in calls


@pytest.mark.parametrize("variant", ["exact", "oversized"])
@pytest.mark.parametrize(
    "name,path,corrupted",
    [
        ("cores", "raw/gas-production.xlsx", b"g"),
        ("cores", "raw/gas-production.xlsx", b"ggggggx"),
        ("nsta", "nsta_production_2022_monthly.csv", b"F"),
        ("nsta", "nsta_production_2022_monthly.csv", b"FIELDNAME\nB\nA\n"),
        (
            "cores",
            "metadata/cores_refresh_metadata.json",
            b'{"workbooks":{"oil":{"byte_count":10},"gas":{"byte_count":1}}}',
        ),
    ],
)
def test_successful_download_rejects_corrupt_cache(
    name, path, corrupted, variant, tmp_path, monkeypatch
):
    case = generated_tests.Download(**example("download_clients", name))
    client = generated_tests.resolve(case.call)
    original = getattr(client, case.method)

    def corrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        (tmp_path / path).write_bytes(corrupted)
        return result

    monkeypatch.setattr(client, case.method, corrupt)
    with pytest.raises(AssertionError):
        case.check(variant, tmp_path, monkeypatch)


def _containers():
    import numpy as np

    complete = np.array([1.0, 2.0, 3.0])
    masked = np.ma.array(complete, mask=[0, 1, 0])
    missing = np.ma.array(complete, mask=True)
    return {
        "masked_list_for_array": ([missing], complete[None, :]),
        "masked_tuple_for_array": ((missing,), complete[None, :]),
        "bool_list_for_array": ([True, 2.0, 3.0], complete),
        "dict_masked": ({"r": masked}, {"r": complete}),
        "list_masked": ([masked], [complete]),
        "tuple_masked": ((masked, complete), (complete, complete)),
        "dict_empty": ({"n": np.array([])}, {"n": 10}),
        "list_repeated": ([np.array([10, 10])], [10]),
        "dict_bool": ({"n": True}, {"n": 1}),
        "dict_missing_key": ({"a": 1}, {"a": 1, "b": 2}),
        "dict_extra_key": ({"a": 1, "b": 2}, {"a": 1}),
        "list_short": ([1], [1, 2]),
        "list_for_tuple": ([1, 2], (1, 2)),
        "nested": ({"r": [masked]}, {"r": [complete]}),
    }


@pytest.mark.parametrize("case", sorted(_containers()))
def test_compare_result_recurses_into_containers(case):
    actual, expected = _containers()[case]
    with pytest.raises(AssertionError):
        generated_tests.compare_result(actual, expected)


def test_compare_result_accepts_equal_containers():
    import numpy as np

    complete = np.array([1.0, 2.0, 3.0])
    generated_tests.compare_result({"x": float("nan")}, {"x": float("nan")})
    generated_tests.compare_result([np.int32(10)], [10])
    generated_tests.compare_result((complete, complete), (complete.copy(), complete))
    generated_tests.compare_result({"r": [1, {"s": 2}]}, {"r": [1, {"s": 2}]})
    generated_tests.compare_result([], [])
    generated_tests.compare_result({}, {})


def test_compare_result_refuses_masked_dict_field_of_a_dataclass():
    import numpy as np

    from worldenergydata.sodir.forecasting import ForecastResult

    fields = {f.name for f in __import__("dataclasses").fields(ForecastResult)}
    assert "confidence_intervals" in fields

    def build(intervals):
        values = {name: None for name in fields}
        values["confidence_intervals"] = intervals
        return ForecastResult(**values)

    expected = build({"lower_95": np.array([1.0, 2.0, 3.0])})
    actual = build({"lower_95": np.ma.masked_all(3)})
    with pytest.raises(AssertionError):
        generated_tests.compare_result(actual, expected)
    generated_tests.compare_result(
        build({"lower_95": np.array([1.0, 2.0, 3.0])}), expected
    )


def _object_cells():
    import numpy as np
    import pandas as pd

    from tests.unit.production.unified.test_adapter_volume_text import _frame

    rates = np.array([1.0, 2.0, 3.0])

    def column(*cells):
        out = np.empty(len(cells), dtype=object)
        out[:] = list(cells)
        return out

    return {
        "frame_bool_for_float": (
            _frame("field", [True, "", 0.0]),
            _frame("field", [1.0, "", 0.0]),
        ),
        "frame_bool_for_int": (
            pd.DataFrame({"n": [True, "", 0]}),
            pd.DataFrame({"n": [1, "", 0]}),
        ),
        "frame_numpy_bool": (
            pd.DataFrame({"n": [np.True_, ""]}),
            pd.DataFrame({"n": [1, ""]}),
        ),
        "frame_masked_cell": (
            pd.DataFrame({"rates": [np.ma.array(rates, mask=True)]}),
            pd.DataFrame({"rates": [rates]}),
        ),
        "frame_partly_masked_cell": (
            pd.DataFrame({"rates": [np.ma.array(rates, mask=[0, 1, 0])]}),
            pd.DataFrame({"rates": [rates]}),
        ),
        "frame_complex_cell": (
            pd.DataFrame({"n": [1 + 0j, ""]}),
            pd.DataFrame({"n": [1, ""]}),
        ),
        "frame_timedelta_cell": (
            pd.DataFrame({"n": [np.timedelta64(1), ""]}),
            pd.DataFrame({"n": [1, ""]}),
        ),
        "object_array_bool": (column(True, ""), column(1.0, "")),
        "object_array_masked": (
            column(np.ma.array(rates, mask=True), ""),
            column(rates, ""),
        ),
        "object_array_2d_bool": (
            np.array([[1.0, ""], [True, ""]], dtype=object),
            np.array([[1.0, ""], [1.0, ""]], dtype=object),
        ),
    }


@pytest.mark.parametrize("case", sorted(_object_cells()))
def test_compare_result_rechecks_object_cells(case):
    actual, expected = _object_cells()[case]
    with pytest.raises(AssertionError):
        generated_tests.compare_result(actual, expected)


def test_compare_result_accepts_equal_object_cells():
    import numpy as np
    import pandas as pd

    from tests.unit.production.unified.test_adapter_volume_text import _frame

    rates = np.array([1.0, 2.0, 3.0])
    generated_tests.compare_result(
        _frame("field", [1.0, "", 0.0]), _frame("field", [1.0, "", 0.0])
    )
    generated_tests.compare_result(
        pd.DataFrame({"n": [np.nan, None, "", np.int32(2)]}),
        pd.DataFrame({"n": [float("nan"), None, "", 2]}),
    )
    generated_tests.compare_result(
        pd.DataFrame({"rates": [rates.copy()]}), pd.DataFrame({"rates": [rates]})
    )
    generated_tests.compare_result(
        pd.DataFrame({"n": [None, None]}), pd.DataFrame({"n": [None, None]})
    )
    generated_tests.compare_result(
        np.array([[1.0, ""]], dtype=object), np.array([[1.0, ""]], dtype=object)
    )
    generated_tests.compare_result(
        np.array([], dtype=object), np.array([], dtype=object)
    )


@pytest.mark.parametrize("dtype", ["int32", "int64"])
def test_accepted_numpy_result_rechecks_object_frame_cells(dtype, monkeypatch):
    import numpy as np

    from tests.unit.safety_analysis.risk_index.test_slicer import _make_incidents

    case = generated_tests.Duration(**example("numeric_inputs", "anp_budget"))

    def incidents(**kwargs):
        first = True if isinstance(kwargs[case.parameter], np.integer) else 1
        return _make_incidents(3, fatalities=[first, "", 0])

    monkeypatch.setattr(generated_tests.Duration, "invoke", lambda self: incidents)
    with pytest.raises(AssertionError):
        case.check(dtype, None, monkeypatch)


def test_compare_result_object_array_shape_and_nested_arrays():
    import numpy as np

    rates = np.array([1.0, 2.0, 3.0])

    def column(*cells):
        out = np.empty(len(cells), dtype=object)
        out[:] = list(cells)
        return out

    generated_tests.compare_result(column(rates.copy(), ""), column(rates, ""))
    with pytest.raises(AssertionError):
        generated_tests.compare_result(column(1.0, ""), column(1.0, "", ""))
    with pytest.raises(AssertionError):
        generated_tests.compare_result(
            np.array([[1.0, ""]], dtype=object), np.array([1.0, ""], dtype=object)
        )
