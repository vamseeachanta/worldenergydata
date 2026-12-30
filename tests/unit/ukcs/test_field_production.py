"""Tests for UKCS monthly/annual field production loader."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.ukcs.production.field_production import (
    MMSCF_TO_MCF,
    TONNES_TO_BBL,
    UKCSFieldProductionLoader,
)

MOCK_CSV_DATA = {
    "FieldName": ["FORTIES", "FORTIES", "BUZZARD", "MARINER", "MARINER"],
    "Year": [2022, 2022, 2022, 2022, 2022],
    "Month": [1, 2, 1, 1, 2],
    "OilProduction (Thousand Tonnes)": [450.3, 430.0, 780.1, 120.5, 110.2],
    "GasProduction (MMscf)": [12.5, 11.0, 8.9, 5.2, 4.8],
    "WaterProduction (Thousand Tonnes)": [310.2, 295.7, 210.5, 55.3, 50.1],
}


def make_mock_df():
    return pd.DataFrame(MOCK_CSV_DATA)


class TestUnitConversionConstants:
    def test_tonnes_to_bbl_approx_7_33(self):
        assert abs(TONNES_TO_BBL - 7.33) < 0.1

    def test_mmscf_to_mcf_is_1000(self):
        assert MMSCF_TO_MCF == 1000.0


class TestUKCSFieldProductionLoaderLoad:
    @pytest.fixture
    def loader(self):
        return UKCSFieldProductionLoader()

    def test_load_returns_dataframe(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        assert isinstance(result, pd.DataFrame)

    def test_load_converts_oil_to_bbl(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        # 450.3 thousand tonnes * 1000 * TONNES_TO_BBL
        expected_bbl = 450.3 * 1000 * TONNES_TO_BBL
        forties_jan = result[(result["field"] == "FORTIES") & (result["month"] == 1)]
        assert len(forties_jan) == 1
        assert forties_jan.iloc[0]["oil_bbl"] == pytest.approx(expected_bbl, rel=1e-3)

    def test_load_converts_gas_to_mcf(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        expected_mcf = 12.5 * MMSCF_TO_MCF
        forties_jan = result[(result["field"] == "FORTIES") & (result["month"] == 1)]
        assert forties_jan.iloc[0]["gas_mcf"] == pytest.approx(expected_mcf, rel=1e-3)

    def test_load_converts_water_to_bbl(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        expected_bbl = 310.2 * 1000 * 6.2898  # 1 tonne is about 1 m3
        forties_jan = result[(result["field"] == "FORTIES") & (result["month"] == 1)]
        assert forties_jan.iloc[0]["water_bbl"] == pytest.approx(expected_bbl, rel=1e-3)

    def test_load_output_has_required_columns(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        required = {"field", "year", "month", "oil_bbl", "gas_mcf", "water_bbl"}
        assert required.issubset(set(result.columns))

    def test_load_normalises_field_names_to_upper(self, loader):
        raw = make_mock_df()
        raw["FieldName"] = raw["FieldName"].str.title()
        result = loader.load(raw)
        assert result["field"].str.isupper().all()

    def test_load_empty_dataframe_returns_empty(self, loader):
        empty = pd.DataFrame(
            columns=[
                "FieldName",
                "Year",
                "Month",
                "OilProduction (Thousand Tonnes)",
                "GasProduction (MMscf)",
                "WaterProduction (Thousand Tonnes)",
            ]
        )
        result = loader.load(empty)
        assert result.empty

    def test_load_preserves_all_rows(self, loader):
        raw = make_mock_df()
        result = loader.load(raw)
        assert len(result) == len(raw)

    def test_load_accepts_current_pprs_schema_columns(self, loader):
        raw = pd.DataFrame(
            [
                {
                    "FIELDNAME": "Forties",
                    "PERIODYR": 2026,
                    "PERIODMNTH": 1,
                    "OILPRODMAS": 450.3,
                    "AGASPROKSM": 12.5,
                    "DGASPROKSM": 1.5,
                    "WATPRODVOL": 310.2,
                }
            ]
        )

        result = loader.load(raw)

        assert result.loc[0, "field"] == "FORTIES"
        assert result.loc[0, "year"] == 2026
        assert result.loc[0, "month"] == 1
        assert result.loc[0, "oil_bbl"] == pytest.approx(450.3 * TONNES_TO_BBL)
        assert result.loc[0, "gas_mcf"] == pytest.approx((12.5 + 1.5) * 35.3147)
        assert result.loc[0, "water_bbl"] == pytest.approx(310.2 * 6.2898)


class TestUKCSFieldProductionLoaderFilter:
    @pytest.fixture
    def loader(self):
        return UKCSFieldProductionLoader()

    def test_filter_by_field(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        result = loader.filter_field(df, "FORTIES")
        assert all(result["field"] == "FORTIES")
        assert len(result) == 2

    def test_filter_by_field_case_insensitive(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        result = loader.filter_field(df, "forties")
        assert len(result) == 2

    def test_filter_by_year(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        result = loader.filter_year(df, 2022)
        assert len(result) == 5

    def test_filter_missing_field_returns_empty(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        result = loader.filter_field(df, "ELGIN_FRANKLIN")
        assert result.empty


class TestUKCSFieldProductionLoaderAnnual:
    @pytest.fixture
    def loader(self):
        return UKCSFieldProductionLoader()

    def test_annual_aggregate_sums_oil(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        annual = loader.annual_aggregate(df)
        forties_2022 = annual[(annual["field"] == "FORTIES") & (annual["year"] == 2022)]
        assert len(forties_2022) == 1
        expected = (450.3 + 430.0) * 1000 * TONNES_TO_BBL
        assert forties_2022.iloc[0]["oil_bbl"] == pytest.approx(expected, rel=1e-3)

    def test_annual_aggregate_has_year_column(self, loader):
        raw = make_mock_df()
        df = loader.load(raw)
        annual = loader.annual_aggregate(df)
        assert "year" in annual.columns
        assert "field" in annual.columns

    def test_sum_reporting_units(self, loader):
        raw = pd.DataFrame(
            {
                "FIELDNAME": ["Example", "EXAMPLE", "Example"],
                "UNITNAME": [" North ", "South", "North"],
                "PERIODYR": np.int32(2026),
                "PERIODMNTH": ["01", np.int32(1), 12],
                "OILPRODMAS": [1, 2, 0],
                "GCONDVOL": [1, np.nan, 2],
            },
            index=[2, 4, 7],
        )
        monthly = loader.load(raw)
        annual = loader.annual_aggregate(monthly)
        assert monthly["unit"].tolist() == ["NORTH", "SOUTH", "NORTH"]
        assert "unit" in loader.load(raw.iloc[:0])
        assert "unit" not in annual
        assert annual["field"].tolist() == ["EXAMPLE"]
        assert annual.loc[0, "oil_bbl"] == pytest.approx(21.99)
        assert pd.isna(annual.loc[0, "condensate_bbl"])
        assert pd.isna(annual.loc[0, "gas_mcf"])

    def test_repeated_unit_after_normalization(self, loader):
        monthly = pd.DataFrame(
            {
                "field": ["EXAMPLE", " Example "],
                "unit": ["North", " NORTH "],
                "year": [2026, "2026"],
                "month": ["01", 1],
                "oil_bbl": [1, 2],
            }
        )
        with pytest.raises(ValueError, match="duplicate UKCS.*unit"):
            loader.annual_aggregate(monthly)

    @pytest.mark.parametrize(
        "bad",
        [
            True,
            np.bool_(True),
            np.ma.masked,
            np.nan,
            None,
            1j,
            np.int32(3),
            np.timedelta64(1, "D"),
            np.datetime64("2026-01-01"),
            "   ",
        ],
    )
    def test_invalid_reporting_unit(self, loader, bad):
        raw = make_mock_df().iloc[:1].assign(UNITNAME=[bad])
        with pytest.raises(ValueError, match="UNITNAME"):
            loader.load(raw)
        monthly = pd.DataFrame(
            {"field": ["F"], "unit": [bad], "year": [2026], "month": [1]}
        )
        with pytest.raises(ValueError, match="unit"):
            loader.annual_aggregate(monthly)

    @pytest.mark.parametrize(
        "key,bad",
        [("year", True), ("month", 0), ("month", 13), ("month", 1.5), ("field", "  ")],
    )
    def test_invalid_unit_record_key(self, loader, key, bad):
        monthly = pd.DataFrame(
            {"field": ["F"], "unit": ["A"], "year": [2026], "month": [1]}
        )
        monthly[key] = bad
        with pytest.raises(ValueError, match=key):
            loader.annual_aggregate(monthly)

    def test_unit_measurement_cannot_be_boolean(self, loader):
        raw = make_mock_df().iloc[:1].assign(UNITNAME="A", GCONDVOL=True)
        with pytest.raises(ValueError, match="GCONDVOL"):
            loader.load(raw)
        monthly = loader.load(raw.assign(GCONDVOL=1))
        with pytest.raises(ValueError, match="oil_bbl"):
            loader.annual_aggregate(monthly.assign(oil_bbl=True))
