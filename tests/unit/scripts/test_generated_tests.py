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
