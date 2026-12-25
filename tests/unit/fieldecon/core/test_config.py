"""Tests for FieldEcon configuration management module."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.common.exceptions import ConfigError
from worldenergydata.fieldecon.core.config import (
    DEFAULT_ASSUMPTIONS,
    AssumptionsManager,
    ConfigurationError,
    PriceDeckManager,
    classify_dev_system_by_depth,
    load_configuration,
    normalize_dev_system,
)

# ---------------------------------------------------------------------------
# ConfigurationError
# ---------------------------------------------------------------------------


class TestConfigurationError:
    def test_inherits_from_config_error(self):
        err = ConfigurationError("bad config")
        assert isinstance(err, ConfigError)

    def test_default_code(self):
        err = ConfigurationError("msg")
        assert err.code == "FIELDECON_CONFIG_ERROR"


# ---------------------------------------------------------------------------
# normalize_dev_system
# ---------------------------------------------------------------------------


class TestNormalizeDevSystem:
    def test_none(self):
        assert normalize_dev_system(None) == "unknown"

    def test_nan(self):
        assert normalize_dev_system(float("nan")) == "unknown"

    def test_dry_tree(self):
        assert normalize_dev_system("DRY TREE") == "dry"

    def test_dry_lower(self):
        assert normalize_dev_system("dry") == "dry"

    def test_subsea_15(self):
        assert normalize_dev_system("Subsea 15") == "subsea15"

    def test_subsea_bare(self):
        assert normalize_dev_system("subsea") == "subsea15"

    def test_subsea_20(self):
        assert normalize_dev_system("Subsea-20") == "subsea20"

    def test_ultra(self):
        assert normalize_dev_system("ultra deep") == "subsea20"

    def test_unknown_passthrough(self):
        assert normalize_dev_system("something_else") == "somethingelse"

    def test_whitespace_handling(self):
        assert normalize_dev_system("  Subsea 15  ") == "subsea15"


# ---------------------------------------------------------------------------
# classify_dev_system_by_depth
# ---------------------------------------------------------------------------


class TestClassifyDevSystemByDepth:
    def test_none_depth(self):
        assert classify_dev_system_by_depth(None) == "unknown"

    def test_nan_depth(self):
        assert classify_dev_system_by_depth(float("nan")) == "unknown"

    def test_shallow_dry(self):
        assert classify_dev_system_by_depth(400) == "dry"

    def test_boundary_500_is_subsea15(self):
        assert classify_dev_system_by_depth(500) == "subsea15"

    def test_mid_depth_subsea15(self):
        assert classify_dev_system_by_depth(3000) == "subsea15"

    def test_boundary_6000_is_subsea20(self):
        assert classify_dev_system_by_depth(6000) == "subsea20"

    def test_deep_subsea20(self):
        assert classify_dev_system_by_depth(8000) == "subsea20"

    def test_string_depth_cast_to_float(self):
        assert classify_dev_system_by_depth(400.0) == "dry"


# ---------------------------------------------------------------------------
# AssumptionsManager
# ---------------------------------------------------------------------------


class TestAssumptionsManagerInit:
    def test_default_assumptions(self):
        mgr = AssumptionsManager()
        assert "DEV_SYSTEM" in mgr.assumptions.columns
        systems = list(mgr.assumptions["DEV_SYSTEM"])
        assert "dry" in systems
        assert "subsea15" in systems
        assert "subsea20" in systems
        assert "default" in systems

    def test_custom_dataframe(self):
        df = pd.DataFrame(
            {
                "DEV_SYSTEM": ["DRY TREE", "Subsea 15"],
                "HOST_CAPEX_MM": [0.0, 300.0],
            }
        )
        mgr = AssumptionsManager(df)
        # Names should be normalized
        systems = list(mgr.assumptions["DEV_SYSTEM"])
        assert "dry" in systems
        assert "subsea15" in systems


class TestAssumptionsManagerFromDict:
    def test_from_dict(self):
        d = {
            "DEV_SYSTEM": ["dry", "subsea15"],
            "HOST_CAPEX_MM": [0.0, 300.0],
        }
        mgr = AssumptionsManager.from_dict(d)
        assert len(mgr.assumptions) == 2

    def test_from_default_assumptions_dict(self):
        mgr = AssumptionsManager.from_dict(DEFAULT_ASSUMPTIONS)
        assert len(mgr.assumptions) == 4


class TestAssumptionsManagerGet:
    def test_exact_match(self):
        mgr = AssumptionsManager()
        val = mgr.get("subsea15", "HOST_CAPEX_MM")
        assert val == 300.0

    def test_dry_tree_capex(self):
        mgr = AssumptionsManager()
        val = mgr.get("dry", "HOST_CAPEX_MM")
        assert val == 0.0

    def test_subsea20_surf(self):
        mgr = AssumptionsManager()
        val = mgr.get("subsea20", "SURF_PER_WELL_MM")
        assert val == 12.0

    def test_fallback_to_default_system(self):
        mgr = AssumptionsManager()
        val = mgr.get("unknown_system", "HOST_CAPEX_MM")
        # Should fall back to "default" system
        assert val == 300.0  # default system HOST_CAPEX_MM

    def test_missing_parameter_returns_default(self):
        mgr = AssumptionsManager()
        val = mgr.get("dry", "NONEXISTENT_PARAM", default=99.9)
        assert val == 99.9

    def test_case_insensitive_parameter(self):
        mgr = AssumptionsManager()
        val = mgr.get("subsea15", "host_capex_mm")
        assert val == 300.0

    def test_normalized_system_name(self):
        mgr = AssumptionsManager()
        val = mgr.get("Subsea 15", "HOST_CAPEX_MM")
        assert val == 300.0


class TestAssumptionsManagerGetAllForSystem:
    def test_known_system(self):
        mgr = AssumptionsManager()
        params = mgr.get_all_for_system("dry")
        assert "HOST_CAPEX_MM" in params
        assert params["HOST_CAPEX_MM"] == 0.0
        assert "ROYALTY_RATE" in params

    def test_unknown_system_fallback(self):
        mgr = AssumptionsManager()
        params = mgr.get_all_for_system("nonexistent")
        # Falls back to "default"
        assert len(params) > 0

    def test_completely_missing_returns_empty(self):
        df = pd.DataFrame(
            {
                "DEV_SYSTEM": ["dry"],
                "HOST_CAPEX_MM": [0.0],
            }
        )
        mgr = AssumptionsManager(df)
        params = mgr.get_all_for_system("subsea20")
        # No "default" system either
        assert params == {}


class TestAssumptionsManagerValidate:
    def test_valid_defaults(self):
        mgr = AssumptionsManager()
        result = mgr.validate()
        assert result["valid"] is True
        assert len(result["errors"]) == 0

    @pytest.mark.parametrize(
        "parameter",
        [
            "HOST_CAPEX_MM",
            "SURF_PER_WELL_MM",
            "ROYALTY_RATE",
            "VARIABLE_OPEX_$/BBL",
            "DISCOUNT_RATE_ANNUAL",
        ],
    )
    @pytest.mark.parametrize("dtype", ["Float64", "Int64"])
    def test_required_parameter_must_be_complete(self, parameter, dtype):
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS)
        table[parameter] = pd.Series([0, 1, 1, 0], dtype=dtype)
        assert AssumptionsManager(table).validate()["valid"]
        table.loc[1, parameter] = pd.NA
        result = AssumptionsManager(table).validate()
        assert result["valid"] is False
        assert any(
            parameter in error and "subsea15" in error for error in result["errors"]
        )
        assert result["warnings"] == []

    @pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf, "unreadable"])
    def test_nonfinite_or_unreadable_cost_is_reported(self, bad):
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS)
        table["HOST_CAPEX_MM"] = table["HOST_CAPEX_MM"].astype(object)
        table.loc[0, "HOST_CAPEX_MM"] = bad
        result = AssumptionsManager(table).validate()
        assert result["valid"] is False
        assert any("HOST_CAPEX_MM" in error for error in result["errors"])

    @pytest.mark.parametrize(
        "case, key",
        [
            ("no_system_column", "HOST_CAPEX_MM"),
            ("date_fixed_opex", "FIXED_OPEX_MM_PER_YEAR"),
            ("date_rig_rate", "MODU_LOADED_DAYRATE_MM"),
        ],
    )
    def test_table_the_reader_cannot_use_is_invalid(self, case, key):
        """r7 #2: each of these passed validate() while get() raised."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS)
        date = pd.Timestamp("2024-01-01")
        bad = {
            "no_system_column": lambda: table.drop(columns="DEV_SYSTEM"),
            "date_fixed_opex": lambda: table.assign(FIXED_OPEX_MM_PER_YEAR=date),
            "date_rig_rate": lambda: table.assign(MODU_LOADED_DAYRATE_MM=date),
        }[case]()
        mgr = AssumptionsManager(bad)
        with pytest.raises((ConfigurationError, KeyError, TypeError)):
            mgr.get("subsea15", key)
        result = mgr.validate()
        assert result["valid"] is False
        assert result["errors"]

    def test_one_usable_system_is_valid(self):
        """Control: a single complete system need not cover every system."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]]
        result = AssumptionsManager(table).validate()
        assert result["valid"] is True
        assert any("Missing development systems" in w for w in result["warnings"])
        assert AssumptionsManager(table).get("subsea15", "HOST_CAPEX_MM") == 300.0

    @pytest.mark.parametrize(
        "case",
        ["no_rows", "none", "nan", "pd_na", "spaces", "empty_string"],
    )
    def test_table_without_a_supplied_system_name_is_invalid(self, case):
        """#2625: missing names became "unknown" and passed validate()."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS)
        bad = {
            "no_rows": lambda: table.iloc[:0],
            "none": lambda: table.assign(DEV_SYSTEM=None),
            "nan": lambda: table.assign(DEV_SYSTEM=np.nan),
            "pd_na": lambda: table.assign(DEV_SYSTEM=pd.NA),
            "spaces": lambda: table.assign(DEV_SYSTEM=" "),
            "empty_string": lambda: table.assign(DEV_SYSTEM=""),
        }[case]()
        mgr = AssumptionsManager(bad)
        for system in ("dry", "subsea15", "subsea20"):
            with pytest.raises(ConfigurationError):
                mgr.get(system, "HOST_CAPEX_MM")
        result = mgr.validate()
        assert result["valid"] is False
        assert any("DEV_SYSTEM" in error for error in result["errors"])

    def test_one_named_row_among_missing_names_is_valid(self):
        """Control: one supplied name is enough, as for a one-row table."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).astype({"DEV_SYSTEM": object})
        table.loc[[0, 2, 3], "DEV_SYSTEM"] = np.nan
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is True
        assert mgr.get("subsea15", "HOST_CAPEX_MM") == 300.0

    def test_numpy_integer_system_name_is_valid(self):
        """Control: an int32 name such as 15 is supplied and maps to subsea15."""
        table = (
            pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]].astype({"DEV_SYSTEM": object})
        )
        table["DEV_SYSTEM"] = [np.int32(15)]
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is True
        assert mgr.get("subsea15", "HOST_CAPEX_MM") == 300.0

    @pytest.mark.parametrize("name", ["-", "_", " - ", "-_-"])
    def test_names_that_normalize_to_blank_are_invalid(self, name):
        """#2646 follow-up: "-" and "_" passed the raw strip() check, but
        normalization removes them, so every key became "" and all three
        standard lookups raised while validate() said valid."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).assign(DEV_SYSTEM=name)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["systems_found"] == [""]
        for system in ("dry", "subsea15", "subsea20"):
            with pytest.raises(ConfigurationError):
                mgr.get(system, "HOST_CAPEX_MM")
        result = mgr.validate()
        assert result["valid"] is False
        assert any("DEV_SYSTEM" in error for error in result["errors"])

    def test_rows_removed_after_construction_make_table_invalid(self):
        """#2646 follow-up: the name count was cached at construction, so a
        table emptied afterwards still validated."""
        mgr = AssumptionsManager()
        mgr.assumptions.drop(index=mgr.assumptions.index, inplace=True)
        assert mgr.assumptions.empty
        for system in ("dry", "subsea15", "subsea20"):
            with pytest.raises(ConfigurationError):
                mgr.get(system, "HOST_CAPEX_MM")
        assert mgr.validate()["valid"] is False

    def test_removing_the_only_named_row_makes_table_invalid(self):
        """#2646 follow-up: rows 0, 2, 3 have no name; dropping row 1 leaves
        only rows whose "unknown" came from a missing name."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).astype({"DEV_SYSTEM": object})
        table.loc[[0, 2, 3], "DEV_SYSTEM"] = np.nan
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is True
        mgr.assumptions.drop(index=1, inplace=True)
        for system in ("dry", "subsea15", "subsea20"):
            with pytest.raises(ConfigurationError):
                mgr.get(system, "HOST_CAPEX_MM")
        result = mgr.validate()
        assert result["valid"] is False
        assert any("DEV_SYSTEM" in error for error in result["errors"])

    def test_missing_name_filled_after_construction_is_valid(self):
        """Control: a row named after construction counts, as get() reads it."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).assign(DEV_SYSTEM=np.nan)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is False
        mgr.assumptions.loc[1, "DEV_SYSTEM"] = "subsea15"
        assert mgr.validate()["valid"] is True
        assert mgr.get("subsea15", "HOST_CAPEX_MM") == 300.0

    @pytest.mark.parametrize(
        "name",
        ["Field-A", "my_host", "unknown", "-\tField-A", "_ Field-A\t-", "-\n\tdry"],
    )
    def test_custom_name_with_hyphen_or_underscore_is_valid(self, name):
        """Control: a custom name keeps a nonblank key after normalization."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]].assign(DEV_SYSTEM=name)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is True
        assert mgr.get(name, "HOST_CAPEX_MM") == 300.0

    @pytest.mark.parametrize(
        "name",
        [
            "-\tField-A",
            "_\nx_",
            " -\t- ",
            "-\tSubsea 15",
            "a\tb",
            "Field-A",
            None,
            np.nan,
        ],
    )
    def test_normalizer_is_idempotent(self, name):
        """#2647 round 3: strip() ran before separator removal, so "-\tField-A"
        became "\tfielda" and a second pass gave "fielda"; validate() then
        rejected a key that get() reads."""
        once = normalize_dev_system(name)
        assert normalize_dev_system(once) == once
        assert once == once.strip()

    @pytest.mark.parametrize(
        ("name", "valid"),
        [
            ("-", False),
            ("_", False),
            (" ", False),
            ("Subsea15", False),
            (" dry", False),
            ("subsea15", True),
            ("Field-A", False),
            ("fielda", True),
        ],
    )
    def test_name_edited_after_construction_follows_get(self, name, valid):
        """#2647 round 2: an edited key counts only if get() can match it.
        get() normalizes the query, so a stored "-" (or "Subsea15") is never
        found, while a stored "subsea15" or "fielda" is."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]].assign(DEV_SYSTEM=np.nan)
        mgr = AssumptionsManager(table)
        mgr.assumptions.loc[1, "DEV_SYSTEM"] = name
        if valid:
            assert mgr.get(name, "HOST_CAPEX_MM") == 300.0
        else:
            with pytest.raises(ConfigurationError):
                mgr.get(name, "HOST_CAPEX_MM")
            for system in ("dry", "subsea15", "subsea20"):
                with pytest.raises(ConfigurationError):
                    mgr.get(system, "HOST_CAPEX_MM")
        assert mgr.validate()["valid"] is valid

    @pytest.mark.parametrize("label", [0, np.int32(5), np.int64(-1), "row"])
    def test_relabeled_missing_name_stays_missing(self, label):
        """#2647 round 2: a missing name stays missing after the index
        changes (reset_index turned label 1 into 0 and lost the flag)."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]].assign(DEV_SYSTEM=np.nan)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is False
        mgr.assumptions.reset_index(drop=True, inplace=True)
        assert mgr.validate()["valid"] is False
        mgr.assumptions.index = pd.Index([label], dtype=object)
        assert mgr.validate()["valid"] is False
        assert mgr.get("unknown", "HOST_CAPEX_MM") == 300.0

    def test_explicit_unknown_beside_missing_name_on_duplicate_labels(self):
        """#2647 round 2: with duplicate labels the old label mask flagged
        both rows, so the explicit "unknown" was rejected."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1, 2]].copy()
        table.index = [7, 7]
        table["DEV_SYSTEM"] = ["unknown", None]
        mgr = AssumptionsManager(table)
        assert mgr.get("unknown", "HOST_CAPEX_MM") == 300.0
        assert mgr.validate()["valid"] is True

    @pytest.mark.parametrize("order", [(None, "unknown"), ("unknown", None)])
    def test_supplied_unknown_wins_over_missing_name_in_either_order(self, order):
        """#2647 round 3: with the missing row first, get() took it (300.0)
        and the supplied row (450.0) could never be read, yet validate()
        passed. Both readers now prefer the supplied row."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1, 2]].copy()
        table.index = [7, 7]
        table["DEV_SYSTEM"] = list(order)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["valid"] is True
        supplied = 450.0 if order[1] == "unknown" else 300.0
        assert mgr.get("unknown", "HOST_CAPEX_MM") == supplied
        assert mgr.get_all_for_system("unknown")["HOST_CAPEX_MM"] == supplied
        # An unmatched system falls back to "default"; none here, so it raises.
        with pytest.raises(ConfigurationError):
            mgr.get("dry", "HOST_CAPEX_MM")

    def test_lookup_with_nan_cell_int32_query_and_no_name_column(self):
        """Unusual inputs: a cell edited to NaN, a NumPy int32 query, and a
        fully missing DEV_SYSTEM column."""
        mgr = AssumptionsManager()
        mgr.assumptions.loc[0, "DEV_SYSTEM"] = np.nan
        assert mgr.get(np.int32(15), "HOST_CAPEX_MM") == 300.0
        assert mgr.get("dry", "HOST_CAPEX_MM") == 300.0  # falls back to "default"
        assert mgr.validate()["valid"] is True
        no_col = AssumptionsManager(
            pd.DataFrame(DEFAULT_ASSUMPTIONS).drop(columns="DEV_SYSTEM")
        )
        assert no_col.validate()["valid"] is False

    @pytest.mark.parametrize(
        "dtype", ["string", "string[pyarrow]", "category", "object"]
    )
    def test_nullable_name_column_replaced_after_construction(self, dtype):
        """A nullable column put in after construction: comparing it gives
        <NA> for the missing cell, which the lookup must read as no match
        (#2647 r4). Row 1 HOST_CAPEX_MM is 300.0."""
        if dtype == "string[pyarrow]":
            pytest.importorskip("pyarrow")
        mgr = AssumptionsManager(pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[:2])
        mgr.assumptions["DEV_SYSTEM"] = pd.array([pd.NA, "subsea15"], dtype=dtype)
        assert mgr.validate()["valid"] is True
        assert mgr.get("subsea15", "HOST_CAPEX_MM") == 300.0
        assert mgr.get_all_for_system("subsea15")["HOST_CAPEX_MM"] == 300.0
        assert mgr.get(np.int32(15), "HOST_CAPEX_MM") == 300.0

    def test_nullable_name_column_all_missing(self):
        """Control: an all-<NA> nullable column matches nothing, so get()
        falls back to its default and the table stays invalid."""
        mgr = AssumptionsManager(pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[:2])
        mgr.assumptions["DEV_SYSTEM"] = pd.array([pd.NA, pd.NA], dtype="string")
        assert mgr.validate()["valid"] is False
        assert mgr.get("subsea15", "HOST_CAPEX_MM", default=-1.0) == -1.0
        assert mgr.get_all_for_system("subsea15") == {}

    def test_missing_name_alone_still_reads_as_unknown(self):
        """Control: a table whose only row has a missing name is still read
        by get("unknown") and is still invalid."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[2]].assign(DEV_SYSTEM=None)
        mgr = AssumptionsManager(table)
        assert mgr.get("unknown", "HOST_CAPEX_MM") == 450.0
        assert mgr.get_all_for_system("unknown")["HOST_CAPEX_MM"] == 450.0
        assert mgr.validate()["valid"] is False

    def test_missing_names_on_duplicate_labels_are_invalid(self):
        """Control: two missing names on duplicate labels supply no name."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1, 2]].copy()
        table.index = [7, 7]
        table["DEV_SYSTEM"] = [None, np.nan]
        assert AssumptionsManager(table).validate()["valid"] is False

    def test_missing_name_survives_copy_and_pickle(self):
        """The missing-name mark lives in the cell, so copies keep it."""
        import pickle

        table = pd.DataFrame(DEFAULT_ASSUMPTIONS).iloc[[1]].assign(DEV_SYSTEM=np.nan)
        mgr = AssumptionsManager(table)
        assert mgr.validate()["systems_found"] == ["unknown"]
        for copied in (
            mgr.assumptions.copy(deep=True),
            pickle.loads(pickle.dumps(mgr.assumptions)),
        ):
            assert AssumptionsManager(copied).validate()["valid"] is False

    def test_numeric_text_is_valid_like_the_reader(self):
        """Control: text that float() reads passes, as get() reads it."""
        table = pd.DataFrame(DEFAULT_ASSUMPTIONS)
        table["HOST_CAPEX_MM"] = ["0", " 300 ", "450.0", "300"]
        assert AssumptionsManager(table).validate()["valid"] is True
        assert AssumptionsManager(table).get("subsea15", "HOST_CAPEX_MM") == 300.0

    def test_systems_found(self):
        mgr = AssumptionsManager()
        result = mgr.validate()
        assert "dry" in result["systems_found"]
        assert "subsea15" in result["systems_found"]

    def test_missing_systems_warning(self):
        df = pd.DataFrame(
            {
                "DEV_SYSTEM": ["dry"],
                "HOST_CAPEX_MM": [0.0],
                "SURF_PER_WELL_MM": [0.0],
                "ROYALTY_RATE": [0.125],
                "VARIABLE_OPEX_$/BBL": [8.0],
                "DISCOUNT_RATE_ANNUAL": [0.10],
            }
        )
        mgr = AssumptionsManager(df)
        result = mgr.validate()
        assert len(result["warnings"]) > 0
        assert any("Missing development systems" in w for w in result["warnings"])

    def test_missing_params_error(self):
        df = pd.DataFrame(
            {
                "DEV_SYSTEM": ["dry"],
                "HOST_CAPEX_MM": [0.0],
            }
        )
        mgr = AssumptionsManager(df)
        result = mgr.validate()
        assert result["valid"] is False
        assert any("Missing required parameters" in e for e in result["errors"])

    def test_negative_values_error(self):
        df = pd.DataFrame(
            {
                "DEV_SYSTEM": ["dry", "subsea15", "subsea20", "default"],
                "HOST_CAPEX_MM": [-100.0, 300.0, 450.0, 300.0],
                "SURF_PER_WELL_MM": [0.0, 8.0, 12.0, 8.0],
                "ROYALTY_RATE": [0.125, 0.188, 0.188, 0.188],
                "VARIABLE_OPEX_$/BBL": [8.0, 12.0, 15.0, 12.0],
                "DISCOUNT_RATE_ANNUAL": [0.10, 0.10, 0.10, 0.10],
            }
        )
        mgr = AssumptionsManager(df)
        result = mgr.validate()
        assert result["valid"] is False
        assert any("Negative values" in e for e in result["errors"])

    def test_parameters_found_list(self):
        mgr = AssumptionsManager()
        result = mgr.validate()
        assert "HOST_CAPEX_MM" in result["parameters_found"]
        assert "DEV_SYSTEM" not in result["parameters_found"]


# ---------------------------------------------------------------------------
# PriceDeckManager
# ---------------------------------------------------------------------------


class TestPriceDeckManagerInit:
    def test_none_wti_df(self):
        mgr = PriceDeckManager()
        assert mgr.wti_df is None


class TestPriceDeckManagerGetPrice:
    def test_no_data_returns_default(self):
        mgr = PriceDeckManager()
        assert mgr.get_price("2024-01") == 75.0

    def test_no_data_custom_default(self):
        mgr = PriceDeckManager()
        assert mgr.get_price("2024-01", default=80.0) == 80.0

    def test_exact_match(self):
        df = pd.DataFrame(
            {
                "year_month": ["2024-01", "2024-02", "2024-03"],
                "wti_price": [72.5, 78.0, 80.5],
            }
        )
        mgr = PriceDeckManager(df)
        assert mgr.get_price("2024-02") == 78.0

    def test_no_match_returns_default(self):
        df = pd.DataFrame(
            {
                "year_month": ["2024-01"],
                "wti_price": [72.5],
            }
        )
        mgr = PriceDeckManager(df)
        assert mgr.get_price("2025-06") == 75.0

    def test_nan_price_returns_default(self):
        df = pd.DataFrame(
            {
                "year_month": ["2024-01"],
                "wti_price": [float("nan")],
            }
        )
        mgr = PriceDeckManager(df)
        assert mgr.get_price("2024-01") == 75.0


# ---------------------------------------------------------------------------
# load_configuration
# ---------------------------------------------------------------------------


class TestLoadConfiguration:
    def test_missing_dir_raises(self, tmp_path):
        with pytest.raises(ConfigurationError, match="not found"):
            load_configuration(tmp_path / "nonexistent")

    def test_empty_dir_uses_defaults(self, tmp_path):
        config = load_configuration(tmp_path)
        assert "assumptions_manager" in config
        assert "price_deck_manager" in config
        assert isinstance(config["assumptions_manager"], AssumptionsManager)
        assert isinstance(config["price_deck_manager"], PriceDeckManager)

    def test_default_assumptions_have_all_systems(self, tmp_path):
        config = load_configuration(tmp_path)
        mgr = config["assumptions_manager"]
        systems = list(mgr.assumptions["DEV_SYSTEM"])
        assert "dry" in systems
        assert "subsea15" in systems
