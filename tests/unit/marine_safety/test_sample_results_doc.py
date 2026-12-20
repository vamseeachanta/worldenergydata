"""Sample results stated in the marine-safety command-line docs match the code
on the shipped synthetic CSVs (PRO-102)."""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC = ROOT / "data/modules/marine_safety/synthetic"
DOC = ROOT / "docs/modules/marine_safety/COMMAND_LINE_ANALYSIS.md"


def _generator():
    path = ROOT / "scripts/marine_safety/generate_incident_report.py"
    spec = importlib.util.spec_from_file_location("generate_incident_report_doc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(name):
    return pd.read_csv(SYNTHETIC / name, parse_dates=["date"])


@pytest.mark.slow  # about 2 s: loads the hatch analyser
def test_stated_sample_results_match_the_code():
    generator = _generator()
    text = DOC.read_text(encoding="utf-8")

    hatch = generator.analyze_hatch_incidents(_read("synthetic_hatch_incidents.csv"))
    detected = [d["incident_id"] for d in hatch["detection_details"]]
    assert hatch["total"] == 30
    assert len(detected) == 9
    assert all(i.startswith("H") for i in detected)  # no false positives
    assert hatch["by_severity"] == {"Critical": 3, "High": 3, "Medium": 3}
    assert "True Positives: 9 (" + ", ".join(detected) + ")" in text
    assert "Recall: 45% (9 of 20, on sample data)" in text

    foundering = generator.analyze_founderings(
        _read("synthetic_foundering_incidents.csv")
    )
    assert foundering["total_fatalities"] == 38
    assert foundering["by_fatality_range"] == {"0": 4, "1-2": 4, "3-5": 5, "6+": 2}
    assert "- 0 fatalities: 4 incidents (27%)" in text
    assert "- 6+ fatalities: 2 incidents (13%)" in text

    fatality = generator.analyze_fatalities(_read("synthetic_fatality_incidents.csv"))
    assert fatality["total"] == 20
    assert fatality["total_deaths"] == 22
    assert fatality["by_cause"]["Struck by object"] == 4
    assert fatality["by_cause"]["Man overboard"] == 2
    assert "- Total deaths: 22 (" in text
