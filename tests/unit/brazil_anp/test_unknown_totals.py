"""A month that no well reports is unknown, not zero."""

import pandas as pd
import pytest

from worldenergydata.brazil_anp.production.field_production import (
    FieldProductionAggregator,
)


def _total(oil, water):
    wells = pd.DataFrame(
        {
            "field": "F",
            "date": "2024-01",
            "well": ["A", "B"],
            "oil_bbl": oil,
            "water_bbl": water,
        }
    )
    return FieldProductionAggregator().aggregate(wells).iloc[0]


def test_stream_that_no_well_reports_is_unknown():
    row = _total(oil=[None, None], water=[300.0, 200.0])
    assert pd.isna(row["oil_bbl"])
    assert row["water_bbl"] == 500.0
    assert pd.isna(row["water_cut"])


def test_reported_wells_are_still_added_up():
    row = _total(oil=[300.0, None], water=[100.0, 0.0])
    assert row["oil_bbl"] == 300.0
    assert row["water_cut"] == pytest.approx(0.25)


def test_reported_zero_stays_zero():
    row = _total(oil=[0.0, 0.0], water=[0.0, 0.0])
    assert (row["oil_bbl"], row["water_cut"]) == (0.0, 0.0)


def test_negative_liquid_total_has_no_water_cut():
    assert pd.isna(_total(oil=[-10.0, 0.0], water=[4.0, 0.0])["water_cut"])
