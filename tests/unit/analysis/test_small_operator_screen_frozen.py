"""Frozen inputs for the small-operator screen command (issue #1048).

The command records ``input_sha256`` over the bytes of ``--input`` followed by
each ``--ogor-csv`` file, concatenated without a separator. These tests check
that the recorded digest and the parsed tables come from one frozen copy, that
a file changed while the screen runs fails the build, and that nothing is
published when it does. Inputs are the synthetic fixtures of the other tests.
"""

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

import worldenergydata.analysis.small_operator_screen.__main__ as cli
from worldenergydata.common.input_snapshot import InputIntegrityError

FIXTURES = Path(__file__).parent / "fixtures"
OGOR = FIXTURES / "ogor_small_sample.csv"
EXAMPLE = (
    Path(__file__).resolve().parents[3] / "examples/analysis/small_operator_screen.json"
)


def _policy(tmp_path):
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from test_small_operator_screen_ogor import WELL_DATES, config
    finally:
        sys.path.pop(0)
    policy = tmp_path / "policy.json"
    policy.write_text(
        json.dumps(
            {"config": config(), "data": {"well_first_production_dates": WELL_DATES}}
        )
    )
    return policy


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["small_operator_screen", *map(str, args)])
    return cli.main()


def _mutate_during_screen(monkeypatch, path):
    original = cli.run_screen

    def screen(data, config):
        path.write_bytes(path.read_bytes() + b"\n")
        return original(data, config)

    monkeypatch.setattr(cli, "run_screen", screen)


def test_input_changed_during_screen_fails_and_publishes_nothing(tmp_path, monkeypatch):
    source = tmp_path / "input.json"
    source.write_bytes(EXAMPLE.read_bytes())
    output = tmp_path / "out.json"
    _mutate_during_screen(monkeypatch, source)
    with pytest.raises(InputIntegrityError) as error:
        _run(monkeypatch, "--input", source, "--output", output)
    assert error.value.reason == "changed"
    assert not output.exists()


def test_ogor_changed_during_screen_keeps_existing_outputs(tmp_path, monkeypatch):
    policy = _policy(tmp_path)
    ogor = tmp_path / "ogor.csv"
    ogor.write_bytes(OGOR.read_bytes())
    output, report = tmp_path / "out.json", tmp_path / "top.md"
    output.write_bytes(b"previous output")
    report.write_bytes(b"previous report")
    _mutate_during_screen(monkeypatch, ogor)
    with pytest.raises(InputIntegrityError) as error:
        _run(
            monkeypatch,
            "--input",
            policy,
            "--ogor-csv",
            ogor,
            "--output",
            output,
            "--report",
            report,
        )
    assert (error.value.reason, error.value.identity) == ("changed", "ogor-csv:0")
    assert output.read_bytes() == b"previous output"
    assert report.read_bytes() == b"previous report"


def test_digest_is_of_concatenated_bytes_and_outputs_unchanged(tmp_path, monkeypatch):
    """Regression pin: same digest basis and same output bytes as before."""
    policy = _policy(tmp_path)
    output, report = tmp_path / "out.json", tmp_path / "top.md"
    code = _run(
        monkeypatch,
        "--input",
        policy,
        "--ogor-csv",
        OGOR,
        OGOR,
        "--output",
        output,
        "--report",
        report,
        "--top",
        "3",
    )
    assert code == 2
    result = json.loads(output.read_text())
    expected = hashlib.sha256(policy.read_bytes() + OGOR.read_bytes() * 2)
    assert result["input_sha256"] == expected.hexdigest()
    assert output.read_bytes().endswith(b"}\n")
    assert "608000000004" in report.read_text()


@pytest.mark.parametrize("marker", ["<NA>", "NULL", "nan", " N/A "])
def test_serialized_missing_fields_cannot_pass_validation(
    tmp_path, monkeypatch, marker
):
    policy = _policy(tmp_path)
    payload = json.loads(policy.read_text())
    payload["data"]["validation_cases"] = [
        {"well_key": "608000000001", "known_good": True, "source": "synthetic"},
        {"well_key": "608000000002", "known_good": False, "source": "synthetic"},
    ]
    policy.write_text(json.dumps(payload))
    frame = cli.read_ogor_csv(OGOR)
    frame["FIRST_PROD_DATE"] = ""
    frame["BOEM_FIELD"] = pd.NA
    ogor, output = tmp_path / "extract.csv", tmp_path / "out.json"
    frame.to_csv(ogor, header=False, index=False, na_rep=marker)

    code = _run(monkeypatch, "--input", policy, "--ogor-csv", ogor, "--output", output)
    result = json.loads(output.read_text())
    assert result["validation"]["status"] == "NOT_EVALUATED"
    assert code == 2
    assert result["coverage"]["peer_pool_wells"] == 0
    assert result["wells"] == []
    assert all(row["rank"] is None for row in result["operators"])


def test_report_path_equal_to_output_is_refused(tmp_path, monkeypatch):
    output = tmp_path / "out.json"
    with pytest.raises(SystemExit) as error:
        _run(
            monkeypatch,
            "--input",
            EXAMPLE,
            "--output",
            output,
            "--report",
            tmp_path / "." / "out.json",
        )
    assert error.value.code == 2
    assert not output.exists()


@pytest.mark.parametrize("kind", ["missing", "directory"])
def test_unreadable_ogor_input_fails_before_parsing(tmp_path, monkeypatch, kind):
    ogor = tmp_path / "ogor.csv"
    if kind == "directory":
        ogor.mkdir()
    output = tmp_path / "out.json"
    with pytest.raises(InputIntegrityError) as error:
        _run(
            monkeypatch,
            "--input",
            _policy(tmp_path),
            "--ogor-csv",
            OGOR,
            ogor,
            "--output",
            output,
        )
    assert (error.value.reason, error.value.identity) == ("unreadable", "ogor-csv:1")
    assert not output.exists()


def test_contradictory_validation_keys_cannot_publish_a_pass(tmp_path, monkeypatch):
    source, output = tmp_path / "input.json", tmp_path / "out.json"
    payload = json.loads(EXAMPLE.read_bytes())
    payload["data"]["validation_cases"] = [
        {"well_key": "a", "known_good": True, "source": "synthetic"},
        {"well_key": "b", "known_good": False, "source": "synthetic"},
    ]
    source.write_text(
        json.dumps(payload).replace(
            '"known_good": false', '"known_good": true, "known_good": false'
        )
    )
    with pytest.raises(ValueError, match="duplicate JSON key.*known_good"):
        _run(monkeypatch, "--input", source, "--output", output)
    assert not output.exists()
