"""
Tests for worldenergydata.common.constants module.

Tests cover:
- EnergyUnits enum has all units
- UNIT_CONVERSIONS dictionary is complete
- convert_units() works correctly
- Helper functions (bbl_to_boe, mcf_to_boe, etc.)
"""

import pytest


class TestEnergyUnits:
    """Tests for EnergyUnits enum."""

    def test_energy_units_exist(self):
        """Test all energy units are defined."""
        from worldenergydata.common.constants import EnergyUnits

        energy_units = [
            EnergyUnits.BTU,
            EnergyUnits.MMBTU,
            EnergyUnits.THERM,
            EnergyUnits.GJ,
            EnergyUnits.MWH,
            EnergyUnits.KWH,
            EnergyUnits.TOE,
            EnergyUnits.BOE,
        ]

        for unit in energy_units:
            assert unit is not None

    def test_oil_volume_units_exist(self):
        """Test all oil volume units are defined."""
        from worldenergydata.common.constants import EnergyUnits

        oil_units = [
            EnergyUnits.BARREL,
            EnergyUnits.BARREL_OIL,
            EnergyUnits.GALLON,
            EnergyUnits.LITER,
            EnergyUnits.CUBIC_METER,
        ]

        for unit in oil_units:
            assert unit is not None

    def test_gas_volume_units_exist(self):
        """Test all gas volume units are defined."""
        from worldenergydata.common.constants import EnergyUnits

        gas_units = [
            EnergyUnits.MCF,
            EnergyUnits.MMCF,
            EnergyUnits.BCF,
            EnergyUnits.TCF,
            EnergyUnits.SCF,
        ]

        for unit in gas_units:
            assert unit is not None

    def test_mass_units_exist(self):
        """Test all mass units are defined."""
        from worldenergydata.common.constants import EnergyUnits

        mass_units = [
            EnergyUnits.TONNE,
            EnergyUnits.SHORT_TON,
            EnergyUnits.LONG_TON,
            EnergyUnits.KILOGRAM,
            EnergyUnits.POUND,
        ]

        for unit in mass_units:
            assert unit is not None

    def test_enum_values_are_strings(self):
        """Test EnergyUnits values are strings."""
        from worldenergydata.common.constants import EnergyUnits

        for unit in EnergyUnits:
            assert isinstance(unit.value, str)

    def test_enum_inherits_from_str(self):
        """Test EnergyUnits inherits from str for easy string usage."""
        from worldenergydata.common.constants import EnergyUnits

        assert isinstance(EnergyUnits.BTU, str)
        assert EnergyUnits.BTU == "BTU"


