"""SODIR processors convert Sm3 with the shared factors (issue #2502).

The same volume read through a SODIR processor and through
``common.units.convert`` must give the same barrels and Bcf. The processors
used 6.29 bbl/Sm3 and 35.3 Bcf per billion Sm3; the shared factors are
6.2898 and 35.3147.
"""

import datetime as dt
import math

import numpy as np
import pytest

from worldenergydata.common.units import GasUnits, OilUnits, convert
from worldenergydata.sodir.processors.discovery_processor import DiscoveryProcessor
from worldenergydata.sodir.processors.field_processor import FieldProcessor

PROCESSORS = [FieldProcessor, DiscoveryProcessor]


@pytest.mark.parametrize("cls", PROCESSORS)
def test_factors_are_the_shared_constants(cls):
    assert cls.SM3_TO_BARRELS == OilUnits.SM3_TO_BBL
    # 1 billion Sm3 = 35.3147 billion scf = 35.3147 Bcf.
    assert cls.BILLION_SM3_TO_BCF == GasUnits.SM3_TO_SCF


@pytest.mark.parametrize("cls", PROCESSORS)
@pytest.mark.parametrize("msm3", [500.0, 0.1 * 3, 1e-9, 12_345.678, np.int32(10)])
def test_oil_matches_common_convert(cls, msm3):
    expected = round(convert(float(msm3), "sm3", "bbl"), 2)
    assert cls()._convert_to_mmbbl(msm3) == expected


@pytest.mark.parametrize("cls", PROCESSORS)
@pytest.mark.parametrize("bsm3", [0.1, 0.1 * 3, 100.0, np.int64(2)])
def test_gas_matches_common_convert(cls, bsm3):
    # billion Sm3 -> billion scf uses the Sm3 -> scf factor unchanged.
    expected = round(convert(float(bsm3), "sm3_gas", "scf"), 2)
    assert cls()._convert_to_bcf(bsm3) == expected


def test_hand_worked_values():
    fp = FieldProcessor()
    assert fp._convert_to_mmbbl(500.0) == 3144.9  # 500 x 6.2898 = 3144.90
    assert fp._convert_to_mmbbl(400.0) == 2515.92  # 400 x 6.2898
    assert fp._convert_to_bcf(0.1) == 3.53  # 0.1 x 35.3147 = 3.53147
    assert fp._convert_to_bcf(100.0) == 3531.47


@pytest.mark.parametrize("cls", PROCESSORS)
@pytest.mark.parametrize(
    "bad",
    [
        True,
        False,
        np.bool_(True),
        float("nan"),
        np.float32("nan"),
        math.inf,
        -math.inf,
        "nan",
        "inf",
        "1e999",
        1 + 0j,
        np.complex128(2 + 0j),
        np.ma.masked,
        dt.datetime(2020, 1, 1),
        dt.timedelta(days=1),
        "12 Sm3",
        "",
        None,
    ],
)
def test_refused_inputs_give_none(cls, bad):
    proc = cls()
    assert proc._convert_to_mmbbl(bad) is None
    assert proc._convert_to_bcf(bad) is None


@pytest.mark.parametrize("cls", PROCESSORS)
def test_numeric_text_and_zero_still_accepted(cls):
    proc = cls()
    assert proc._convert_to_mmbbl("50.0") == 314.49  # 50 x 6.2898
    assert proc._convert_to_mmbbl(0) == 0
    assert proc._convert_to_bcf(np.float32(0)) == 0


@pytest.mark.parametrize("cls", PROCESSORS)
def test_product_overflow_gives_none(cls):
    # 1e308 is finite, but 1e308 x 6.2898 and 1e308 x 35.3147 are not.
    proc = cls()
    assert proc._convert_to_mmbbl(1e308) is None
    assert proc._convert_to_bcf(1e308) is None
