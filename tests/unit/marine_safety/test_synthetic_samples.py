"""Invented sample incidents are labelled synthetic and refused by report builders (#2344)."""

from __future__ import annotations

import csv
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from worldenergydata.marine_safety.cli_db import db
from worldenergydata.marine_safety.synthetic import (
    SyntheticDataError,
    is_synthetic,
    refuse_synthetic,
)

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "data" / "modules" / "marine_safety" / "synthetic"
NAMES = [
    "synthetic_fatality_incidents.csv",
    "synthetic_foundering_incidents.csv",
    "synthetic_hatch_incidents.csv",
]


def _incident_inputs():
    spec = importlib.util.spec_from_file_location(
        "incident_inputs", ROOT / "scripts/marine_safety/incident_inputs.py"
    )
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_samples_are_named_and_every_row_labelled_synthetic():
    assert sorted(p.name for p in SAMPLES.glob("*.csv")) == NAMES
    assert "not real" in (SAMPLES / "README.md").read_text(encoding="utf-8")
    for name in NAMES:
        with (SAMPLES / name).open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        assert rows, name
        assert {row["data_status"] for row in rows} == {"synthetic"}, name


def test_old_unlabelled_location_is_gone():
    old = ROOT / "data" / "modules" / "marine_safety" / "input"
    assert not any(old.glob("*_incidents.csv"))


@pytest.mark.parametrize("name", NAMES)
def test_refuse_synthetic_rejects_each_sample(name):
    with pytest.raises(SyntheticDataError, match="invented sample data"):
        refuse_synthetic(SAMPLES / name)


def test_label_survives_a_rename(tmp_path):
    """A copy with an innocent name and folder is still caught by its rows."""
    copy = tmp_path / "data" / "incidents.csv"
    copy.parent.mkdir()
    shutil.copy(SAMPLES / NAMES[0], copy)
    assert is_synthetic(copy)
    with pytest.raises(SyntheticDataError):
        refuse_synthetic(copy)


def test_real_looking_file_is_accepted(tmp_path):
    path = tmp_path / "incidents.csv"
    path.write_text("incident_id,date\nX1,2024-01-01\n", encoding="utf-8")
    assert refuse_synthetic(path) == path


def test_incident_report_loader_refuses_the_samples():
    with pytest.raises(SyntheticDataError):
        _incident_inputs().load_inputs(SAMPLES)


def test_incident_report_script_refuses_the_samples(tmp_path):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/marine_safety/generate_incident_report.py"),
            "--input-dir",
            str(SAMPLES),
            "--output-dir",
            str(tmp_path / "reports"),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "invented sample data" in result.stderr
    assert not (tmp_path / "reports").exists()


def test_database_seed_refuses_the_samples(tmp_path):
    runner = CliRunner()
    db_file = tmp_path / "test.db"
    runner.invoke(db, ["init", "--db-url", f"sqlite:///{db_file}"])
    result = runner.invoke(
        db, ["seed", "--data-dir", str(SAMPLES), "--db-url", f"sqlite:///{db_file}"]
    )
    assert result.exit_code != 0
    assert "invented sample data" in result.output


def test_hurricane_mooring_infographic_is_withdrawn():
    marketing = ROOT / "reports" / "modules" / "marketing"
    assert not list(marketing.glob("*hurricane_mooring*"))
    assert not (
        ROOT / "scripts/marketing/generate_hurricane_mooring_risk_infographic.py"
    ).exists()
