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


@pytest.mark.parametrize("path", ["   ", "", "bad\x00path"])
@pytest.mark.parametrize("mode, status", [("mooring_fatigue", 0), ("scour", 2)])
def test_invalid_log_path_preserves_cli_result(
    tmp_path, monkeypatch, capsys, path, mode, status
):
    from worldenergydata.hse import grounding_demand as demand

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(demand, "DEFAULT_LOG", tmp_path / "default.jsonl")
    assert grounding._main(["--mode", mode, "--log", path]) == status
    output = capsys.readouterr()
    assert "Warning: cannot write demand log" in output.err
    if status == 0:
        assert output.out == grounding.ground(mode).render_card() + "\n"
    else:
        assert "unknown failure_mode" in output.err
        assert not output.out

    with pytest.raises(ValueError):
        demand.record_demand(mode, covered=False, n_incidents=0, log_path=path)
    assert not list(tmp_path.iterdir())


def test_explicit_mode_requests_have_provenance(tmp_path):
    log = tmp_path / "requests.jsonl"
    for mode, status in [("mooring_fatigue", 0), ("subsea_landslide", 2)]:
        assert grounding._main(["--mode", mode, "--log", str(log)]) == status
    assert [r.get("source") for r in load_demand(log)] == [
        "grounding_cli",
        "grounding_cli",
    ]


def test_cli_only_ranks_explicit_requests_in_a_mixed_log(tmp_path, capsys):
    from worldenergydata.hse import grounding_demand as demand

    log = tmp_path / "requests.jsonl"
    args = ["--log", str(log)]
    log.write_text('{"failure_mode":"legacy_mode","n_incidents":0}\n')
    demand.ground_and_log("riser_fatigue", log_path=log, bsee_path=FIXTURE)
    assert grounding._main(args) == 0  # implicit demo mode
    for mode in ["subsea_slide", "nan", "bad | mode", "scour", "scour"]:
        assert grounding._main([*args, "--mode", mode]) == 2
    assert grounding._main([*args, "--mode", "mooring_fatigue"]) == 0
    capsys.readouterr()
    assert demand._main([*args, "--rollup", "--cli-only"]) == 0
    report = capsys.readouterr().out
    assert "4 requests" in report
    assert report.index("`scour` | 2") < report.index("`subsea_slide` | 1")
    assert "`mooring_fatigue` — 1 request" in report
    assert "riser_fatigue" not in report and "legacy_mode" not in report
    assert demand._main([*args, "--rollup"]) == 0
    assert "9 requests" in capsys.readouterr().out


def test_cli_only_without_provenance_reports_no_requests(tmp_path, capsys):
    from worldenergydata.hse import grounding_demand as demand

    log = tmp_path / "old.jsonl"
    log.write_text('{"failure_mode":"scour","n_incidents":0}\n')
    assert demand._main(["--log", str(log), "--cli-only"]) == 0
    assert "0 requests" in capsys.readouterr().out


def test_cli_only_rejects_invalid_incident_counts(tmp_path, capsys):
    from worldenergydata.hse import grounding_demand as demand

    log = tmp_path / "requests.jsonl"
    for count in [None, True, -1, float("nan"), "4", 3.5]:
        row = {"source": "grounding_cli", "failure_mode": "scour", "n_incidents": count}
        log.write_text(json.dumps(row) + "\n")
        with pytest.raises(SystemExit) as error:
            demand._main(["--log", str(log), "--cli-only"])
        assert error.value.code == 2
        assert "n_incidents" in capsys.readouterr().err


def test_demand_writer_requires_integer_counts(tmp_path):
    import numpy as np

    from worldenergydata.hse.grounding_demand import record_demand

    log = tmp_path / "requests.jsonl"
    for bad in [True, np.bool_(True), np.ma.masked, np.timedelta64(1, "D"), "4", -1]:
        with pytest.raises(ValueError, match="n_incidents"):
            record_demand("scour", covered=False, n_incidents=bad, log_path=log)
    record_demand("scour", covered=False, n_incidents=np.int32(0), log_path=log)
    assert [r["n_incidents"] for r in load_demand(log)] == [0]