class TestUnitConversions:
    """Tests for UNIT_CONVERSIONS dictionary."""

    def test_btu_conversions_exist(self):
        """Test BTU has conversions to other energy units."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        assert EnergyUnits.BTU in UNIT_CONVERSIONS
        btu_conversions = UNIT_CONVERSIONS[EnergyUnits.BTU]

        assert EnergyUnits.MMBTU in btu_conversions
        assert EnergyUnits.THERM in btu_conversions
        assert EnergyUnits.GJ in btu_conversions
        assert EnergyUnits.MWH in btu_conversions

    def test_identity_conversions(self):
        """Test each unit converts to itself with factor 1.0."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS

        for unit, conversions in UNIT_CONVERSIONS.items():
            if unit in conversions:
                assert conversions[unit] == 1.0

    def test_mmbtu_conversions(self):
        """Test MMBTU conversions are correct."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        mmbtu = UNIT_CONVERSIONS[EnergyUnits.MMBTU]

        assert mmbtu[EnergyUnits.BTU] == 1e6
        assert mmbtu[EnergyUnits.THERM] == 10.0

    def test_barrel_conversions(self):
        """Test barrel conversions are correct."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        barrel = UNIT_CONVERSIONS[EnergyUnits.BARREL]

        assert barrel[EnergyUnits.GALLON] == 42.0  # 42 gallons per barrel
        assert barrel[EnergyUnits.LITER] == pytest.approx(158.987, rel=0.01)

    def test_mcf_conversions(self):
        """Test MCF conversions are correct."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        mcf = UNIT_CONVERSIONS[EnergyUnits.MCF]

        assert mcf[EnergyUnits.SCF] == 1000.0
        assert mcf[EnergyUnits.MMCF] == 0.001
        assert mcf[EnergyUnits.MMBTU] == pytest.approx(1.036)

    def test_boe_conversions(self):
        """Test BOE conversions are correct."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        boe = UNIT_CONVERSIONS[EnergyUnits.BOE]

        assert boe[EnergyUnits.BARREL_OIL] == 1.0
        assert boe[EnergyUnits.MCF] == pytest.approx(5.598456, rel=1e-6)
        assert boe[EnergyUnits.MMBTU] == pytest.approx(5.8, rel=0.01)

    def test_mass_conversions(self):
        """Test mass conversions are correct."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        tonne = UNIT_CONVERSIONS[EnergyUnits.TONNE]

        assert tonne[EnergyUnits.KILOGRAM] == 1000.0
        assert tonne[EnergyUnits.POUND] == pytest.approx(2204.62, rel=0.01)


class TestConvertUnits:
    """Tests for convert_units() function."""

    def test_same_unit_returns_value(self):
        """Test converting to same unit returns original value."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(100.0, EnergyUnits.BTU, EnergyUnits.BTU)

        assert result == 100.0

    def test_btu_to_mmbtu(self):
        """Test BTU to MMBTU conversion."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(1_000_000, EnergyUnits.BTU, EnergyUnits.MMBTU)

        assert result == 1.0

    def test_mmbtu_to_btu(self):
        """Test MMBTU to BTU conversion."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(1.0, EnergyUnits.MMBTU, EnergyUnits.BTU)

        assert result == 1_000_000

    def test_barrel_to_gallon(self):
        """Test barrel to gallon conversion."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(1.0, EnergyUnits.BARREL, EnergyUnits.GALLON)

        assert result == 42.0

    def test_mcf_to_scf(self):
        """Test MCF to SCF conversion."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(1.0, EnergyUnits.MCF, EnergyUnits.SCF)

        assert result == 1000.0

    def test_boe_to_mcf(self):
        """Test BOE to MCF conversion."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        result = convert_units(1.0, EnergyUnits.BOE, EnergyUnits.MCF)

        assert result == pytest.approx(5.598456, rel=1e-6)

    def test_string_input_units(self):
        """Test convert_units accepts string unit names."""
        from worldenergydata.common.constants import convert_units

        result = convert_units(1.0, "MMBTU", "BTU")

        assert result == 1_000_000

    def test_reverse_conversion_calculated(self):
        """Test reverse conversion is calculated when direct not available."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        # GALLON -> BARREL (reverse of BARREL -> GALLON)
        result = convert_units(42.0, EnergyUnits.GALLON, EnergyUnits.BARREL)

        assert result == pytest.approx(1.0, rel=0.01)

    def test_invalid_conversion_raises(self):
        """Test invalid conversion raises ValueError."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        with pytest.raises(ValueError) as exc_info:
            # POUND to MWH has no conversion path
            convert_units(1.0, EnergyUnits.POUND, EnergyUnits.MWH)

        assert "No conversion available" in str(exc_info.value)

    def test_invalid_string_unit_raises(self):
        """Test invalid string unit raises ValueError."""
        from worldenergydata.common.constants import convert_units

        with pytest.raises(ValueError):
            convert_units(1.0, "INVALID_UNIT", "BTU")


class TestGetConversionFactor:
    """Tests for get_conversion_factor() function."""

    def test_returns_conversion_factor(self):
        """Test get_conversion_factor returns correct factor."""
        from worldenergydata.common.constants import EnergyUnits, get_conversion_factor

        factor = get_conversion_factor(EnergyUnits.MMBTU, EnergyUnits.BTU)

        assert factor == 1_000_000

    def test_same_unit_returns_one(self):
        """Test conversion factor for same unit is 1.0."""
        from worldenergydata.common.constants import EnergyUnits, get_conversion_factor

        factor = get_conversion_factor(EnergyUnits.BTU, EnergyUnits.BTU)

        assert factor == 1.0

    def test_string_units(self):
        """Test get_conversion_factor accepts string units."""
        from worldenergydata.common.constants import get_conversion_factor

        factor = get_conversion_factor("MCF", "SCF")

        assert factor == 1000.0


class TestDataConstants:
    """Tests for DataConstants class."""

    def test_api_patterns(self):
        """Test API number patterns are valid regex."""
        import re

        from worldenergydata.common.constants import DataConstants

        assert re.match(DataConstants.API_10_PATTERN, "1234567890")
        assert re.match(DataConstants.API_12_PATTERN, "123456789012")
        assert re.match(DataConstants.API_14_PATTERN, "12345678901234")

        assert not re.match(DataConstants.API_10_PATTERN, "12345")
        assert not re.match(DataConstants.API_12_PATTERN, "1234567890")

    def test_date_formats(self):
        """Test date format strings are valid."""
        from datetime import datetime

        from worldenergydata.common.constants import DataConstants

        assert datetime.strptime("202312", DataConstants.DATE_FORMAT_YYYYMM)
        assert datetime.strptime("20231215", DataConstants.DATE_FORMAT_YYYYMMDD)
        assert datetime.strptime("2023-12-15", DataConstants.DATE_FORMAT_ISO)
        assert datetime.strptime("12/15/2023", DataConstants.DATE_FORMAT_US)

    def test_coordinate_systems(self):
        """Test coordinate system EPSG codes are defined."""
        from worldenergydata.common.constants import DataConstants

        assert DataConstants.NAD27_EPSG == 4267
        assert DataConstants.NAD83_EPSG == 4269
        assert DataConstants.WGS84_EPSG == 4326

    def test_ocs_areas(self):
        """Test OCS area codes are defined."""
        from worldenergydata.common.constants import DataConstants

        assert "GOM" in DataConstants.OCS_AREAS
        assert "PAC" in DataConstants.OCS_AREAS
        assert DataConstants.OCS_AREAS["GOM"] == "Gulf of Mexico"

    def test_well_status_codes(self):
        """Test well status code lists are defined."""
        from worldenergydata.common.constants import DataConstants

        assert "ACTIVE" in DataConstants.WELL_STATUS_ACTIVE
        assert "PRODUCING" in DataConstants.WELL_STATUS_ACTIVE
        assert "SHUT-IN" in DataConstants.WELL_STATUS_INACTIVE
        assert "PLUGGED" in DataConstants.WELL_STATUS_PLUGGED
        assert "ABANDONED" in DataConstants.WELL_STATUS_ABANDONED

    def test_production_thresholds(self):
        """Test production thresholds are reasonable."""
        from worldenergydata.common.constants import DataConstants

        assert DataConstants.MAX_REASONABLE_OIL_BBL_DAY == 100000
        assert DataConstants.MAX_REASONABLE_GAS_MCF_DAY == 500000
        assert DataConstants.MAX_REASONABLE_WATER_BBL_DAY == 500000

    def test_financial_constants(self):
        """Test financial constants are defined."""
        from worldenergydata.common.constants import DataConstants

        assert DataConstants.DEFAULT_DISCOUNT_RATE == 0.10
        assert DataConstants.DEFAULT_ROYALTY_RATE == 0.125
        assert DataConstants.DEFAULT_SEVERANCE_TAX == 0.05


class TestHelperFunctions:
    """Tests for helper conversion functions."""

    def test_bbl_to_boe(self):
        """Test bbl_to_boe returns 1:1 for oil barrels."""
        from worldenergydata.common.constants import bbl_to_boe

        result = bbl_to_boe(100.0)

        assert result == 100.0

    def test_mcf_to_boe(self):
        """Test mcf_to_boe conversion."""
        from worldenergydata.common.constants import mcf_to_boe

        result = mcf_to_boe(5.598456)

        assert result == pytest.approx(1.0, rel=1e-6)

    def test_mcf_to_boe_large_value(self):
        """Test mcf_to_boe with larger value."""
        from worldenergydata.common.constants import mcf_to_boe

        result = mcf_to_boe(1000.0)

        # 1000 MCF x 1.036 MMBTU/MCF / 5.8 MMBTU/BOE
        assert result == pytest.approx(178.6207, rel=1e-6)

    def test_boe_to_mcf(self):
        """Test boe_to_mcf conversion."""
        from worldenergydata.common.constants import boe_to_mcf

        result = boe_to_mcf(1.0)

        assert result == pytest.approx(5.598456, rel=1e-6)

    def test_boe_to_mcf_large_value(self):
        """Test boe_to_mcf with larger value."""
        from worldenergydata.common.constants import boe_to_mcf

        result = boe_to_mcf(100.0)

        assert result == pytest.approx(559.8456, rel=1e-6)

    def test_boe_to_mmbtu(self):
        """Test boe_to_mmbtu conversion."""
        from worldenergydata.common.constants import boe_to_mmbtu

        result = boe_to_mmbtu(1.0)

        assert result == pytest.approx(5.8, rel=0.01)

    def test_boe_to_mmbtu_large_value(self):
        """Test boe_to_mmbtu with larger value."""
        from worldenergydata.common.constants import boe_to_mmbtu

        result = boe_to_mmbtu(100.0)

        assert result == pytest.approx(580.0, rel=0.01)


class TestConversionConsistency:
    """Tests for conversion consistency and round-trip accuracy."""

    def test_round_trip_btu_mmbtu(self):
        """Test BTU -> MMBTU -> BTU round trip."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        original = 5_000_000
        mmbtu = convert_units(original, EnergyUnits.BTU, EnergyUnits.MMBTU)
        back = convert_units(mmbtu, EnergyUnits.MMBTU, EnergyUnits.BTU)

        assert back == pytest.approx(original, rel=0.001)

    def test_round_trip_barrel_gallon(self):
        """Test BARREL -> GALLON -> BARREL round trip."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        original = 10.0
        gallon = convert_units(original, EnergyUnits.BARREL, EnergyUnits.GALLON)
        back = convert_units(gallon, EnergyUnits.GALLON, EnergyUnits.BARREL)

        assert back == pytest.approx(original, rel=0.01)

    def test_round_trip_mcf_scf(self):
        """Test MCF -> SCF -> MCF round trip."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        original = 50.0
        scf = convert_units(original, EnergyUnits.MCF, EnergyUnits.SCF)
        back = convert_units(scf, EnergyUnits.SCF, EnergyUnits.MCF)

        assert back == pytest.approx(original, rel=0.001)

    def test_chain_conversion_consistency(self):
        """Test chained conversions maintain consistency."""
        from worldenergydata.common.constants import EnergyUnits, convert_units

        # BOE -> MCF -> BOE should be consistent
        original_boe = 10.0
        mcf = convert_units(original_boe, EnergyUnits.BOE, EnergyUnits.MCF)
        back_boe = convert_units(mcf, EnergyUnits.MCF, EnergyUnits.BOE)

        assert back_boe == pytest.approx(original_boe, rel=1e-12)


