"""DataHarmonizer.harmonize_coops_current reads the COOPSCurrent fields."""

from datetime import datetime

import pytest

from worldenergydata.metocean.clients.coops_client import COOPSCurrent
from worldenergydata.metocean.processors.data_harmonizer import DataHarmonizer


def _current(speed_ms: float, direction_deg: float) -> COOPSCurrent:
    return COOPSCurrent(
        station_id="g06010",
        observation_time=datetime(2026, 12, 20, 12, 0),
        speed_ms=speed_ms,
        direction_deg=direction_deg,
    )


def test_speed_and_direction_are_carried_over():
    harmonized = DataHarmonizer(apply_quality_checks=False).harmonize_coops_current(
        _current(0.523, 181.0)
    )
    assert harmonized.current_speed_ms == pytest.approx(0.523)
    assert harmonized.current_direction_deg == pytest.approx(181.0)
    assert harmonized.station_id == "g06010"


def test_direction_is_normalised_to_0_360():
    harmonized = DataHarmonizer(apply_quality_checks=False).harmonize_coops_current(
        _current(0.1, 365.0)
    )
    assert harmonized.current_direction_deg == pytest.approx(5.0)
