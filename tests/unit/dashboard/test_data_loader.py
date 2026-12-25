"""
Tests for dashboard data loading functions.

TDD: Tests written BEFORE implementation.
Covers:
  - BSEE production data loading
  - BSEE platform/well location data loading
  - FieldEcon incident data loading
  - Sample/fallback data generation when real data absent
"""

import pandas as pd
import pytest

# ---------------------------------------------------------------------------
# Production data loader tests
# ---------------------------------------------------------------------------


class TestLoadProductionData:
    """Tests for load_production_data()."""

    def test_load_production_data_returns_dataframe(self):
        """load_production_data() must return a pandas DataFrame."""
        from worldenergydata.dashboard.data_loader import load_production_data

        df = load_production_data()
        assert isinstance(df, pd.DataFrame)

    def test_load_production_data_has_required_columns(self):
        """Production DataFrame must include oil, gas, water, date, and label columns."""
        from worldenergydata.dashboard.data_loader import load_production_data

        df = load_production_data()
        required = {"PRODUCTION_DATE", "OIL_BBL", "GAS_MCF", "WATER_BBL", "FIELD_NAME"}
        assert required.issubset(
            set(df.columns)
        ), f"Missing columns: {required - set(df.columns)}"

    def test_load_production_data_not_empty(self):
        """Production DataFrame must have at least one row."""
        from worldenergydata.dashboard.data_loader import load_production_data

        df = load_production_data()
        assert len(df) > 0

    def test_load_production_data_numeric_volumes(self):
        """Oil, gas, water columns must be numeric."""
        from worldenergydata.dashboard.data_loader import load_production_data

        df = load_production_data()
        for col in ("OIL_BBL", "GAS_MCF", "WATER_BBL"):
            assert pd.api.types.is_numeric_dtype(
                df[col]
            ), f"Column {col} is not numeric"

    def test_load_production_data_date_parseable(self):
        """PRODUCTION_DATE column must be parseable as datetime."""
        from worldenergydata.dashboard.data_loader import load_production_data

        df = load_production_data()
        parsed = pd.to_datetime(df["PRODUCTION_DATE"], errors="coerce")
        assert parsed.notna().all(), "Some PRODUCTION_DATE values could not be parsed"

    def test_load_production_data_accepts_data_dir_override(self, tmp_path):
        """Function must accept an optional data_dir path argument."""
        from worldenergydata.dashboard.data_loader import load_production_data

        # Empty directory + explicit opt-in (conftest) -> labelled sample data
        df = load_production_data(data_dir=tmp_path)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
        assert df.attrs["data_kind"] == "synthetic"


# ---------------------------------------------------------------------------
# Platform / well location data tests
# ---------------------------------------------------------------------------


class TestLoadPlatformData:
    """Tests for load_platform_data()."""

    def test_load_platform_data_returns_dataframe(self):
        """load_platform_data() must return a pandas DataFrame."""
        from worldenergydata.dashboard.data_loader import load_platform_data

        df = load_platform_data()
        assert isinstance(df, pd.DataFrame)

    def test_load_platform_data_has_coordinate_columns(self):
        """Platform DataFrame must include latitude and longitude columns."""
        from worldenergydata.dashboard.data_loader import load_platform_data

        df = load_platform_data()
        assert "LATITUDE" in df.columns, "Missing LATITUDE column"
        assert "LONGITUDE" in df.columns, "Missing LONGITUDE column"

    def test_load_platform_data_has_status_column(self):
        """Platform DataFrame must include a status or well-status column."""
        from worldenergydata.dashboard.data_loader import load_platform_data

        df = load_platform_data()
        assert "WELL_STATUS" in df.columns, "Missing WELL_STATUS column"

    def test_load_platform_data_coordinates_in_gom_bounds(self):
        """All coordinates must fall within Gulf of Mexico bounding box."""
        from worldenergydata.dashboard.data_loader import load_platform_data

        df = load_platform_data()
        df_clean = df.dropna(subset=["LATITUDE", "LONGITUDE"])
        assert (
            df_clean["LATITUDE"].between(17.0, 31.0)
        ).all(), "Latitude out of GOM bounds"
        assert (
            df_clean["LONGITUDE"].between(-98.0, -80.0)
        ).all(), "Longitude out of GOM bounds"

    def test_load_platform_data_not_empty(self):
        """Platform DataFrame must have at least one row."""
        from worldenergydata.dashboard.data_loader import load_platform_data

        df = load_platform_data()
        assert len(df) > 0


# ---------------------------------------------------------------------------
# FieldEcon incident data tests
# ---------------------------------------------------------------------------