class TestGasHeatContent:
    """Every gas energy factor follows from one sourced heat content (#2414)."""

    def test_published_value(self):
        # US EIA, Monthly Energy Review, September 2026, Table A4, 2025 (preliminary).
        from worldenergydata.common.constants import GAS_HEAT_CONTENT_BTU_PER_CF

        assert GAS_HEAT_CONTENT_BTU_PER_CF == 1036

    @pytest.mark.parametrize(
        "unit, cubic_feet",
        [("SCF", 1), ("MCF", 1e3), ("MMCF", 1e6), ("BCF", 1e9), ("TCF", 1e12)],
    )
    def test_every_gas_entry_follows_from_it(self, unit, cubic_feet):
        from worldenergydata.common.constants import (
            GAS_HEAT_CONTENT_BTU_PER_CF,
            UNIT_CONVERSIONS,
            EnergyUnits,
        )

        btu = cubic_feet * GAS_HEAT_CONTENT_BTU_PER_CF
        expected = {
            EnergyUnits.BTU: btu,
            EnergyUnits.MMBTU: btu / 1e6,
            EnergyUnits.BOE: btu / 5.8e6,
            EnergyUnits.GJ: btu * 1055.05585262 / 1e9,
        }
        factors = UNIT_CONVERSIONS[EnergyUnits(unit)]
        checked = expected.keys() & factors.keys()
        assert checked
        for target in checked:
            assert factors[target] == pytest.approx(expected[target], rel=1e-12), target

    def test_unit_registry_uses_the_same_factor(self):
        from worldenergydata.common import units
        from worldenergydata.common.constants import mcf_to_boe

        assert units.convert(1.0, "mcf", "boe") == mcf_to_boe(1.0)

    def test_matches_assetutilities(self):
        from assetutilities.units import registry

        from worldenergydata.common.constants import GAS_HEAT_CONTENT_BTU_PER_CF

        shared = getattr(registry, "GAS_HEAT_CONTENT_BTU_PER_CF", None)
        if shared is None:
            pytest.skip("the pinned assetutilities predates the shared constant")
        assert GAS_HEAT_CONTENT_BTU_PER_CF == shared


