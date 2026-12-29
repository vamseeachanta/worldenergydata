"""A volume the adapter cannot read must raise, not vanish from a total (#2511).

``pd.to_numeric(errors="coerce")`` turned "1,234" into NaN, and every later
sum skips NaN, so the total was short by that volume without a message
(docs/audits/dropped-rows-2026-12-20.md, adapters row, probe T). A blank cell
is still unknown (NaN) and a reported zero is still zero.
"""

import contextlib
import decimal
import warnings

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
    # Before #2627 the old coercion gave a total of 5 bbl for "1,234" and
    # "n/a" (the cell became NaN), and 5 + 1 = 6 for True. Only "1,234" has
    # a known intended total, 5 + 1,234 = 1,239, and only if "," is a
    # thousands separator (audit probe T); "n/a" carries no volume at all.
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


# After-merge read of #2627 (the second reader, 23 Dec 2026): three ways a cell still
# reached the total as a wrong number.


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "missing",
    [
        [pd.NaT],
        [pd.NaT, pd.NaT],
        [np.datetime64("NaT")],
        [np.timedelta64("NaT")],
        [pd.NaT, None, "  "],
    ],
    ids=["nat", "nat-nat", "dt64-nat", "td64-nat", "nat-none-blank"],
)
def test_missing_date_marker_stays_unknown(adapter_cls, name_column, missing):
    # On main: a column of only NaT was re-inferred as datetime64 and NaT
    # came out as -2**63 = -9,223,372,036,854,775,808 bbl.
    out = _convert(adapter_cls, _frame(name_column, pd.Series(missing, dtype=object)))
    assert out["oil_bbl"].isna().all()
    assert out["oil_bbl"].dtype == np.float64


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
def test_nat_beside_a_number_stays_unknown(adapter_cls, name_column):
    out = _convert(
        adapter_cls, _frame(name_column, pd.Series([5.0, pd.NaT], dtype=object))
    )
    assert out["oil_bbl"].iloc[0] == 5.0
    assert np.isnan(out["oil_bbl"].iloc[1])
    assert out["oil_bbl"].sum() == 5.0  # NaN skipped: 5 bbl, nothing invented


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "bad",
    [
        "1.2\x00xyz",  # parser stops at NUL: was read as 1.2, total 6.2
        "5\x00",
        b"1.2\x00xyz",  # bytes: was read as 1.2, total 6.2
        np.bytes_(b"1.2\x00xyz"),  # was read as 1.2, total 6.2
        "Inf",
        "-inf",
        "infinity",
        np.inf,
        np.float32("-inf"),
        pd.Timestamp("2024-01-01"),
        np.timedelta64(5, "ns"),  # was [5.0, NaN], total 5; raises since #2627
        pd.Timedelta(5),
        1 + 2j,  # imaginary part dropped: was read as 1
    ],
    ids=[
        "nul-tail",
        "nul-end",
        "bytes-nul",
        "np-bytes-nul",
        "Inf",
        "-inf",
        "infinity",
        "np-inf",
        "f32-inf",
        "timestamp",
        "td64",
        "timedelta",
        "complex",
    ],
)
def test_partial_infinite_or_date_value_raises(adapter_cls, name_column, bad):
    frame = _frame(name_column, pd.Series([5.0, bad], dtype=object))
    with pytest.raises(ValueError, match="oil_bbl has 1 unreadable"):
        _convert(adapter_cls, frame)


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "column",
    [
        pd.Series([pd.Timedelta(5)]),  # timedelta64 column: was read as 5
        pd.Series(pd.to_datetime(["2024-01-01"])),
        pd.Series([np.inf]),  # float64 column
    ],
    ids=["td-dtype", "dt-dtype", "float-inf"],
)
def test_typed_non_volume_column_raises(adapter_cls, name_column, column):
    with pytest.raises(ValueError, match="oil_bbl"):
        _convert(adapter_cls, _frame(name_column, column))


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
def test_numpy_integer_types_keep_their_value(adapter_cls, name_column):
    oil = pd.Series(
        [np.int8(7), np.uint16(300), np.int64(2**40), np.float32(0.5)], dtype=object
    )
    out = _convert(adapter_cls, _frame(name_column, oil))
    assert out["oil_bbl"].tolist() == [7.0, 300.0, 1099511627776.0, 0.5]
    # 7 + 300 + 1,099,511,627,776 + 0.5 = 1,099,511,628,083.5
    assert out["oil_bbl"].sum() == 1099511628083.5


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
def test_all_nan_float_column_stays_unknown(adapter_cls, name_column):
    out = _convert(adapter_cls, _frame(name_column, pd.Series([np.nan, np.nan])))
    assert out["oil_bbl"].isna().all()


