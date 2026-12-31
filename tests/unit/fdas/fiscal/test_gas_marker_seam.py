"""Gas price-marker seam (#824); every price and volume is a synthetic input.

A deck may name a gas marker next to its oil marker. The engine then prices
gas from the caller's marker-keyed USD/Mcf series and refuses an unlabelled
or missing one. No marker value, FX rate or heating value is assumed.
"""

from dataclasses import replace
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from worldenergydata.fdas.analysis.cashflow import (
    CashflowEngine,
    CashflowError,
    generate_monthly_cashflow,
)
from worldenergydata.fdas.core.config import AssumptionsManager
from worldenergydata.fdas.fiscal import get_fiscal_terms
from worldenergydata.fdas.fiscal.schema import validate_deck
from worldenergydata.fdas.fiscal.terms import FiscalTermsValidationError

_MONTH = "2025-01"


def _zero_cost_assumptions():
    return AssumptionsManager(
        pd.DataFrame(
            {
                "DEV_SYSTEM": ["default"],
                "HOST_CAPEX_MM": [0],
                "MODU_LOADED_DAYRATE_MM": [0],
                "VARIABLE_OPEX_$/BBL": [0],
                "SURF_PER_WELL_MM": [0],
                "FIXED_OPEX_MM_PER_YEAR": [0],
            }
        )
    )


def _production():
    return pd.DataFrame(
        {"YEAR_MONTH": [_MONTH], "MONTHLY_OIL_BBL": [100], "MONTHLY_GAS_MCF": [50]}
    )


def _terms(gas_marker="gas_ttf"):
    return replace(get_fiscal_terms("norway"), gas_price_marker=gas_marker)


def _run(terms, **kwargs):
    return generate_monthly_cashflow(
        _production(),
        _zero_cost_assumptions(),
        fiscal_terms=terms,
        drilling_timeline={"drilling_monthly": {_MONTH: 0}},
        first_oil_date=datetime(2025, 1, 1),
        wti_prices={_MONTH: 60},
        oil_prices_by_marker={"brent": {_MONTH: 80}},
        **kwargs,
    )


def test_deck_gas_marker_selects_its_series():
    """Hand calculation: oil 100 bbl x 80 = 8,000; gas 50 Mcf x 9 = 450 USD.

    The gas_hh series (3 USD/Mcf) is present but not selected: the deck names
    gas_ttf. Royalty and costs are zero. Revenue = price x quantity:
    OpenStax, Principles of Economics 3e (2022), section 8.2.
    """
    frame = _run(
        _terms("gas_ttf"),
        gas_prices_by_marker={"gas_hh": {_MONTH: 3}, "gas_ttf": {_MONTH: 9}},
    )
    assert frame["oil_revenue_usd"].tolist() == [8000]
    assert frame["gas_revenue_usd"].tolist() == [450]
    assert frame["net_cashflow_usd"].tolist() == [8450]


def test_missing_series_for_deck_marker_is_refused():
    with pytest.raises(CashflowError, match="gas_ttf"):
        _run(_terms("gas_ttf"), gas_prices_by_marker={"gas_hh": {_MONTH: 3}})


def test_marked_deck_accepts_numpy_integer_gas_volume_and_price():
    production = _production().assign(
        MONTHLY_OIL_BBL=0, MONTHLY_GAS_MCF=pd.Series([np.int64(50)], dtype=object)
    )
    engine = CashflowEngine(_zero_cost_assumptions(), fiscal_terms=_terms())
    (row,) = engine.generate_monthly_cashflow(
        production,
        {"drilling_monthly": {_MONTH: 0}},
        {_MONTH: 60},
        datetime(2025, 1, 1),
        oil_prices_by_marker={"brent": {_MONTH: 80}},
        gas_prices_by_marker={"gas_ttf": {_MONTH: np.uint64(9)}},
    )
    assert row.net_cashflow_usd == 450