class TestGigajoule:
    """Every Btu-based GJ entry uses 1,055.05585262 J per IT Btu, NIST SP 811 B.8 (#2785)."""

    @pytest.mark.parametrize(
        "unit, btu", [("BTU", 1.0), ("MMBTU", 1e6), ("BOE", 5.8e6), ("BBL_OIL", 5.8e6)]
    )
    def test_to_gj(self, unit, btu):
        from worldenergydata.common.constants import convert_units

        assert convert_units(1.0, unit, "GJ") == pytest.approx(
            btu * 1055.05585262 / 1e9, rel=1e-12, abs=0
        )

    @pytest.mark.parametrize("unit", ["BTU", "MMBTU"])
    def test_round_trip(self, unit):
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        there = UNIT_CONVERSIONS[EnergyUnits(unit)][EnergyUnits.GJ]
        back = UNIT_CONVERSIONS[EnergyUnits.GJ][EnergyUnits(unit)]
        assert there * back == pytest.approx(1.0, rel=1e-12)

    @pytest.mark.parametrize(
        ("start", "via", "end"),
        [
            ("BTU", "GJ", "MWH"),
            ("BTU", "MWH", "GJ"),
            ("MMBTU", "GJ", "KWH"),
            ("MMBTU", "MWH", "GJ"),
            ("GJ", "MWH", "MMBTU"),
            ("GJ", "KWH", "BTU"),
            ("TOE", "MMBTU", "MWH"),
            ("TOE", "MWH", "MMBTU"),
            ("TOE", "MWH", "BTU"),
        ],
    )
    def test_every_route_agrees(self, start, via, end):
        """One Btu definition: going through GJ or through MWh gives the same value (#2785)."""
        from worldenergydata.common.constants import convert_units

        direct = convert_units(1.0, start, end)
        routed = convert_units(convert_units(1.0, start, via), via, end)
        # abs=0: BTU-sized results are near 1e-7, under pytest's default abs of 1e-12.
        assert routed == pytest.approx(direct, rel=1e-12, abs=0)

    def test_gj_per_mmbtu_is_the_exact_definition(self):
        # 1055.05585262 J x 1e6 / 1e9 J per GJ = 1.05505585262 GJ per MMBtu.
        from worldenergydata.common.constants import convert_units

        assert convert_units(1.0, "MMBTU", "GJ") == pytest.approx(
            1.05505585262, rel=1e-12, abs=0
        )


