# ABOUTME: The grounding CLI logs each request to the demand signal (epic #486).
# ABOUTME: Fixture-backed corpus; the log goes to tmp_path, never the repo default.

"""``python -m worldenergydata.hse.grounding`` must record demand (#486, #491)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from worldenergydata.hse import grounding
from worldenergydata.hse.grounding_demand import load_demand

FIXTURE = Path(__file__).parent / "fixtures" / "bsee_incinv_sample.txt"


@pytest.fixture(autouse=True)
def _fixture_corpus(monkeypatch):
    monkeypatch.setattr(grounding, "default_bsee_path", lambda: FIXTURE)


def test_cli_request_is_logged_as_hit(tmp_path, capsys):
    log = tmp_path / "demand.jsonl"
    assert grounding._main(["--mode", "mooring_fatigue", "--log", str(log)]) == 0
    recs = load_demand(log)
    assert [r["failure_mode"] for r in recs] == ["mooring_fatigue"]
    assert recs[0]["covered"] is True and recs[0]["n_incidents"] >= 4
    assert "Mooring" in capsys.readouterr().out


def test_cli_json_request_is_logged(tmp_path, capsys):
    log = tmp_path / "demand.jsonl"
    assert (
        grounding._main(["--mode", "riser_fatigue", "--json", "--log", str(log)]) == 0
    )
    assert json.loads(capsys.readouterr().out)["failure_mode"]
    assert load_demand(log)[0]["failure_mode"] == "riser_fatigue"


def test_cli_unknown_mode_is_logged_as_gap(tmp_path, capsys):
    log = tmp_path / "demand.jsonl"
    assert grounding._main(["--mode", "subsea_landslide", "--log", str(log)]) == 2
    rec = load_demand(log)[0]
    assert rec["failure_mode"] == "subsea_landslide"
    assert rec["covered"] is False and rec["reason"] == "unknown_mode"
    assert "unknown failure_mode" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["", "   ", "mooring fatigue\n", "nan", "None"])
def test_cli_malformed_mode_is_logged_as_gap_not_crash(tmp_path, bad):
    log = tmp_path / "demand.jsonl"
    assert grounding._main(["--mode", bad, "--log", str(log)]) == 2
    assert load_demand(log)[0]["reason"] == "unknown_mode"


def test_cli_no_log_writes_nothing(tmp_path, capsys):
    log = tmp_path / "demand.jsonl"
    assert (
        grounding._main(["--mode", "mooring_fatigue", "--log", str(log), "--no-log"])
        == 0
    )
    assert not log.exists()
    assert "Mooring" in capsys.readouterr().out


def test_cli_no_log_unknown_mode_exits_2_without_log(tmp_path):
    log = tmp_path / "demand.jsonl"
    assert grounding._main(["--mode", "x", "--log", str(log), "--no-log"]) == 2
    assert not log.exists()


@pytest.mark.parametrize("mode, status", [("mooring_fatigue", 0), ("nan", 2)])
def test_unwritable_log_preserves_cli_result(tmp_path, capsys, mode, status):
    # A directory cannot be opened for append, even with elevated permissions.
    args = ["--mode", mode, "--json", "--log", str(tmp_path)]
    assert grounding._main(args) == status
    output = capsys.readouterr()
    assert "warning" in output.err.lower() and "demand log" in output.err.lower()
    if status == 0:
        assert json.loads(output.out) == grounding.ground(mode).to_dict()
    else:
        assert "unknown failure_mode" in output.err
        assert not output.out
