"""A volume the adapter cannot read must raise, not vanish from a total (#2511).

``pd.to_numeric(errors="coerce")`` turned "1,234" into NaN, and every later
sum skips NaN, so the total was short by that volume without a message
(docs/audits/dropped-rows-2026-12-20.md, adapters row, probe T). A blank cell
is still unknown (NaN) and a reported zero is still zero.
"""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.production.unified.adapters.brazil_anp_adapter import (
    BrazilAnpAdapter,
)
from worldenergydata.production.unified.adapters.canada_adapter import CanadaAdapter
from worldenergydata.production.unified.adapters.spain_cores_adapter import (
    SpainCoresAdapter,
)
from worldenergydata.production.unified.adapters.ukcs_adapter import UkcsAdapter

CASES = [
    (UkcsAdapter, "field"),
    (BrazilAnpAdapter, "field_name"),
    (CanadaAdapter, "field_name"),
    (SpainCoresAdapter, "field_name"),
]
IDS = ["ukcs", "brazil", "canada", "spain"]


def _frame(name_column, oil):
    n = len(oil)
    return pd.DataFrame(
        {
            name_column: ["F"] * n,
            "year": [2024] * n,
            "month": list(range(1, n + 1)),
            "oil_bbl": oil,
            "gas_mcf": [1.0] * n,
            "water_bbl": [0.0] * n,
            "condensate_bbl": [0.0] * n,
        }
    )


def _convert(adapter_cls, frame):
    adapter = adapter_cls.__new__(adapter_cls)  # no default loader needed
    return adapter._loader_to_standard_columns(frame)


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize("bad", ["1,234", "n/a", True])
def test_unreadable_volume_raises(adapter_cls, name_column, bad):
    frame = _frame(name_column, pd.Series([5.0, bad], dtype=object))
    # Before the fix: oil_bbl == [5.0, NaN], total 5 instead of 1,239.
    with pytest.raises(ValueError, match="oil_bbl"):
        _convert(adapter_cls, frame)


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
def test_blank_stays_unknown_and_numbers_keep_their_value(adapter_cls, name_column):
    oil = pd.Series([np.int32(7), "1234.5", 0, None, np.nan, pd.NA, "  "], dtype=object)
    out = _convert(adapter_cls, _frame(name_column, oil))
    assert out["oil_bbl"].tolist()[:3] == [7.0, 1234.5, 0.0]
    assert out["oil_bbl"].iloc[3:].isna().all()
    assert out["oil_bbl"].dtype == np.float64
    assert out["oil_bbl"].sum() == pytest.approx(1241.5)


@pytest.mark.parametrize("adapter_cls", [CanadaAdapter, SpainCoresAdapter])
def test_fully_missing_volume_column_is_unknown(adapter_cls):
    frame = _frame("field_name", [1.0, 2.0]).drop(columns=["water_bbl"])
    out = _convert(adapter_cls, frame)
    assert out["water_bbl"].isna().all()
    assert out["oil_bbl"].tolist() == [1.0, 2.0]