class TestTonneOfOilEquivalent:
    """1 toe is 41.868 GJ (10 Gcal, IEA); every TOE entry must agree (#2502)."""

    def test_toe_to_boe_follows_from_energy(self):
        # Hand check: 41.868 GJ / (5.8 MMBtu x 1.05505585262 GJ/MMBtu) = 6.8419 boe.
        from worldenergydata.common.constants import convert_units

        assert convert_units(1.0, "TOE", "BOE") == pytest.approx(6.8420, rel=1e-4)

    @pytest.mark.parametrize("via", ["BOE", "GJ"])
    def test_routes_to_mmbtu_agree(self, via):
        from worldenergydata.common.constants import convert_units

        direct = convert_units(1.0, "TOE", "MMBTU")
        routed = convert_units(convert_units(1.0, "TOE", via), via, "MMBTU")
        assert routed == pytest.approx(direct, rel=1e-12)

    def test_published_entries(self):
        from worldenergydata.common.constants import UNIT_CONVERSIONS, EnergyUnits

        toe = UNIT_CONVERSIONS[EnergyUnits.TOE]
        assert toe[EnergyUnits.GJ] == 41.868
        assert toe[EnergyUnits.MMBTU] == pytest.approx(41.868 / 1.05505585262, rel=1e-12)
        assert toe[EnergyUnits.BTU] == pytest.approx(41.868e6 / 1.05505585262, rel=1e-12)
        assert toe[EnergyUnits.MWH] == pytest.approx(41.868 / 3.6, rel=1e-12)


