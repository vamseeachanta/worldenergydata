"""
Constants and Unit Conversions for WorldEnergyData

This module provides standardized energy unit conversions and common
constants used across all modules. Units are standardized to enable
consistent calculations and reporting.

Standard Units:
    - Energy: BTU (British Thermal Units)
    - Oil Volume: barrels (bbl)
    - Gas Volume: MCF (thousand cubic feet)
    - Power: MW (megawatts)

Example usage:
    from worldenergydata.common.constants import EnergyUnits, convert_units

    # Convert 1000 barrels of oil to BTU
    btu = convert_units(1000, EnergyUnits.BARREL_OIL, EnergyUnits.BTU)

    # Get conversion factor
    factor = UNIT_CONVERSIONS[EnergyUnits.BARREL_OIL][EnergyUnits.BTU]
"""

from enum import Enum
from typing import Dict, Union

import numpy as np


class EnergyUnits(str, Enum):
    """
    Standard energy units used in the energy industry.

    All conversions are relative to BTU as the base unit for energy,
    with volume units maintaining their native form for oil/gas.
    """

    # Energy units
    BTU = "BTU"  # British Thermal Units (base unit)
    MMBTU = "MMBTU"  # Million BTU
    THERM = "THERM"  # 100,000 BTU
    GJ = "GJ"  # Gigajoules
    MWH = "MWH"  # Megawatt-hours
    KWH = "KWH"  # Kilowatt-hours
    TOE = "TOE"  # Tonnes of Oil Equivalent
    BOE = "BOE"  # Barrels of Oil Equivalent

    # Oil volume units
    BARREL = "BBL"  # Barrel (42 US gallons)
    BARREL_OIL = "BBL_OIL"  # Barrel of crude oil
    GALLON = "GAL"  # US Gallon
    LITER = "L"  # Liter
    CUBIC_METER = "M3"  # Cubic meter

    # Gas volume units
    MCF = "MCF"  # Thousand cubic feet
    MMCF = "MMCF"  # Million cubic feet
    BCF = "BCF"  # Billion cubic feet
    TCF = "TCF"  # Trillion cubic feet
    SCF = "SCF"  # Standard cubic feet

    # Mass units
    TONNE = "TONNE"  # Metric tonne
    SHORT_TON = "SHORT_TON"  # US short ton (2000 lbs)
    LONG_TON = "LONG_TON"  # Imperial long ton (2240 lbs)
    KILOGRAM = "KG"  # Kilogram
    POUND = "LB"  # Pound


#: Gross heat content of dry natural gas, Btu per cubic foot. Every gas-to-energy and
#: gas-to-BOE factor in ``common`` follows from this value.
#: US EIA, Monthly Energy Review, September 2026, Table A4 (p. 231): 1,036 for 2025
#: (preliminary), the same value for dry production and for total consumption. EIA
#: revises the table each year.
#: https://www.eia.gov/totalenergy/data/monthly/pdf/mer_A_FULL.pdf
#: Same value and name as ``assetutilities.units.registry`` (assetutilities#277); a
#: test compares the two when the installed assetutilities carries the constant.
GAS_HEAT_CONTENT_BTU_PER_CF = 1036.0

#: Barrel of oil equivalent, Btu: 26 U.S.C. 45K(d)(5), a Btu content of 5.8 million.
#: https://www.law.cornell.edu/uscode/text/26/45K
BOE_BTU = 5.8e6

#: Tonne of oil equivalent, GJ: 10^7 kcal (IT) = 41.868 GJ, the IEA definition.
_TOE_GJ = 41.868

#: Exact unit definitions (NIST SP 811, App. B.8 and B.9). Every volume, mass and
#: Btu factor below is derived from these, so both directions agree.
#: Litres per U.S. gallon: 231 in^3 x (0.0254 m/in)^3 = 3.785411784 L.
_L_PER_GAL = 3.785411784
#: Litres per barrel: 42 U.S. gallons = 158.987294928 L.
_L_PER_BBL = 42 * _L_PER_GAL
#: Kilograms per avoirdupois pound.
_KG_PER_LB = 0.45359237
_LB_PER_SHORT_TON = 2000.0
_LB_PER_LONG_TON = 2240.0
#: Joules per Btu (International Table): 4.1868 J/(g K) x 453.59237 g x 5/9 K.
_J_PER_BTU = 1055.05585262
_J_PER_KWH = 3.6e6
#: Gigajoules per million Btu, 1.05505585262, from the same Btu as the watt-hour
#: factors, so a route through GJ and one through MWh agree (#2785). NIST SP 811
#: B.8 prints the seven-figure 1.055056.
_GJ_PER_MMBTU = _J_PER_BTU * 1e6 / 1e9