@pytest.mark.parametrize(
    "inputs",
    [
        pytest.param({}, id="omitted"),
        pytest.param({"gas_prices_by_marker": None}, id="null"),
        pytest.param({"gas_prices_by_marker": {}}, id="empty"),
    ],
)
@pytest.mark.parametrize("entry", ["wrapper", "engine"])
def test_marked_deck_requires_gas_prices(entry, inputs):
    deck = validate_deck(_raw_deck(price_marker="brent", gas_price_marker="gas_ttf"))
    with pytest.raises(CashflowError, match="gas_ttf"):
        if entry == "wrapper":
            _run(deck, **inputs)
        else:
            engine = CashflowEngine(_zero_cost_assumptions(), fiscal_terms=deck)
            engine.generate_monthly_cashflow(
                _production().assign(MONTHLY_OIL_BBL=0),
                {"drilling_monthly": {_MONTH: 0}},
                {_MONTH: 60},
                datetime(2025, 1, 1),
                oil_prices_by_marker={"brent": {_MONTH: 80}},
                **inputs,
            )


def test_marker_series_without_deck_gas_marker_is_refused():
    with pytest.raises(CashflowError, match="gas_price_marker"):
        _run(_terms(None), gas_prices_by_marker={"gas_hh": {_MONTH: 3}})


def test_marker_series_without_fiscal_deck_is_refused():
    engine = CashflowEngine(_zero_cost_assumptions())
    with pytest.raises(CashflowError, match="gas_price_marker"):
        engine.generate_monthly_cashflow(
            _production(),
            {"drilling_monthly": {_MONTH: 0}},
            {_MONTH: 80},
            datetime(2025, 1, 1),
            gas_prices_by_marker={"gas_hh": {_MONTH: 3}},
        )


def test_unlabelled_gas_series_under_a_deck_gas_marker_is_refused():
    """A deck that names gas_ttf cannot take a series of unknown marker."""
    with pytest.raises(CashflowError, match="gas_prices_by_marker"):
        _run(_terms("gas_ttf"), gas_prices={_MONTH: 9})


def test_both_gas_inputs_are_refused():
    with pytest.raises(CashflowError, match="either"):
        _run(
            _terms("gas_ttf"),
            gas_prices={_MONTH: 9},
            gas_prices_by_marker={"gas_ttf": {_MONTH: 9}},
        )


def test_non_mapping_marker_series_is_refused():
    with pytest.raises(CashflowError, match="gas_ttf"):
        _run(_terms("gas_ttf"), gas_prices_by_marker={"gas_ttf": [9]})


def test_unlabelled_gas_series_without_deck_marker_is_unchanged():
    """The legacy path: 50 Mcf x 4 USD/Mcf = 200 USD, as before the seam."""
    frame = _run(_terms(None), gas_prices={_MONTH: 4})
    assert frame["gas_revenue_usd"].tolist() == [200]


def test_unmarked_deck_without_gas_prices_keeps_oil_only_cashflow():
    frame = _run(validate_deck(_raw_deck(price_marker="brent")))
    assert frame["net_cashflow_usd"].tolist() == [8000]
    assert "gas_revenue_usd" not in frame
    assert "gas_production_mcf" not in frame


def test_unlabelled_gas_prices_must_be_a_mapping():
    with pytest.raises(CashflowError, match="gas_prices"):
        _run(_terms(None), gas_prices=float("nan"))


def _raw_deck(**changes):
    raw = {
        "country": "synthetic",
        "royalty": {"model": "none"},
        "source_url": "https://example.org/synthetic",
        "source_ref": "synthetic test deck",
        "revision": "1",
        "effective_date": "2025-01-01",
        "schema_version": 1,
    }
    raw.update(changes)
    return raw


@pytest.mark.parametrize("marker", ["gas_hh", "gas_ttf"])
def test_schema_accepts_a_gas_price_marker(marker):
    assert validate_deck(_raw_deck(gas_price_marker=marker)).gas_price_marker == marker


def test_schema_default_has_no_gas_marker():
    assert validate_deck(_raw_deck()).gas_price_marker is None


@pytest.mark.parametrize(
    "marker", ["wti", "brent", "jkm", "", None, 3, pd.NA, np.array(["gas_ttf"])]
)
def test_schema_refuses_a_non_gas_marker(marker):
    with pytest.raises(FiscalTermsValidationError, match="gas_price_marker"):
        validate_deck(_raw_deck(gas_price_marker=marker))


@pytest.mark.parametrize("country", ["us_gom", "norway", "uk"])
def test_shipped_decks_declare_no_gas_marker(country):
    assert get_fiscal_terms(country).gas_price_marker is None
