"""Public fleet evidence and counting rules."""

import csv
from datetime import date

import pytest
import yaml

from worldenergydata.offshore_assets import (
    COLUMNS,
    FLEET,
    METRICS,
    fleet_counts,
    load_support_fleet,
)


def test_fleet_matches_schema_and_counts():
    schema = yaml.safe_load((FLEET.parents[1] / "schema.yaml").read_text())
    entry = next(d for d in schema["datasets"] if d["name"] == FLEET.name)
    columns = {col["name"]: col for col in entry["columns"]}
    assert tuple(columns) == COLUMNS
    assert set(columns["TYPE"]["enum"]) == set(METRICS)
    assert set(columns["CAPACITY_METRIC"]["enum"]) == set(METRICS.values())
    rows = load_support_fleet()
    assert len(rows) == 30
    assert fleet_counts() == {
        "PSV": 4,
        "AHTS": 4,
        "subsea_construction": 2,
        "heavy_lift": 3,
        "pipelay": 2,
        "cable_lay": 2,
        "WTIV": 4,
        "saturation_DSV": 2,
        "floatel": 4,
        "helicopter S92": 57,
        "helicopter AW189": 30,
        "helicopter AW139": 54,
    }
    for row in rows:
        assert all(row[k] for k, col in columns.items() if col["required"])
        if row["TYPE"] == "helicopter":
            assert not row["FLAG"] and not row["YEAR_BUILT"]
    assert {
        r["NAME_OR_CLASS"]: r["CAPACITY"] for r in rows if r["TYPE"] == "saturation_DSV"
    } == {"Seven Atlantic": "24", "BOKA Da Vinci": "18"}


def test_rem_trader_deck_area():
    row = next(r for r in load_support_fleet() if r["NAME_OR_CLASS"] == "Rem Trader")
    assert (row["CAPACITY_METRIC"], row["CAPACITY"]) == ("deck_m2", "1000")
    assert "Rem-Trader_Rem_Vessel-spec_-template_120925.pdf#page=2" in row["NOTES"]


def test_rem_mira_build_year():
    row = next(r for r in load_support_fleet() if r["NAME_OR_CLASS"] == "Rem Mira")
    assert row["YEAR_BUILT"] == "2012"
    assert "ESG-Report.pdf#page=7" in row["NOTES"]


@pytest.mark.parametrize(
    "change",
    [
        {"SOURCE_URL": ""},
        {"ACCESS_DATE": ""},
        {"ACCESS_DATE": "2026-02-30"},
        {"ACCESS_DATE": date.max.isoformat()},
        {"NAME_OR_CLASS": " "},
        {"YEAR_BUILT": "2099"},
        {"OWNER_OR_OPERATOR": ""},
        {"CAPACITY": "0"},
        {"CAPACITY_METRIC": "passengers"},
        {"TYPE": "unknown"},
        {"FLEET_COUNT": "2"},
        {"FLEET_COUNT": "0"},
        {},
    ],
)
def test_rejects_bad_row_or_duplicate(tmp_path, change):
    path = tmp_path / "fleet.csv"
    sample = load_support_fleet()[0]
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerow(sample)
        writer.writerow(
            sample | ({"NAME_OR_CLASS": "Example"} if change else {}) | change
        )
    with pytest.raises(ValueError, match="fleet.csv:3"):
        load_support_fleet(path)