_MCF_TO_MMBTU = GAS_HEAT_CONTENT_BTU_PER_CF / 1000.0

#: BOE per thousand cubic feet of gas, 0.17862 (1 BOE is 5.598 MCF).
MCF_TO_BOE = GAS_HEAT_CONTENT_BTU_PER_CF * 1000.0 / BOE_BTU

# Conversion factors to base units
# Energy: conversions TO BTU
# Volume: conversions are between same-type units
UNIT_CONVERSIONS: Dict[EnergyUnits, Dict[EnergyUnits, float]] = {
    # BTU conversions (base energy unit)
    EnergyUnits.BTU: {
        EnergyUnits.BTU: 1.0,
        EnergyUnits.MMBTU: 1e-6,
        EnergyUnits.THERM: 1e-5,
        EnergyUnits.GJ: _GJ_PER_MMBTU / 1e6,
        EnergyUnits.MWH: _J_PER_BTU / (_J_PER_KWH * 1e3),
        EnergyUnits.KWH: _J_PER_BTU / _J_PER_KWH,
    },
    EnergyUnits.MMBTU: {
        EnergyUnits.BTU: 1e6,
        EnergyUnits.MMBTU: 1.0,
        EnergyUnits.THERM: 10.0,
        EnergyUnits.GJ: _GJ_PER_MMBTU,
        EnergyUnits.MWH: _J_PER_BTU * 1e6 / (_J_PER_KWH * 1e3),
        EnergyUnits.KWH: _J_PER_BTU * 1e6 / _J_PER_KWH,
    },
    EnergyUnits.MWH: {
        EnergyUnits.BTU: _J_PER_KWH * 1e3 / _J_PER_BTU,
        EnergyUnits.MMBTU: _J_PER_KWH * 1e3 / _J_PER_BTU / 1e6,
        EnergyUnits.KWH: 1000.0,
        EnergyUnits.GJ: 3.6,
        EnergyUnits.MWH: 1.0,
    },
    EnergyUnits.KWH: {
        EnergyUnits.BTU: _J_PER_KWH / _J_PER_BTU,
        EnergyUnits.MMBTU: _J_PER_KWH / _J_PER_BTU / 1e6,
        EnergyUnits.KWH: 1.0,
        EnergyUnits.MWH: 0.001,
        EnergyUnits.GJ: 0.0036,
    },
    EnergyUnits.GJ: {
        EnergyUnits.BTU: 1e6 / _GJ_PER_MMBTU,
        EnergyUnits.MMBTU: 1.0 / _GJ_PER_MMBTU,
        EnergyUnits.GJ: 1.0,
        EnergyUnits.MWH: 1.0 / 3.6,
        EnergyUnits.KWH: 1e3 / 3.6,
    },
    # Oil volume conversions
    EnergyUnits.BARREL: {
        EnergyUnits.BARREL: 1.0,
        EnergyUnits.GALLON: 42.0,
        EnergyUnits.LITER: _L_PER_BBL,
        EnergyUnits.CUBIC_METER: _L_PER_BBL / 1e3,
    },
    EnergyUnits.BARREL_OIL: {
        EnergyUnits.BARREL_OIL: 1.0,
        EnergyUnits.BARREL: 1.0,
        EnergyUnits.BTU: 5.8e6,  # ~5.8 MMBTU per barrel of oil
        EnergyUnits.MMBTU: 5.8,
        EnergyUnits.BOE: 1.0,
        EnergyUnits.GJ: BOE_BTU / 1e6 * _GJ_PER_MMBTU,
    },
    EnergyUnits.GALLON: {
        EnergyUnits.GALLON: 1.0,
        EnergyUnits.BARREL: 1 / 42,
        EnergyUnits.LITER: _L_PER_GAL,
        EnergyUnits.CUBIC_METER: _L_PER_GAL / 1e3,
    },
    EnergyUnits.LITER: {
        EnergyUnits.LITER: 1.0,
        EnergyUnits.GALLON: 1.0 / _L_PER_GAL,
        EnergyUnits.BARREL: 1.0 / _L_PER_BBL,
        EnergyUnits.CUBIC_METER: 0.001,
    },
    EnergyUnits.CUBIC_METER: {
        EnergyUnits.CUBIC_METER: 1.0,
        EnergyUnits.BARREL: 1e3 / _L_PER_BBL,
        EnergyUnits.GALLON: 1e3 / _L_PER_GAL,
        EnergyUnits.LITER: 1000.0,
    },
    # Gas volume conversions
    EnergyUnits.MCF: {
        EnergyUnits.MCF: 1.0,
        EnergyUnits.SCF: 1000.0,
        EnergyUnits.MMCF: 0.001,
        EnergyUnits.BCF: 1e-6,
        EnergyUnits.TCF: 1e-9,
        EnergyUnits.BTU: GAS_HEAT_CONTENT_BTU_PER_CF * 1000.0,
        EnergyUnits.MMBTU: _MCF_TO_MMBTU,
        EnergyUnits.BOE: MCF_TO_BOE,
        EnergyUnits.GJ: _MCF_TO_MMBTU * _GJ_PER_MMBTU,
    },
    EnergyUnits.SCF: {
        EnergyUnits.SCF: 1.0,
        EnergyUnits.MCF: 0.001,
        EnergyUnits.MMCF: 1e-6,
        EnergyUnits.BTU: GAS_HEAT_CONTENT_BTU_PER_CF,
    },
    EnergyUnits.MMCF: {
        EnergyUnits.MMCF: 1.0,
        EnergyUnits.MCF: 1000.0,
        EnergyUnits.SCF: 1e6,
        EnergyUnits.BCF: 0.001,
        EnergyUnits.TCF: 1e-6,
        EnergyUnits.MMBTU: _MCF_TO_MMBTU * 1000.0,
        EnergyUnits.BOE: MCF_TO_BOE * 1000.0,
    },
    EnergyUnits.BCF: {
        EnergyUnits.BCF: 1.0,
        EnergyUnits.MMCF: 1000.0,
        EnergyUnits.MCF: 1e6,
        EnergyUnits.SCF: 1e9,
        EnergyUnits.TCF: 0.001,
        EnergyUnits.BOE: MCF_TO_BOE * 1e6,
    },
    EnergyUnits.TCF: {
        EnergyUnits.TCF: 1.0,
        EnergyUnits.BCF: 1000.0,
        EnergyUnits.MMCF: 1e6,
        EnergyUnits.MCF: 1e9,
        EnergyUnits.SCF: 1e12,
        EnergyUnits.BOE: MCF_TO_BOE * 1e9,
    },
    # BOE (Barrel of Oil Equivalent) conversions
    EnergyUnits.BOE: {
        EnergyUnits.BOE: 1.0,
        EnergyUnits.BARREL_OIL: 1.0,
        EnergyUnits.MCF: 1.0 / MCF_TO_BOE,
        EnergyUnits.MMBTU: 5.8,
        EnergyUnits.BTU: 5.8e6,
        EnergyUnits.GJ: BOE_BTU / 1e6 * _GJ_PER_MMBTU,
    },
    # TOE (Tonne of Oil Equivalent) conversions
    EnergyUnits.TOE: {
        EnergyUnits.TOE: 1.0,
        # 7.33 is barrels per tonne of crude (a density), not boe per toe; on the
        # 5.8 MMBtu boe the energy route gives 6.842 (#2502).
        EnergyUnits.BOE: _TOE_GJ / _GJ_PER_MMBTU / (BOE_BTU / 1e6),
        EnergyUnits.GJ: _TOE_GJ,
        EnergyUnits.MMBTU: _TOE_GJ / _GJ_PER_MMBTU,
        EnergyUnits.BTU: _TOE_GJ / _GJ_PER_MMBTU * 1e6,
        EnergyUnits.MWH: _TOE_GJ / 3.6,
    },
    # Mass conversions
    EnergyUnits.TONNE: {
        EnergyUnits.TONNE: 1.0,
        EnergyUnits.KILOGRAM: 1000.0,
        EnergyUnits.POUND: 1e3 / _KG_PER_LB,
        EnergyUnits.SHORT_TON: 1e3 / (_LB_PER_SHORT_TON * _KG_PER_LB),
        EnergyUnits.LONG_TON: 1e3 / (_LB_PER_LONG_TON * _KG_PER_LB),
    },
    EnergyUnits.KILOGRAM: {
        EnergyUnits.KILOGRAM: 1.0,
        EnergyUnits.TONNE: 0.001,
        EnergyUnits.POUND: 1.0 / _KG_PER_LB,
    },
    EnergyUnits.POUND: {
        EnergyUnits.POUND: 1.0,
        EnergyUnits.KILOGRAM: _KG_PER_LB,
        EnergyUnits.TONNE: _KG_PER_LB / 1e3,
    },
    EnergyUnits.SHORT_TON: {
        EnergyUnits.SHORT_TON: 1.0,
        EnergyUnits.TONNE: _LB_PER_SHORT_TON * _KG_PER_LB / 1e3,
        EnergyUnits.POUND: _LB_PER_SHORT_TON,
        EnergyUnits.LONG_TON: _LB_PER_SHORT_TON / _LB_PER_LONG_TON,
    },
    EnergyUnits.LONG_TON: {
        EnergyUnits.LONG_TON: 1.0,
        EnergyUnits.TONNE: _LB_PER_LONG_TON * _KG_PER_LB / 1e3,
        EnergyUnits.POUND: _LB_PER_LONG_TON,
        EnergyUnits.SHORT_TON: _LB_PER_LONG_TON / _LB_PER_SHORT_TON,
    },
}