class TestExactDefinitions:
    """Volume, mass and energy factors follow the exact unit definitions (#2649).

    Hand values (NIST SP 811 App. B.8/B.9 definitions): 1 gal = 231 in^3 =
    3.785411784 L; 1 bbl = 42 gal = 158.987294928 L; 1 lb = 0.45359237 kg;
    short ton 2000 lb, long ton 2240 lb; 1 Btu (IT) = 4.1868 J/(g K) x
    453.59237 g x 5/9 K = 1055.05585262 J; 1 MWh = 3.6e9 J.
    """

    @pytest.mark.parametrize(
        ("from_unit", "to_unit", "expected"),
        [
            ("GAL", "L", 3.785411784),
            ("GAL", "M3", 0.003785411784),
            ("BBL", "L", 158.987294928),
            ("BBL", "M3", 0.158987294928),
            ("L", "BBL", 0.006289810770432105),
            ("L", "GAL", 0.2641720523581484),
            ("M3", "BBL", 6.289810770432105),
            ("M3", "GAL", 264.1720523581484),
            ("LB", "KG", 0.45359237),
            ("LB", "TONNE", 0.00045359237),
            ("KG", "LB", 2.2046226218487757),
            ("TONNE", "LB", 2204.6226218487757),
            ("TONNE", "SHORT_TON", 1.1023113109243879),
            ("TONNE", "LONG_TON", 0.9842065276110606),
            ("SHORT_TON", "TONNE", 0.90718474),
            ("SHORT_TON", "LONG_TON", 0.8928571428571429),
            ("LONG_TON", "TONNE", 1.0160469088),
            ("BTU", "MWH", 2.930710701722222e-07),
            ("BTU", "KWH", 2.930710701722222e-04),
            ("MMBTU", "MWH", 0.2930710701722222),
            ("MMBTU", "KWH", 293.0710701722222),
            ("MWH", "BTU", 3412141.633127942),
            ("MWH", "MMBTU", 3.412141633127942),
            ("KWH", "BTU", 3412.141633127942),
            ("KWH", "MMBTU", 0.003412141633127942),
            ("GJ", "MWH", 0.2777777777777778),
            ("GJ", "KWH", 277.7777777777778),
        ],
    )
    def test_factor_matches_definition(self, from_unit, to_unit, expected):
        from worldenergydata.common.constants import convert_units

        assert convert_units(1.0, from_unit, to_unit) == pytest.approx(
            expected, rel=1e-12
        )

    def test_both_directions_agree(self):
        """Every pair held both ways multiplies to 1 (no four-figure rounding)."""
        from worldenergydata.common.constants import UNIT_CONVERSIONS

        for a, row in UNIT_CONVERSIONS.items():
            for b, factor in row.items():
                if a in UNIT_CONVERSIONS.get(b, {}):
                    back = UNIT_CONVERSIONS[b][a]
                    assert factor * back == pytest.approx(1.0, rel=1e-12), (a, b)

    def test_numpy_int32_value(self):
        import numpy as np

        from worldenergydata.common.constants import convert_units

        result = convert_units(np.int32(1000), "GAL", "L")
        assert result == pytest.approx(3785.411784, rel=1e-12)

    def test_nan_value_propagates(self):
        """A NaN quantity stays NaN; the factor never hides a missing value."""
        import math

        from worldenergydata.common.constants import convert_units

        assert math.isnan(convert_units(float("nan"), "LB", "KG"))


