"""Principal dimensions stay physically possible (#2273)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata import vessel_fleet
from worldenergydata.vessel_fleet.collectors import frontier_csv_collector as fc
from worldenergydata.vessel_fleet.quality.dimensions import (
    MAX_LOA_M,
    MIN_LOA_M,
    repair_dimensions,
)

CURATED = Path(vessel_fleet.__file__).resolve().parent / "_data" / "curated"


@pytest.fixture(scope="module")
def vessels():
    return pd.read_parquet(CURATED / "construction_vessels.parquet").set_index(
        "VESSEL_NAME"
    )


@pytest.mark.parametrize(
    "given, expected",
    [
        ((883.9, 157.3, 28.3), (157.3, 28.3, None)),  # shifted one column
        ((1609.3, 32.0, 7.6), (None, 32.0, 7.6)),  # only the length is bad
        ((883.9, 15.2, 609.6), (None, None, None)),  # water depths in all three
        ((2.7, 12.5, None), (None, None, None)),
        ((95.4, 96.0, 21.3), (95.4, None, 21.3)),
        ((382.0, 124.0, 25.0), (382.0, 124.0, 25.0)),  # longest real hull
        ((None, 30.0, 5.0), (None, 30.0, 5.0)),
        ((None, None, None), (None, None, None)),
    ],
)
def test_repair(given, expected):
    assert repair_dimensions(*given) == expected
    assert repair_dimensions(*expected) == expected


def test_collector_moves_a_shifted_poster_row_back():
    row = {
        "vessel_name": "SHIFTED",
        "loa_ft": "2900",
        "beam_ft": "516",
        "draft_load_ft": "93",
    }
    mapped = fc._map_pipelay_row(row)
    assert (mapped["LOA_M"], mapped["BEAM_M"], mapped["DRAFT_M"]) == (157.3, 28.3, None)


def test_curated_dimensions_are_possible(vessels):
    loa, beam, draft = vessels["LOA_M"], vessels["BEAM_M"], vessels["DRAFT_M"]
    assert loa.dropna().between(MIN_LOA_M, MAX_LOA_M).all()
    assert beam.dropna().between(5, 130).all()
    assert draft.dropna().between(0.5, 45).all()
    assert not (beam >= loa).any()
    assert not (draft >= beam).any()


@pytest.mark.parametrize(
    "name, loa, beam",
    [
        ("SEVEN OCEANS", 157.3, 28.4),
        ("SEVEN SEAS", 153.24, 28.4),
        ("SEVEN NAVICA", 108.53, 22.0),
        ("DEEP BLUE", 206.5, 32.0),
    ],
)
def test_repaired_rows_match_published_dimensions(vessels, name, loa, beam):
    assert vessels.loc[name, "LOA_M"] == pytest.approx(loa, abs=0.3)
    assert vessels.loc[name, "BEAM_M"] == pytest.approx(beam, abs=0.3)


@pytest.mark.parametrize(
    "name, imo, loa, depth",
    [("Q5000", "8772104", 109.0, 3048.0), ("Q7000", "9710359", 97.5, 3000.0)],
)
def test_intervention_semis_are_present_and_sourced(vessels, name, imo, loa, depth):
    row = vessels.loc[name]
    assert (row["IMO_NUMBER"], row["LOA_M"]) == (imo, loa)
    assert row["WATER_DEPTH_RATING_M"] == depth
    assert row["DATA_SOURCE_URL"].startswith("https://helixesg.com/downloads/")
    assert row["OWNER"].startswith("Hornbeck Offshore Services")


def test_csv_and_parquet_hold_the_same_values(vessels):
    exported = pd.read_csv(
        CURATED / "construction_vessels.csv", dtype=str, keep_default_na=False
    ).set_index("VESSEL_NAME")
    assert list(exported.index) == list(vessels.index)
    assert list(exported.columns) == list(vessels.columns)
    for column in vessels.columns:
        stored = [
            "" if pd.isna(value) else str(value) for value in vessels[column].tolist()
        ]
        assert exported[column].tolist() == stored, column
