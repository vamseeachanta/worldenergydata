"""The results report's multi-state expansion decision agrees with the config."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REPORT = (
    ROOT / "docs/data-sources/onshore/state-well-databases/underpressured-gas-fields.md"
)
CONFIG = ROOT / "config/underpressured_screen.yml"
HEADING = "## Multi-state expansion decision"
SURVEYED = {"KS", "TX", "OK", "CO", "NM", "LA", "WY", "ND", "UT", "MT", "PA"}


def _decision_rows():
    text = REPORT.read_text(encoding="utf-8")
    assert HEADING in text, f"{REPORT.name} lacks '{HEADING}'"
    section = text.split(HEADING, 1)[1].split("\n## ", 1)[0]
    lines = [ln for ln in section.splitlines() if ln.startswith("|")]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    rows = {}
    for ln in lines[2:]:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        assert len(cells) == len(header), ln
        row = dict(zip(header, cells))
        assert row["State"] not in rows, f"duplicate row {row['State']}"
        rows[row["State"]] = row
    return rows


def _config():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def test_every_surveyed_state_has_one_decision_row():
    assert set(_decision_rows()) == SURVEYED


def test_screen_input_column_matches_config_inputs():
    rows = _decision_rows()
    configured = {entry["state"] for entry in _config()["inputs"]}
    marked = {s for s, r in rows.items() if r["Screen input"] == "yes"}
    assert marked == configured
    assert all(r["Screen input"] in {"yes", "no"} for r in rows.values())


def test_gate_column_matches_config_gates():
    rows = _decision_rows()
    required = set(_config()["participation_gate"]["required_states"])
    participation = {s for s, r in rows.items() if r["Gate"] == "participation"}
    assert participation == required
    # The Hugoton/Panoma validation analogs are Kansas fields.
    assert rows["KS"]["Gate"] == "validation"
    assert all(
        r["Gate"] == "none" for s, r in rows.items() if s not in required | {"KS"}
    )
