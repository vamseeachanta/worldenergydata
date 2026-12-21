"""The value-chain tables stay sourced, typed and internally consistent."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import pytest

CURATED = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "modules"
    / "offshore_value_chain"
    / "curated"
)
ROLES = {
    "operators",
    "drilling_contractors",
    "well_services",
    "subsea",
    "floating_production",
    "support_vessels",
}


@pytest.fixture(scope="module")
def metrics():
    return pd.read_csv(CURATED / "company_metrics.csv", dtype={"PERIOD": str})


@pytest.fixture(scope="module")
def sbm():
    return pd.read_csv(CURATED / "sbm_offshore_fleet.csv", encoding="utf-8")


def _value(metrics, company, metric):
    rows = metrics[(metrics["COMPANY"] == company) & (metrics["METRIC"] == metric)]
    assert len(rows) == 1
    return rows["VALUE"].iloc[0]


def test_every_role_is_covered(metrics):
    assert set(metrics["ROLE"]) == ROLES


def test_every_row_is_sourced(metrics, sbm):
    for frame in (metrics, sbm):
        for url in frame["SOURCE_URL"]:
            parts = urlparse(url)
            assert parts.scheme == "https" and parts.netloc
        for day in frame["ACCESS_DATE"]:
            date.fromisoformat(day)
    assert set(metrics["SOURCE_TYPE"]) <= {"company", "regulator_filing", "trade_press"}


def test_values_and_units(metrics):
    assert (metrics["VALUE"] > 0).all()
    assert set(metrics["UNIT"]) == {
        "million b/d",
        "million boe/d",
        "million USD",
        "rigs",
        "units",
        "vessels",
    }
    assert metrics["BASIS"].notna().all()
    assert not metrics.duplicated(["COMPANY", "METRIC", "PERIOD"]).any()


def test_world_offshore_output_keeps_oil_and_boe_apart(metrics):
    world = metrics[metrics["COMPANY"] == "World"].set_index("METRIC")["UNIT"]
    assert world["offshore_oil_and_gas_output"] == "million boe/d"
    assert world["offshore_liquids_output"] == "million b/d"


def test_fleet_counts_add_up(metrics, sbm):
    supply = _value(metrics, "Tidewater", "platform_supply_vessels")
    anchor = _value(metrics, "Tidewater", "anchor_handling_vessels")
    assert supply + anchor == 191
    assert supply + anchor < _value(metrics, "Tidewater", "fleet_units")

    operating = sbm[sbm["STATUS_2025_12_31"] == "operating"]
    assert set(operating["UNIT_TYPE"]) == {"FPSO"}
    assert len(operating) == _value(metrics, "SBM Offshore", "fpso_units")


def test_sbm_units(sbm):
    assert sbm["UNIT_NAME"].is_unique
    left = sbm["STATUS_2025_12_31"] == "left"
    assert (sbm["LEFT_FLEET"].notna() == left).all()
    building = sbm["STATUS_2025_12_31"] == "under_construction"
    assert (sbm.loc[building, "FIRST_PRODUCTION_YEAR"] > 2025).all()
    assert (sbm.loc[~building, "FIRST_PRODUCTION_YEAR"] <= 2025).all()
