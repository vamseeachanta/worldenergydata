"""Isolated-particle settling screen for the lift-riser work (#1637)."""

import datetime
import math

import numpy as np
import pytest

from worldenergydata.vessel_fleet.lift_flow_screening import (
    Calibration,
    Interval,
    settling_velocity_m_s,
)

# Synthetic, non-unity inputs so a dropped term changes the answer.
INPUTS = dict(
    particle_diameter_m=0.002,
    solids_density_kg_m3=2650.0,
    liquid_density_kg_m3=1000.0,
    dynamic_viscosity_pa_s=0.0013,
    gravity_m_s2=9.81,
    drag_coefficient=0.5,
)
# By hand: 4*9.81*0.002*(2650/1000-1) = 0.129492; /(3*0.5) = 0.086328;
# sqrt = 0.293816 m/s.  Re = 1000*0.293816*0.002/0.0013 = 452.03.
EXPECTED_W = 0.293816
EXPECTED_RE = 452.03


def _calibration(**overrides):
    ranges = {name: Interval(value / 2, value * 2) for name, value in INPUTS.items()}
    ranges["particle_reynolds"] = Interval(100.0, 1000.0)
    ranges.update(overrides)
    return Calibration(
        model="isolated_sphere",
        source_url="https://example.org/synthetic-calibration",
        source_locator="synthetic test fixture",
        conditions="synthetic; not an engineering calibration",
        ranges=ranges,
    )


def test_hand_calculation():
    w = settling_velocity_m_s(**INPUTS, calibration=_calibration())
    assert w == pytest.approx(EXPECTED_W, rel=1e-5)
    re = INPUTS["liquid_density_kg_m3"] * w * 0.002 / 0.0013
    assert re == pytest.approx(EXPECTED_RE, rel=1e-4)


def test_numpy_numbers_accepted():
    values = dict(INPUTS, particle_diameter_m=np.float32(0.002))
    values["solids_density_kg_m3"] = np.int32(2650)
    w = settling_velocity_m_s(**values, calibration=_calibration())
    assert w == pytest.approx(EXPECTED_W, rel=1e-5)


@pytest.mark.parametrize("name", sorted(INPUTS))
@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        math.nan,
        math.inf,
        None,
        datetime.timedelta(seconds=1),
        datetime.datetime(2026, 1, 1),
        1 + 0j,
        "0.002",
    ],
    ids=repr,
)
def test_every_input_refuses_non_real(name, bad):
    with pytest.raises(ValueError):
        settling_velocity_m_s(**dict(INPUTS, **{name: bad}), calibration=_calibration())


def test_missing_input_refused():
    values = dict(INPUTS)
    del values["drag_coefficient"]
    with pytest.raises(TypeError):
        settling_velocity_m_s(**values, calibration=_calibration())


def test_outside_calibration_refused():
    with pytest.raises(ValueError, match="outside calibration"):
        settling_velocity_m_s(
            **dict(INPUTS, drag_coefficient=2.0), calibration=_calibration()
        )


def test_reynolds_outside_calibration_refused():
    cal = _calibration(particle_reynolds=Interval(1.0, 400.0))
    with pytest.raises(ValueError, match="particle_reynolds"):
        settling_velocity_m_s(**INPUTS, calibration=cal)


def test_lighter_solids_refused():
    cal = _calibration(solids_density_kg_m3=Interval(500.0, 3000.0))
    with pytest.raises(ValueError, match="exceed"):
        settling_velocity_m_s(
            **dict(INPUTS, solids_density_kg_m3=1000.0), calibration=cal
        )


def test_negative_input_refused():
    cal = _calibration(gravity_m_s2=Interval(-10.0, 10.0))
    with pytest.raises(ValueError, match="positive"):
        settling_velocity_m_s(**dict(INPUTS, gravity_m_s2=-9.81), calibration=cal)


def test_calibration_must_match_model_and_fields():
    wrong_model = Calibration(
        model="horizontal_slurry",
        source_url="https://example.org/x",
        source_locator="x",
        conditions="x",
        ranges=dict(_calibration().ranges),
    )
    with pytest.raises(ValueError, match="model"):
        settling_velocity_m_s(**INPUTS, calibration=wrong_model)
    ranges = dict(_calibration().ranges)
    del ranges["particle_reynolds"]
    cal = _calibration()
    object.__setattr__(cal, "ranges", ranges)
    with pytest.raises(ValueError, match="exactly"):
        settling_velocity_m_s(**INPUTS, calibration=cal)
    with pytest.raises(ValueError, match="Calibration"):
        settling_velocity_m_s(**INPUTS, calibration={"model": "isolated_sphere"})


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/x",
        "https://user:secret@example.org/x",
        "ftp://example.org/x",
        "https:///x",
        None,
    ],
)
def test_calibration_requires_credential_free_https(url):
    with pytest.raises(ValueError):
        Calibration(
            model="isolated_sphere",
            source_url=url,
            source_locator="x",
            conditions="x",
            ranges={"a": Interval(0.0, 1.0)},
        )


@pytest.mark.parametrize("lower, upper", [(2.0, 1.0), (math.nan, 1.0), (0.0, True)])
def test_interval_refuses_bad_limits(lower, upper):
    with pytest.raises(ValueError):
        Interval(lower, upper)
