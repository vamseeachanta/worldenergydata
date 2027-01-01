"""Exercise the V30 breakdown with synthetic production and costs."""

import json
import runpy
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.lower_tertiary import v30_financial_reproducer as financial
from worldenergydata.lower_tertiary import v30_reproducer as production

ROOT = Path(__file__).resolve().parents[3]


def test_v30_blocks_and_wells_use_baseline_first_oil(tmp_path, monkeypatch):
    # Run the script against the published registry in an isolated output tree.
    script = Path("scripts/all_fields_economics.py")
    registry = Path("config/ong_field_development/fields_registry.yml")
    for path in (script, registry):
        (tmp_path / path).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / path, tmp_path / path)
    output = tmp_path / "reports/lower_tertiary/data/all_fields_economics.json"
    output.parent.mkdir(parents=True)

    # The script patches these imports and the search path at startup.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    for module in (financial, production):
        monkeypatch.setattr(module, "load_ogor_production", None)
    field = "cascade_chinook"
    baseline = {"first_oil": "2014-01-01", "total_oil_bbl": 10, "dnc_total_usd": 100}
    monkeypatch.setattr(
        production, "load_golden_baseline", lambda: {"projects": {field: baseline}}
    )
    monkeypatch.setattr(financial, "reproduce_v30_financials", dict)
    monkeypatch.setattr(financial, "_load_assumptions_wide", pd.DataFrame)
    prices = pd.DataFrame({"Month": ["2015-01-01"], "WTI_USD": [80]})
    monkeypatch.setattr(pd, "read_excel", lambda path: prices)

    # The binary reader recovers the first production row from the column names
    # of a legacy header-inferred pickle, so each record has all 19 OGOR-A fields.
    def row(month, oil):
        head = ["G16965", "A", month, 31, "O", oil, 0, 0, 123, "P", "WR205"]
        return head + ["00001", "OP", "F1", 0, "I", "", "", ""]

    raw = pd.DataFrame([row(201501, 10)], columns=row(201312, 2))
    exists = Path.exists
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: p.name == "ogora2015delimit.bin" if p.suffix == ".bin" else exists(p),
    )
    monkeypatch.setattr(pd, "read_pickle", lambda path: raw)
    runpy.run_path(str(tmp_path / script))

    data = json.loads(output.read_text())
    units = data["by_field"][field]
    for unit in (units["by_block"]["WR205"], units["by_well"]["123"]):
        assert unit["oil_bbl"] == baseline["total_oil_bbl"]
        # Pay $100 in Jan 2014, receive 10 * ($80 * (1 - 18.75%) - $6) a year later.
        assert unit["npv_usd"] == pytest.approx(-100 + 590 / 1.10)
    portfolio = next(r for r in data["portfolio"] if r["id"] == field)
    assert portfolio["first_oil"] == baseline["first_oil"]
    assert portfolio["public_metadata"]["reported_first_oil"] == "2012-02"