class TestConvertUnitsInputDomain:
    """Issue #2786: refuse non-numeric values and units instead of guessing."""

    @pytest.mark.parametrize(
        "value",
        [
            True,
            False,
            "np.bool_",
            None,
            "np.timedelta64",
            "np.datetime64",
            "timedelta",
            "datetime",
            "date",
            1 + 2j,
            "3",
            [1.0, 2.0],
            "bool_array",
            "timedelta_series",
            "object_series",
            "masked",
        ],
    )
    def test_bad_value_refused(self, value):
        import datetime

        import numpy as np
        import pandas as pd

        from worldenergydata.common.constants import convert_units

        built = {
            "np.bool_": np.bool_(True),
            "np.timedelta64": np.timedelta64(1, "D"),
            "np.datetime64": np.datetime64("2020-01-01"),
            "timedelta": datetime.timedelta(days=1),
            "datetime": datetime.datetime(2020, 1, 1),
            "date": datetime.date(2020, 1, 1),
            "bool_array": np.array([True, False]),
            "timedelta_series": pd.Series(pd.to_timedelta([1, 2], unit="D")),
            "object_series": pd.Series([1.0, "x"], dtype=object),
            "masked": np.ma.array([1.0, 2.0], mask=[False, True]),
        }
        if isinstance(value, str) and value in built:
            value = built[value]
        with pytest.raises((TypeError, ValueError), match="value"):
            convert_units(value, "GAL", "L")

    def test_bad_value_refused_on_same_unit(self):
        """The same-unit shortcut no longer hands back a bool or None."""
        from worldenergydata.common.constants import convert_units

        with pytest.raises(TypeError, match="value"):
            convert_units(True, "GAL", "GAL")
        with pytest.raises(TypeError, match="value"):
            convert_units(None, "GAL", "GAL")

    @pytest.mark.parametrize("arg", ["from_unit", "to_unit"])
    @pytest.mark.parametrize("bad", [None, True, 3, 1.5])
    def test_bad_unit_type_refused(self, arg, bad):
        from worldenergydata.common.constants import convert_units

        units = {"from_unit": "BTU", "to_unit": "MMBTU", arg: bad}
        with pytest.raises(TypeError, match=arg):
            convert_units(1.0, **units)

    def test_malformed_unit_text_refused(self):
        from worldenergydata.common.constants import convert_units

        with pytest.raises(ValueError):
            convert_units(1.0, "BTU", " mmbtu")

    def test_numeric_inputs_still_accepted(self):
        import numpy as np
        import pandas as pd

        from worldenergydata.common.constants import convert_units

        factor = 3.785411784
        assert convert_units(0, "GAL", "L") == 0.0
        assert convert_units(10**30, "GAL", "L") == pytest.approx(factor * 1e30)
        assert convert_units(np.float32(1.0), "GAL", "L") == pytest.approx(
            factor, rel=1e-6
        )
        assert convert_units(np.uint8(1), "GAL", "L") == pytest.approx(factor)
        arr = convert_units(np.array([1, 2], dtype=np.int32), "GAL", "L")
        np.testing.assert_allclose(arr, [factor, 2 * factor], rtol=1e-12)
        ser = convert_units(pd.Series([1.0, np.nan]), "GAL", "L")
        assert ser.iloc[0] == pytest.approx(factor) and np.isnan(ser.iloc[1])
        empty = convert_units(pd.Series([], dtype=float), "GAL", "L")
        assert len(empty) == 0
        unmasked = convert_units(np.ma.array([1.0], mask=[False]), "GAL", "L")
        assert float(unmasked[0]) == pytest.approx(factor)
        assert convert_units(np.int32(5), "GAL", "GAL") == 5