# First read of #2632 (the second reader, 23 Dec 2026): three more false passes.


@contextlib.contextmanager
def _inf_as_na():
    """pandas 2.x option (deprecated, still supported) that makes isna(inf) true."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        with pd.option_context("mode.use_inf_as_na", True):
            yield


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "bad",
    [
        np.array(True),  # was read as 1: 5 + 1 = 6
        np.array(np.timedelta64(5, "ns")),  # was read as 5: 5 + 5 = 10
        np.array(5.0),  # an array is not a volume, even a numeric one
        [None],  # isna([None]) is truthy: the cell vanished, total 5
        [5.0],
        complex(5, np.nan),  # complex and missing: the mask cancelled refusal
        complex(np.nan, 1),
        np.complex64(complex(np.nan, 0)),
    ],
    ids=[
        "arr-bool",
        "arr-td64",
        "arr-float",
        "list-none",
        "list-float",
        "complex-nan-imag",
        "complex-nan-real",
        "np-complex-nan",
    ],
)
def test_array_or_complex_cell_raises(adapter_cls, name_column, bad):
    frame = _frame(name_column, pd.Series([5.0, bad], dtype=object))
    with pytest.raises(ValueError, match="oil_bbl has 1 unreadable"):
        _convert(adapter_cls, frame)


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "column",
    [
        pd.Series([5.0, np.inf], dtype=object),
        pd.Series([5.0, np.float32("-inf")], dtype=object),
        pd.Series([5.0, np.inf]),  # float64 column
        pd.Series([np.inf]),
        pd.Series([5.0, decimal.Decimal("-Infinity")], dtype=object),
    ],
    ids=["obj-inf", "obj-f32-inf", "float-inf", "only-inf", "decimal-inf"],
)
def test_infinity_raises_when_pandas_counts_it_as_missing(
    adapter_cls, name_column, column
):
    # With mode.use_inf_as_na a mixed float cell (obj-inf, obj-f32-inf, float-inf)
    # was masked as missing: total 5, not an error. The lone infinity became NaN
    # and summed to 0; Decimal infinity already raised.
    with _inf_as_na():
        with pytest.raises(ValueError, match="oil_bbl has 1 unreadable"):
            _convert(adapter_cls, _frame(name_column, column))


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
def test_real_missing_markers_still_unknown_with_inf_as_na(adapter_cls, name_column):
    oil = pd.Series([5.0, np.nan, pd.NaT, None, np.float32("nan"), "  "], dtype=object)
    with _inf_as_na():
        out = _convert(adapter_cls, _frame(name_column, oil))
    assert out["oil_bbl"].iloc[0] == 5.0
    assert out["oil_bbl"].iloc[1:].isna().all()
    assert out["oil_bbl"].sum() == 5.0


def _record(value, dtype):
    """A one-field NumPy structured record (np.void), as indexing a record array gives."""
    return np.array([(value,)], dtype=[("x", dtype)])[0]


@pytest.mark.parametrize("adapter_cls, name_column", CASES, ids=IDS)
@pytest.mark.parametrize(
    "bad",
    [
        _record(True, "?"),  # was read as 1: 5 + 1 = 6
        _record(np.timedelta64(5, "ns"), "m8[ns]"),  # was read as 5: 5 + 5 = 10
        _record(np.timedelta64("NaT"), "m8[ns]"),  # was read as -2**63
        _record(1 + 2j, "c16"),  # imaginary part dropped: 5 + 1 = 6
        _record(5.0, "f8"),  # a record is not a volume, even a numeric one
        np.array([(1.0, 2.0)], dtype=[("a", "f8"), ("b", "f8")])[0],
    ],
    ids=["rec-bool", "rec-td64", "rec-nat", "rec-complex", "rec-float", "rec-2field"],
)
def test_numpy_record_cell_raises(adapter_cls, name_column, bad):
    # pandas counts np.void as a scalar, so the array check did not catch it.
    frame = _frame(name_column, pd.Series([5.0, bad], dtype=object))
    with pytest.raises(ValueError, match="oil_bbl has 1 unreadable"):
        _convert(adapter_cls, frame)
