"""Bounded lift-riser flow screens; no design acceptance, no default calibration.

First slice of #1637: isolated-particle settling. Every empirical value and
every applicability bound is a caller input with a source URL, locator and
conditions. Those references are caller-attested, not checked by this code.
No source values are bundled. A numeric range alone does not show that a
correlation applies to a different physical system.

Accepted input domain for every numeric input: a finite real number
(Python int/float, NumPy integer or floating types). Refused with ValueError:
bool and NumPy bool, NaN, infinity, None, masked entries, complex, Decimal,
datetime, timedelta and text.
"""

from dataclasses import dataclass
from math import sqrt
from types import MappingProxyType
from typing import Mapping
from urllib.parse import urlsplit

from worldenergydata.common.disclosure_control import _is_number


def _number(name: str, value: float) -> None:
    if not _is_number(value):
        raise ValueError(f"{name} must be a finite real number, got {value!r}")


@dataclass(frozen=True)
class Interval:
    """Finite inclusive calibration limits, in the unit of the named input.

    Equal endpoints specify one calibration condition. No defaults are provided.
    """

    lower: float
    upper: float

    def __post_init__(self) -> None:
        _number("lower", self.lower)
        _number("upper", self.upper)
        if self.lower > self.upper:
            raise ValueError("calibration interval order is reversed")

    def require(self, name: str, value: float) -> None:
        """Refuse non-real values or values outside this inclusive interval."""
        _number(name, value)
        if not self.lower <= value <= self.upper:
            raise ValueError(f"{name} outside calibration interval")


@dataclass(frozen=True)
class Calibration:
    """Required, immutable, caller-attested source and applicability envelope.

    ``ranges`` holds one Interval per SI argument name of the screen, plus
    any derived quantity the screen checks. ``model`` names the screen it
    applies to, so one screen's envelope cannot be reused for another.
    ``conditions`` states geometry, fluid, temperature, particle shape and
    other limits. A source string is traceability, not proof of validity.
    """

    model: str
    source_url: str
    source_locator: str
    conditions: str
    ranges: Mapping[str, Interval]

    def __post_init__(self) -> None:
        for name in ("model", "source_url", "source_locator", "conditions"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"calibration {name} is required")
        parsed = urlsplit(self.source_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("calibration requires a public HTTPS source reference")
        if (
            not isinstance(self.ranges, Mapping)
            or not self.ranges
            or any(
                not isinstance(key, str) or not isinstance(value, Interval)
                for key, value in self.ranges.items()
            )
        ):
            raise ValueError("calibration requires named intervals")
        object.__setattr__(self, "ranges", MappingProxyType(dict(self.ranges)))

    def require(self, model: str, values: Mapping[str, float], *, derived=()) -> None:
        """Require the matching model and exact fields; then check all values."""
        if self.model != model:
            raise ValueError("calibration model does not match the screen")
        if set(self.ranges) != set(values) | set(derived):
            raise ValueError("calibration fields must match all SI inputs exactly")
        for name, value in values.items():
            self.ranges[name].require(name, value)


def settling_velocity_m_s(
    *,
    particle_diameter_m: float,
    solids_density_kg_m3: float,
    liquid_density_kg_m3: float,
    dynamic_viscosity_pa_s: float,
    gravity_m_s2: float,
    drag_coefficient: float,
    calibration: Calibration,
) -> float:
    """Terminal speed [m/s] of one isolated sphere; NOT hindered slurry settling.

    Weight less buoyancy equals drag on a sphere:
    (pi/6)*d**3*(rho_s-rho_l)*g = Cd*(rho_l*w**2/2)*(pi/4)*d**2, so
    w = sqrt(4*g*d*(rho_s/rho_l-1)/(3*Cd)). Public statement of the same
    balance (assumed locator, not re-fetched for this change): Miedema,
    Slurry Transport, section 4.4, https://eng.libretexts.org/Bookshelves/
    Civil_Engineering/Slurry_Transport_(Miedema).

    Cd must be sourced for the resulting Re = rho_l*w*d/mu and the particle
    shape; the calibration must include a ``particle_reynolds`` interval and
    the computed Re is refused outside it. Valid only for steady settling of
    a heavier isolated sphere in a Newtonian liquid; no wall or particle
    interaction correction. All inputs positive; rho_s must exceed rho_l.
    Calibration ``model`` must be ``"isolated_sphere"``.
    """
    if not isinstance(calibration, Calibration):
        raise ValueError("calibration must be a Calibration")
    values = dict(
        particle_diameter_m=particle_diameter_m,
        solids_density_kg_m3=solids_density_kg_m3,
        liquid_density_kg_m3=liquid_density_kg_m3,
        dynamic_viscosity_pa_s=dynamic_viscosity_pa_s,
        gravity_m_s2=gravity_m_s2,
        drag_coefficient=drag_coefficient,
    )
    calibration.require("isolated_sphere", values, derived=("particle_reynolds",))
    for name, value in values.items():
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    if solids_density_kg_m3 <= liquid_density_kg_m3:
        raise ValueError("solids density must exceed liquid density")
    velocity = sqrt(
        4
        * gravity_m_s2
        * particle_diameter_m
        * (solids_density_kg_m3 / liquid_density_kg_m3 - 1)
        / (3 * drag_coefficient)
    )
    reynolds = (
        liquid_density_kg_m3 * velocity * particle_diameter_m / dynamic_viscosity_pa_s
    )
    calibration.ranges["particle_reynolds"].require("particle_reynolds", reynolds)
    return float(velocity)