class TestLoadIncidentData:
    """Tests for load_incident_data()."""

    def test_load_incident_data_returns_dataframe(self):
        """load_incident_data() must return a pandas DataFrame."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        df = load_incident_data()
        assert isinstance(df, pd.DataFrame)

    def test_load_incident_data_has_required_columns(self):
        """Incident DataFrame must include type, severity, year, and area columns."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        df = load_incident_data()
        required = {"INCIDENT_TYPE", "SEVERITY", "INCIDENT_YEAR", "AREA_NAME"}
        assert required.issubset(
            set(df.columns)
        ), f"Missing columns: {required - set(df.columns)}"

    def test_load_incident_data_severity_values_valid(self):
        """SEVERITY column must only contain recognised severity levels."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        VALID_SEVERITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
        df = load_incident_data()
        bad = set(df["SEVERITY"].dropna().unique()) - VALID_SEVERITIES
        assert not bad, f"Unexpected severity values: {bad}"

    def test_load_incident_data_year_is_integer_like(self):
        """INCIDENT_YEAR column must be integer or castable to integer."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        df = load_incident_data()
        years = pd.to_numeric(df["INCIDENT_YEAR"], errors="coerce")
        assert years.notna().all(), "Some INCIDENT_YEAR values are not numeric"
        assert (years >= 1990).all(), "Incident years should be >= 1990"

    def test_load_incident_data_not_empty(self):
        """Incident DataFrame must have at least one row."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        df = load_incident_data()
        assert len(df) > 0

    def test_load_incident_data_accepts_data_dir_override(self, tmp_path):
        """Function must accept an optional data_dir argument."""
        from worldenergydata.dashboard.data_loader import load_incident_data

        df = load_incident_data(data_dir=tmp_path)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0


# ---------------------------------------------------------------------------
# Sample data generator tests
# ---------------------------------------------------------------------------


class TestNoSilentSyntheticFallback:
    """Default raises; synthetic only on explicit opt-in, then labelled."""

    @pytest.mark.parametrize(
        "loader", ["load_production_data", "load_platform_data", "load_incident_data"]
    )
    def test_missing_file_raises_by_default(self, loader, tmp_path, monkeypatch):
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        monkeypatch.delenv(data_loader.SYNTHETIC_ENV_VAR, raising=False)
        with pytest.raises(DataSourceNotConfiguredError) as excinfo:
            getattr(data_loader, loader)(data_dir=tmp_path)
        message = str(excinfo.value)
        assert str(tmp_path) in message
        assert "allow_synthetic=True" in message
        assert data_loader.SYNTHETIC_ENV_VAR in message

    def test_unreadable_file_raises_by_default(self, tmp_path, monkeypatch):
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        monkeypatch.delenv(data_loader.SYNTHETIC_ENV_VAR, raising=False)
        path = tmp_path / "modules" / "fieldecon" / "incidents.csv"
        path.parent.mkdir(parents=True)
        path.write_text("NO_DATE_COLUMN\n1\n", encoding="utf-8")
        with pytest.raises(DataSourceNotConfiguredError, match="failed to read"):
            data_loader.load_incident_data(data_dir=tmp_path)

    def test_explicit_argument_overrides_setting(self, tmp_path):
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        # The autouse fixture sets the env opt-in; allow_synthetic=False wins.
        with pytest.raises(DataSourceNotConfiguredError):
            data_loader.load_platform_data(data_dir=tmp_path, allow_synthetic=False)

    def test_opt_in_argument_returns_labelled_sample(self, tmp_path, monkeypatch):
        from worldenergydata.dashboard import data_loader

        monkeypatch.delenv(data_loader.SYNTHETIC_ENV_VAR, raising=False)
        df = data_loader.load_production_data(data_dir=tmp_path, allow_synthetic=True)
        assert df.attrs["data_kind"] == "synthetic"
        assert (df["DATA_KIND"] == "synthetic").all()

    def test_real_file_is_labelled_observed(self, tmp_path, monkeypatch):
        from worldenergydata.dashboard import data_loader

        monkeypatch.delenv(data_loader.SYNTHETIC_ENV_VAR, raising=False)
        path = tmp_path / "modules" / "fieldecon" / "incidents.csv"
        path.parent.mkdir(parents=True)
        path.write_text(
            "INCIDENT_DATE,INCIDENT_TYPE,SEVERITY,AREA_NAME\n"
            "2021-05-01,Near Miss,high,Green Canyon\n",
            encoding="utf-8",
        )
        df = data_loader.load_incident_data(data_dir=tmp_path)
        assert df.attrs["data_kind"] == "observed"
        assert "DATA_KIND" not in df.columns
        assert df["SEVERITY"].tolist() == ["HIGH"]


class TestObservedTables:
    """Real files: right folder, right columns, and no half-empty well table."""

    WELLS = (
        "API_WELL_NUMBER,WELL_NAME,COMPANY_NAME,BOTM_FLD_NAME_CD,"
        "SURF_LATITUDE,SURF_LONGITUDE,BOREHOLE_STAT_CD\n"
    )

    @staticmethod
    def _write(root, relative, text):
        path = root / "modules" / "bsee" / "current" / relative
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")

    def test_default_root_is_the_resolved_data_folder(self, tmp_path, monkeypatch):
        from worldenergydata.common import data_resolver
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        monkeypatch.setenv("WED_DATA_ROOT", str(tmp_path))
        data_resolver._clear_cache()
        try:
            with pytest.raises(DataSourceNotConfiguredError) as excinfo:
                data_loader.load_platform_data(allow_synthetic=False)
        finally:
            monkeypatch.undo()
            data_resolver._clear_cache()
        assert str(tmp_path) in str(excinfo.value)

    def test_bsee_columns_map_to_dashboard_names(self, tmp_path):
        from worldenergydata.dashboard import data_loader

        self._write(
            tmp_path,
            "wells/well_data.csv",
            self.WELLS + "608174000100,001,Operator A,MC778,28.1,-88.5,PA\n",
        )
        df = data_loader.load_platform_data(data_dir=tmp_path, allow_synthetic=False)
        row = df.iloc[0]
        assert (row["LATITUDE"], row["LONGITUDE"]) == (28.1, -88.5)
        assert row["OPERATOR_NAME"] == "Operator A"
        assert row["FIELD_NAME"] == "MC778"
        assert row["WELL_STATUS"] == "PA"

    def test_wells_without_numbers_are_refused(self, tmp_path):
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        rows = "608174000100,001,A,MC778,28.1,-88.5,PA\n,,,,,-88.6,PA\n"
        self._write(tmp_path, "wells/well_data.csv", self.WELLS + rows)
        with pytest.raises(DataSourceNotConfiguredError, match="1 of 2 rows"):
            data_loader.load_platform_data(data_dir=tmp_path, allow_synthetic=False)

    def test_production_without_volumes_is_refused(self, tmp_path):
        from worldenergydata.common.exceptions import DataSourceNotConfiguredError
        from worldenergydata.dashboard import data_loader

        self._write(
            tmp_path,
            "production/production.csv",
            "API_WELL_NUMBER,PRODUCTION_DATE\n608174000100,2/28/1987\n",
        )
        with pytest.raises(DataSourceNotConfiguredError, match="OIL_BBL"):
            data_loader.load_production_data(data_dir=tmp_path, allow_synthetic=False)


class TestSampleDataGenerators:
    """Tests for the internal sample/fallback data generators."""

    def test_sample_production_schema(self):
        """Sample production data must match the expected schema."""
        from worldenergydata.dashboard.data_loader import _sample_production_data

        df = _sample_production_data()
        assert isinstance(df, pd.DataFrame)
        assert "FIELD_NAME" in df.columns
        assert "OIL_BBL" in df.columns

    def test_sample_platform_schema(self):
        """Sample platform data must match the expected schema."""
        from worldenergydata.dashboard.data_loader import _sample_platform_data

        df = _sample_platform_data()
        assert isinstance(df, pd.DataFrame)
        assert "LATITUDE" in df.columns
        assert "LONGITUDE" in df.columns

    def test_sample_incident_schema(self):
        """Sample incident data must match the expected schema."""
        from worldenergydata.dashboard.data_loader import _sample_incident_data

        df = _sample_incident_data()
        assert isinstance(df, pd.DataFrame)
        assert "INCIDENT_TYPE" in df.columns
        assert "SEVERITY" in df.columns


def test_platform_columns_from_borehole_file_keep_gulf_rows_and_label_lease():
    import pandas as pd

    from worldenergydata.dashboard.data_loader import _normalise_platform_columns

    frame = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["1", "2"],
            "SURF_LATITUDE": [28.0, 60.0],
            "SURF_LONGITUDE": [-90.0, -150.0],
            "REGION_CODE": ["G", "Y"],
            "BOTM_LEASE_NUMBER": [" G1234", "Y0001"],
        }
    )
    out = _normalise_platform_columns(frame)
    assert out["API_WELL_NUMBER"].tolist() == ["1"]
    assert out["FIELD_NAME"].tolist() == ["Lease G1234"]
