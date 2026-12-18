"""A failed query or an absent measurement must not look like zero."""

from math import isnan
from unittest.mock import patch

import pandas as pd
import pytest

from worldenergydata.ukcs.production.field_production import UKCSFieldProductionLoader
from worldenergydata.ukcs.production.nsta_client import NSTAClient
from worldenergydata.ukcs.wells.well_loader import UKCSWellLoader


@pytest.mark.parametrize(
    "reply",
    [{"error": {"code": 400, "message": "Invalid query"}}, {}, {"features": None}],
)
@patch("worldenergydata.ukcs.production.nsta_client.requests")
def test_failed_query_raises_and_is_not_cached(mock_requests, tmp_path, reply):
    mock_requests.get.return_value.json.return_value = reply
    client = NSTAClient(cache_dir=str(tmp_path))
    with pytest.raises(RuntimeError, match="NSTA query for 2022 failed"):
        client.download(year=2022)
    assert not client.is_cached(2022)


def test_water_mass_uses_the_water_factor():
    raw = pd.DataFrame(
        {
            "FieldName": ["F"],
            "Year": [2022],
            "Month": [1],
            "OilProduction (Thousand Tonnes)": [1.0],
            "WaterProduction (Thousand Tonnes)": [1.0],
        }
    )
    row = UKCSFieldProductionLoader().load(raw).iloc[0]
    assert row["oil_bbl"] == pytest.approx(7330.0)
    assert row["water_bbl"] == pytest.approx(6289.8)  # 1 tonne is about 1 m3


def test_untested_well_has_no_rate():
    raw = pd.DataFrame(
        {
            "WellName": ["A", "B", "C"],
            "FieldName": ["F", "F", "G"],
            "CompletionDate": ["2020-01-01"] * 3,
            "Status": ["PRODUCING"] * 3,
            "WaterDepth_m": [100.0] * 3,
            "TestRate_bopd": [1000.0, None, None],
        }
    )
    loader = UKCSWellLoader()
    wells = loader.load(raw)
    assert loader.field_summary(wells, "F")["avg_test_rate_bopd"] == 1000.0
    assert isnan(loader.field_summary(wells, "G")["max_test_rate_bopd"])
    assert isnan(loader.field_summary(wells, "missing")["avg_test_rate_bopd"])