def convert_units(
    value: float,
    from_unit: Union[EnergyUnits, str],
    to_unit: Union[EnergyUnits, str],
) -> float:
    """
    Convert a value from one unit to another.

    Args:
        value: A real number (int, float, NumPy integer or float) or a
            NumPy array or pandas Series of them. NaN stays NaN.
        from_unit: The source unit, an EnergyUnits member or its exact name
        to_unit: The target unit, an EnergyUnits member or its exact name

    Returns:
        The converted value

    Raises:
        TypeError: If value is None, a bool, a date, datetime, timedelta,
            complex, text, list or object array, or a unit is not text
        ValueError: If value is a masked array with masked entries, a unit
            name is unknown, or the conversion is not supported

    Example:
        # Convert 1000 barrels of oil to BTU
        btu = convert_units(1000, EnergyUnits.BARREL_OIL, EnergyUnits.BTU)

        # Convert using string units
        mcf = convert_units(100, "BBL_OIL", "MCF")
    """
    # Refuse what multiplication would silently misread (#2786): a bool as
    # 0/1, a timedelta64 truncated to whole units, a list repeated.
    if isinstance(value, (list, tuple)) or value is None:
        raise TypeError(f"value must be a real number or array, got {value!r}")
    if not (isinstance(value, (int, float)) and not isinstance(value, bool)):
        kind = np.asarray(value).dtype.kind
        if kind not in "iuf":
            raise TypeError(
                f"value must be a real number or array, got {type(value).__name__}"
                f" of dtype kind {kind!r}"
            )
        if np.ma.is_masked(value):
            raise ValueError("value has masked entries; fill or drop them first")
    for name, unit in (("from_unit", from_unit), ("to_unit", to_unit)):
        if not isinstance(unit, str):
            raise TypeError(
                f"{name} must be an EnergyUnits member or its name, got {unit!r}"
            )

    # Handle string inputs
    if isinstance(from_unit, str):
        from_unit = EnergyUnits(from_unit)
    if isinstance(to_unit, str):
        to_unit = EnergyUnits(to_unit)

    # Same unit, no conversion needed
    if from_unit == to_unit:
        return value

    # Direct conversion available
    if from_unit in UNIT_CONVERSIONS:
        if to_unit in UNIT_CONVERSIONS[from_unit]:
            return value * UNIT_CONVERSIONS[from_unit][to_unit]

    # Try reverse conversion
    if to_unit in UNIT_CONVERSIONS:
        if from_unit in UNIT_CONVERSIONS[to_unit]:
            return value / UNIT_CONVERSIONS[to_unit][from_unit]

    raise ValueError(
        f"No conversion available from {from_unit.value} to {to_unit.value}"
    )


