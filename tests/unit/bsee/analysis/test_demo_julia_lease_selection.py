"""Julia 3D demo selects wells by lease G20351, not by WELL_NAME prefix (#493).

The economics report resolves the Julia field by lease G20351 through WAR data
(``reports/lower_tertiary/data/julia_wells.json``). The demo must render the
same boreholes, so the economics and the well paths never describe different
wells. Offline: reads only committed files and a synthetic CSV.
"""

import importlib.util
import json
import re
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[4]
DEMO_PATH = REPO / "scripts/bsee/demo_well_path_julia.py"
WELL_DATA = REPO / "data/modules/bsee/current/wells/well_data.csv"
ECONOMICS_WELLS = REPO / "reports/lower_tertiary/data/julia_wells.json"


@pytest.fixture(scope="module")
def demo():
    spec = importlib.util.spec_from_file_location("demo_well_path_julia", DEMO_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COLUMNS = [
    "API_WELL_NUMBER",
    "WELL_NAME",
    "WELL_NAME_SUFFIX",
    "BOTM_LEASE_NUMBER",
    "SURF_LEASE_NUMBER",
    "SURF_LATITUDE",
    "SURF_LONGITUDE",
]


def _write(tmp_path, rows):
    path = tmp_path / "well_data.csv"
    pd.DataFrame(rows, columns=COLUMNS).to_csv(path, index=False)
    return str(path)


def test_prefix_match_on_another_lease_is_not_selected(demo, tmp_path):
    """A shelf well named JU101 on another lease stays out; DC101 on G20351 is in."""
    path = _write(
        tmp_path,
        [
            ["177134000100", "JU101", "ST00BP00", "G01234", "G01234", "28.5", "-91.0"],
            [
                "608124009400",
                "DC101",
                "ST00BP00",
                "G20351",
                "G20351",
                "26.38",
                "-91.37",
            ],
            # Sidetrack bottomed in another lease, drilled from the Julia surface.
            [
                "608124011101",
                "JU105",
                "ST01BP00",
                "G25251",
                " G20351",
                "26.38",
                "-91.37",
            ],
        ],
    )
    selected = demo.julia_well_metadata(path)
    assert sorted(selected["API_WELL_NUMBER"]) == ["608124009400", "608124011101"]


def test_duplicate_api_rows_are_refused(demo, tmp_path):
    path = _write(
        tmp_path,
        [
            [
                "608124009400",
                "DC101",
                "ST00BP00",
                "G20351",
                "G20351",
                "26.38",
                "-91.37",
            ],
            [
                "608124009400",
                "JU101",
                "ST00BP00",
                "G20351",
                "G20351",
                "26.38",
                "-91.37",
            ],
        ],
    )
    with pytest.raises(ValueError, match="more than one row"):
        demo.julia_well_metadata(path)


def test_committed_catalog_matches_the_economics_well_set(demo):
    """Same API12s and names as the lease-resolved economics report."""
    selected = demo.julia_well_metadata(str(WELL_DATA))
    economics = json.loads(ECONOMICS_WELLS.read_text())
    assert economics["summary"]["lease"] == demo.JULIA_LEASE
    expected = {w["api"]: w["well_name"] for w in economics["wells"]}
    got = dict(zip(selected["API_WELL_NUMBER"], selected["WELL_NAME"]))
    assert got == expected
    assert len(got) == economics["summary"]["wellbores"] == 9
    # The #493 API collision: 608124009400 is DC101 in both sources.
    assert got["608124009400"] == "DC101"


def test_julia_reports_distinguish_lease_inventory_from_stackup(demo):
    inventory = set(demo.julia_well_metadata(str(WELL_DATA))["API_WELL_NUMBER"])
    reports = ECONOMICS_WELLS.parents[1]
    field = (reports / "field_economics_julia.md").read_text(encoding="utf-8")
    producers = set(re.findall(r"^\| \d+ \| (\d{12}) \|", field, re.MULTILINE))
    assert len(producers) == 4 and producers < inventory
    portfolio = (reports / "portfolio_economics.html").read_text(encoding="utf-8")
    status = (
        "nine boreholes match the G20351 lease inventory. "
        "The NPV stackup above includes 4 of them"
    )
    assert status in field
    assert portfolio.count(status) == 2
    assert "same set as the stackup" not in field + portfolio
