"""A blank or missing field name must not become a field called "nan" (#2511).

``astype(str)`` turned a missing name into the text "nan" ("Nan" in the UKCS
adapter, which title-cases), so the row showed up as a field of its own in
``available_fields`` and in per-field totals.
"""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.production.unified import UnifiedProductionClient
from worldenergydata.production.unified.adapters.brazil_anp_adapter import (
    BrazilAnpAdapter,
)
from worldenergydata.production.unified.adapters.canada_adapter import CanadaAdapter
from worldenergydata.production.unified.adapters.spain_cores_adapter import (
    SpainCoresAdapter,
)
from worldenergydata.production.unified.adapters.ukcs_adapter import UkcsAdapter
from worldenergydata.production.unified.query import ProductionQuery


class _Loader:
    def __init__(self, name_column):
        self.name_column = name_column

    def load_all_production(self):
        return pd.DataFrame(
            {
                self.name_column: ["  forties ", np.nan, "", None],
                "year": [2024, 2024, 2024, 2024],
                "month": [1, 1, 1, 1],
                "oil_bbl": [100.0, 10.0, 20.0, 30.0],
                "gas_mcf": [1.0, 1.0, 1.0, 1.0],
                "water_bbl": [0.0, 0.0, 0.0, 0.0],
                "condensate_bbl": [0.0, 0.0, 0.0, 0.0],
            }
        )


CASES = [
    (UkcsAdapter, "field", "Forties"),
    (BrazilAnpAdapter, "field_name", "forties"),
    (CanadaAdapter, "field_name", "forties"),
    (SpainCoresAdapter, "field_name", "forties"),
]


@pytest.mark.parametrize("adapter_cls, column, named", CASES)
def test_missing_field_name_is_not_a_field(adapter_cls, column, named, caplog):
    adapter = adapter_cls(loader=_Loader(column))

    rows = adapter._loader_to_standard_columns(adapter.loader.load_all_production())

    # Every row is kept, so the total is unchanged: 100 + 10 + 20 + 30.
    assert len(rows) == 4
    assert rows["oil_bbl"].sum() == pytest.approx(160.0)
    # Before the fix: ["Forties", "Nan", "", "None"] (UKCS) or
    # ["forties", "nan", "", "None"]; three of four rows under invented names.
    assert rows["field_name"].tolist() == [named, None, None, None]
    assert "3 production rows have no field name" in caplog.text


@pytest.mark.parametrize("adapter_cls, column, named", CASES)
def test_available_fields_lists_only_named_fields(adapter_cls, column, named):
    adapter = adapter_cls(loader=_Loader(column))

    assert adapter.available_fields() == [named]


def test_field_filter_skips_unnamed_rows():
    adapter = UkcsAdapter(loader=_Loader("field"))

    nan_query = ProductionQuery(regions=[adapter.region], fields=["nan"])
    named_query = ProductionQuery(regions=[adapter.region], fields=["forties"])

    assert adapter._filter_by_fields(
        adapter._loader_to_standard_columns(adapter.loader.load_all_production()),
        nan_query.fields,
    ).empty
    named = adapter._filter_by_fields(
        adapter._loader_to_standard_columns(adapter.loader.load_all_production()),
        named_query.fields,
    )
    assert named["oil_bbl"].sum() == pytest.approx(100.0)


@pytest.mark.parametrize("adapter_cls, column, named", CASES)
def test_unnamed_rows_are_excluded_from_duplicate_warning(adapter_cls, column, named):
    client = UnifiedProductionClient()
    client._router.get_adapter(adapter_cls.region).loader = _Loader(column)
    result = client.query(ProductionQuery(regions=[adapter_cls.region]))

    assert result.data["oil_bbl"].sum() == 160.0
    assert result.summary["field_name"].tolist() == [named]
    assert result.summary["cumulative_oil_bbl"].tolist() == [100.0]
    assert [
        (issue["kind"], issue["rows"], issue["oil_bbl"]) for issue in result.row_issues
    ] == [("missing_key", 3, 60.0)]