def get_conversion_factor(
    from_unit: Union[EnergyUnits, str],
    to_unit: Union[EnergyUnits, str],
) -> float:
    """
    Get the conversion factor between two units.

    Args:
        from_unit: The source unit
        to_unit: The target unit

    Returns:
        The conversion factor (multiply source value by this)

    Raises:
        ValueError: If conversion is not supported
    """
    return convert_units(1.0, from_unit, to_unit)


# Common constants for energy data processing
class DataConstants:
    """Common constants used in energy data processing."""

    # API number formats
    API_10_PATTERN = r"^\d{10}$"  # 10-digit API (state + county + sequence)
    API_12_PATTERN = r"^\d{12}$"  # 12-digit API (includes sidetrack)
    API_14_PATTERN = r"^\d{14}$"  # 14-digit API (includes completion)

    # Date formats commonly used in energy data
    DATE_FORMAT_YYYYMM = "%Y%m"  # BSEE production month format
    DATE_FORMAT_YYYYMMDD = "%Y%m%d"  # Compact date format
    DATE_FORMAT_ISO = "%Y-%m-%d"  # ISO 8601 date format
    DATE_FORMAT_US = "%m/%d/%Y"  # US date format

    # Coordinate system constants
    NAD27_EPSG = 4267  # NAD27 coordinate system
    NAD83_EPSG = 4269  # NAD83 coordinate system
    WGS84_EPSG = 4326  # WGS84 coordinate system

    # OCS area codes
    OCS_AREAS = {
        "GOM": "Gulf of Mexico",
        "PAC": "Pacific",
        "ATL": "Atlantic",
        "ALA": "Alaska",
    }

    # Well status codes (common across agencies)
    WELL_STATUS_ACTIVE = ["ACTIVE", "PRODUCING", "PROD"]
    WELL_STATUS_INACTIVE = ["INACTIVE", "SHUT-IN", "SI"]
    WELL_STATUS_PLUGGED = ["PLUGGED", "P&A", "PA"]
    WELL_STATUS_ABANDONED = ["ABANDONED", "ABN"]

    # Production data thresholds
    MAX_REASONABLE_OIL_BBL_DAY = 100000  # Max 100k bbl/day per well
    MAX_REASONABLE_GAS_MCF_DAY = 500000  # Max 500k MCF/day per well
    MAX_REASONABLE_WATER_BBL_DAY = 500000  # Max 500k bbl/day water per well

    # Financial constants
    DEFAULT_DISCOUNT_RATE = 0.10  # 10% default discount rate
    DEFAULT_ROYALTY_RATE = 0.125  # 12.5% federal royalty
    DEFAULT_SEVERANCE_TAX = 0.05  # 5% typical severance tax


# Aliases for common unit conversions
def bbl_to_boe(barrels: float) -> float:
    """Convert barrels of oil to BOE (1:1 for oil)."""
    return barrels


def mcf_to_boe(mcf: float) -> float:
    """Convert MCF of gas to BOE (5.598 MCF = 1 BOE)."""
    return convert_units(mcf, EnergyUnits.MCF, EnergyUnits.BOE)


def boe_to_mcf(boe: float) -> float:
    """Convert BOE to MCF of gas (1 BOE = 5.598 MCF)."""
    return convert_units(boe, EnergyUnits.BOE, EnergyUnits.MCF)


def boe_to_mmbtu(boe: float) -> float:
    """Convert BOE to MMBTU (~1 BOE = 5.8 MMBTU)."""
    return convert_units(boe, EnergyUnits.BOE, EnergyUnits.MMBTU)
