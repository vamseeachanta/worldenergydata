"""
FDAS Configuration Management Module

Handles loading and validation of development system assumptions, price decks,
and other configuration parameters for field development economic analysis.

Author: WorldEnergyData Team
Date: 2025-10-03
Source: Ported from FDAS load_assumptions_fixed()
"""

from pathlib import Path
from typing import Any, Dict, Optional, Union

import numpy as np
import pandas as pd

from worldenergydata.common.exceptions import ConfigError


class ConfigurationError(ConfigError):
    """Raised when configuration loading or validation fails.

    Extends the common ConfigError for FDAS-specific configuration issues.
    """

    default_code = "FDAS_CONFIG_ERROR"


_REQUIRED: Any = object()  # sentinel: AssumptionsManager.get has no default


def _blank_to_nan(value: Any) -> Any:
    """Read a whitespace-only text cell as blank (NaN), not as float(" ")."""
    if isinstance(value, str) and not value.strip():
        return np.nan
    return value


def _reader_float(value: Any) -> float:
    """Convert one cell as ``AssumptionsManager.get`` does; NaN if it cannot.

    ``get`` applies ``float()`` to the cell, so a value ``float()`` rejects
    (a date, unreadable text) is unusable even where ``pd.to_numeric`` would
    turn it into a number such as an integer timestamp.
    """
    value = _blank_to_nan(value)
    if pd.isna(value):
        return np.nan
    try:
        return float(value)
    except (TypeError, ValueError):
        return np.nan


# Default assumptions for development systems
DEFAULT_ASSUMPTIONS = {
    "DEV_SYSTEM": ["dry", "subsea15", "subsea20", "default"],
    "HOST_CAPEX_MM": [0.0, 300.0, 450.0, 300.0],  # Million USD
    "SURF_PER_WELL_MM": [0.0, 8.0, 12.0, 8.0],
    "MODU_LOADED_DAYRATE_MM": [0.6, 0.8, 1.0, 0.8],
    "DRY_TREE_RIG_RATE_MM": [0.5, 0.5, 0.5, 0.5],
    "ROYALTY_RATE": [0.125, 0.188, 0.188, 0.188],
    "VARIABLE_OPEX_$/BBL": [8.0, 12.0, 15.0, 12.0],
    "FIXED_OPEX_MM_PER_YEAR": [10.0, 25.0, 40.0, 25.0],
    "DISCOUNT_RATE_ANNUAL": [0.10, 0.10, 0.10, 0.10],
    "WTI_BASE_$/BBL": [75.0, 75.0, 75.0, 75.0],
}


def normalize_dev_system(system_name: Optional[str]) -> str:
    """
    Normalize development system name to standard format.

    Args:
        system_name: Raw development system name

    Returns:
        Normalized system name (dry, subsea15, subsea20, or unknown)

    Examples:
        >>> normalize_dev_system('Subsea 15')
        'subsea15'
        >>> normalize_dev_system(None)
        'unknown'
        >>> normalize_dev_system('DRY TREE')
        'dry'
    """
    if pd.isna(system_name) or system_name is None:
        return "unknown"

    normalized = (
        str(system_name)
        .strip()
        .lower()
        .replace(" ", "")
        .replace("-", "")
        .replace("_", "")
        # Strip again: removing separators can expose whitespace they
        # shielded ("-\tField-A"), and a key must normalize to itself.
        .strip()
    )

    # Map common variants
    if "dry" in normalized or "tree" in normalized:
        return "dry"
    elif "20" in normalized or "ultra" in normalized:
        return "subsea20"
    elif "15" in normalized or "subsea" in normalized:
        return "subsea15"
    else:
        return normalized


class _UnsuppliedName(str):
    """The "unknown" key that normalization makes from a missing name.

    It equals "unknown", so get("unknown") still reads the row, but its type
    tells validate() that no name was supplied. Kept in the cell itself, so
    the mark follows the row through reindexing and copies.
    """

    __slots__ = ()


def _normalize_cell(value: Any) -> str:
    """Normalize one DEV_SYSTEM cell, marking a missing name as unsupplied."""
    if isinstance(value, _UnsuppliedName):
        return value
    if not isinstance(value, str) and bool(pd.isna(value)):
        return _UnsuppliedName("unknown")
    return normalize_dev_system(value)


SUBSEA15_MIN_DEPTH_FT = 500
SUBSEA20_MIN_DEPTH_FT = 6000


def classify_dev_system_by_depth(
    water_depth: Optional[float], complex_name: Optional[str] = None
) -> str:
    """
    Classify development system based on water depth.

    Args:
        water_depth: Water depth in feet
        complex_name: Optional complex name for override logic

    Returns:
        Development system classification: dry, subsea15, or subsea20

    Examples:
        >>> classify_dev_system_by_depth(400)
        'dry'
        >>> classify_dev_system_by_depth(7500)
        'subsea20'
        >>> classify_dev_system_by_depth(5000)
        'subsea15'
    """
    if water_depth is None or pd.isna(water_depth):
        return "unknown"

    depth = float(water_depth)
    # A negative depth is not a water depth; it fell into "dry".
    if depth < 0:
        return "unknown"

    if depth < SUBSEA15_MIN_DEPTH_FT:
        return "dry"
    elif depth < SUBSEA20_MIN_DEPTH_FT:
        return "subsea15"
    else:
        return "subsea20"


class AssumptionsManager:
    """
    Manages loading and lookup of development system assumptions.

    Provides Excel-compatible assumption lookup with fallback to default
    values, matching the behavior of FDAS Aget() function.
    """

    def __init__(
        self,
        assumptions_df: Optional[pd.DataFrame] = None,
        *,
        version: Optional[str] = None,
    ):
        """
        Initialize assumptions manager.

        Args:
            assumptions_df: DataFrame with development system assumptions
                           If supplied, reports the version as "custom".
            version: Built-in table: "legacy-v1" (default) or "source-note-v2".
                     Cannot be combined with a custom DataFrame.

        Raises:
            ConfigurationError: Unknown version or conflicting custom input.
        """
        if assumptions_df is not None and version is not None:
            raise ConfigurationError("A custom table cannot select a built-in version")
        if version is not None and version not in ("legacy-v1", "source-note-v2"):
            raise ConfigurationError(f"Unknown assumptions version: {version!r}")

        if assumptions_df is None:
            self.assumptions_version = version or "legacy-v1"
            self.assumptions = pd.DataFrame(DEFAULT_ASSUMPTIONS)
            if self.assumptions_version == "source-note-v2":
                # BOEM Sale 249 Final Notice (2017-07-14), p. 32579,
                # "Royalty Rate": 18.75% at >=200 m; historical example only,
                # not lease eligibility inferred from development-system keys.
                # https://www.govinfo.gov/content/pkg/FR-2017-07-14/pdf/2017-14868.pdf#page=3
                # NIST SP 811 (2008), section 7.10.2: percent represents 0.01.
                # Both sources retrieved 2026-11-15; links in ROYALTY-VERSIONS.md.
                self.assumptions.loc[
                    self.assumptions["DEV_SYSTEM"] != "dry", "ROYALTY_RATE"
                ] = (18.75 / 100)
        else:
            self.assumptions_version = "custom"
            self.assumptions = assumptions_df.copy(deep=True)

        # Normalize development system names. A missing name becomes the
        # "unknown" key so get("unknown") still reads the row, but as an
        # _UnsuppliedName: validate() must not count it as a supplied name
        # (#2625). The mark lives in the cell, so it survives reindexing,
        # duplicate labels, copies and pickling (#2647).
        if "DEV_SYSTEM" in self.assumptions.columns:
            self.assumptions["DEV_SYSTEM"] = pd.Series(
                [_normalize_cell(v) for v in self.assumptions["DEV_SYSTEM"]],
                index=self.assumptions.index,
                dtype=object,
            )

    @classmethod
    def from_excel(
        cls, file_path: Union[str, Path], sheet_name: str = "assumptions"
    ) -> "AssumptionsManager":
        """
        Load assumptions from Excel file.

        Args:
            file_path: Path to Excel workbook
            sheet_name: Sheet name containing assumptions

        Returns:
            AssumptionsManager instance

        Raises:
            ConfigurationError: If file cannot be loaded
        """
        try:
            df = pd.read_excel(file_path, sheet_name=sheet_name)

            # Exported tables have parameter headers. Transposed sheets list
            # parameters under DEV_SYSTEM and use systems as headers.
            parameters = DEFAULT_ASSUMPTIONS.keys() - {"DEV_SYSTEM"}
            if (
                "DEV_SYSTEM" in df.columns
                and len(df.columns) > 2
                and parameters.isdisjoint(df.columns)
            ):
                dev_systems = [
                    col for col in df.columns if col not in ["DEV_SYSTEM", "Notes"]
                ]

                # Transpose: create rows for each dev system
                data_rows = []
                for dev_sys in dev_systems:
                    row_data = {"DEV_SYSTEM": dev_sys}
                    for idx, param_name in df["DEV_SYSTEM"].items():
                        # Clean parameter name to uppercase with underscores
                        clean_param = (
                            str(param_name).replace(" ", "_").replace("/", "_").upper()
                        )
                        clean_param = clean_param.replace("$_", "$/")
                        value = df.loc[idx, dev_sys]
                        if pd.notna(value):
                            row_data[clean_param] = value
                    data_rows.append(row_data)

                df = pd.DataFrame(data_rows)

            return cls(df)
        except Exception as e:
            raise ConfigurationError(
                f"Failed to load assumptions from {file_path}: {e}"
            )

    @classmethod
    def from_dict(cls, assumptions_dict: Dict[str, Any]) -> "AssumptionsManager":
        """
        Create assumptions manager from dictionary.

        Args:
            assumptions_dict: Dictionary with assumption parameters

        Returns:
            AssumptionsManager instance
        """
        df = pd.DataFrame(assumptions_dict)
        return cls(df)

    def _lookup_mask(self, system: str) -> np.ndarray:
        """Rows get() and get_all_for_system() read for a normalized system.

        Rows keyed ``system`` come first, then the "default" rows. Within a
        key a supplied name wins over an "unknown" made from a missing name,
        so a missing row can never hide a supplied "unknown" row (#2647).
        A missing-only table still reads as "unknown". Positional (a NumPy
        array), so duplicate index labels cannot misalign it.
        """
        keys = self.assumptions["DEV_SYSTEM"]
        supplied = np.array(
            [not isinstance(key, _UnsuppliedName) for key in keys], dtype=bool
        )
        for wanted in (system, "default"):
            # A nullable column compares to <NA> on a missing cell; that is
            # no match, as boolean indexing would treat it (#2647 r4).
            mask = (keys == wanted).to_numpy(dtype=bool, na_value=False)
            if (mask & supplied).any():
                return mask & supplied
            if mask.any():
                return mask
        return np.zeros(len(keys), dtype=bool)

    def get(self, system_name: str, parameter: str, default: Any = _REQUIRED) -> float:
        """
        Get assumption value for development system and parameter.

        This replicates the FDAS Aget() function behavior with fallback
        to 'default' system if specific system not found.

        Args:
            system_name: Development system (dry, subsea15, subsea20)
            parameter: Parameter name (case-insensitive)
            default: Value returned when the parameter is absent or blank.
                With no default, an absent or blank parameter raises
                ``ConfigurationError`` instead of reading as 0.

        Returns:
            Parameter value for system

        Raises:
            ConfigurationError: parameter absent or blank and no default given.

        Examples:
            >>> mgr = AssumptionsManager()
            >>> mgr.get('subsea15', 'HOST_CAPEX_MM')
            300.0
            >>> mgr.get('subsea20', 'SURF_PER_WELL_MM')
            12.0
        """
        # Normalize inputs
        system = normalize_dev_system(system_name)
        param_upper = parameter.upper()

        # Try direct match first
        if param_upper in self.assumptions.columns:
            # Exact system match, else the "default" row; supplied names first
            mask = self._lookup_mask(system)

            # Return value if found
            if mask.any():
                value = _blank_to_nan(self.assumptions.loc[mask, param_upper].iloc[0])
                return (
                    float(value)
                    if pd.notna(value)
                    else self._missing(system, param_upper, default)
                )

        # Try alternate formats (/ replaced with _ in cleaning)
        for alt_param in [
            param_upper.replace("/", "_"),
            param_upper.replace("$/", "$_"),
        ]:
            if alt_param in self.assumptions.columns:
                mask = self._lookup_mask(system)
                if mask.any():
                    value = _blank_to_nan(self.assumptions.loc[mask, alt_param].iloc[0])
                    return (
                        float(value)
                        if pd.notna(value)
                        else self._missing(system, param_upper, default)
                    )

        return self._missing(system, param_upper, default)

    @staticmethod
    def _missing(system: str, parameter: str, default: Any) -> Any:
        """Return the caller's default, or raise when none was given."""
        if default is _REQUIRED:
            raise ConfigurationError(
                f"assumption {parameter} is missing or blank for development "
                f"system {system!r} (and its 'default' row); refusing to read it as 0"
            )
        return default

    def get_all_for_system(self, system_name: str) -> Dict[str, float]:
        """
        Get all assumption parameters for a development system.

        Args:
            system_name: Development system name

        Returns:
            Dictionary of parameter name -> value
        """
        system = normalize_dev_system(system_name)
        mask = self._lookup_mask(system)
        if not mask.any():
            return {}

        row = self.assumptions[mask].iloc[0]
        return {
            col: float(row[col])
            for col in self.assumptions.columns
            if col != "DEV_SYSTEM" and pd.notna(row[col])
        }

    def _named_rows(self) -> np.ndarray:
        """Flag the current rows whose DEV_SYSTEM key get() can match.

        get() normalizes the query before comparing, so a stored key is
        reachable only when it is already in normalized form (normalizing
        is idempotent) and nonblank. An "unknown" made from a missing name
        does not count. Read at call time, so rows edited, removed or
        relabeled after construction are seen.
        """
        return np.array(
            [
                isinstance(key, str)
                and not isinstance(key, _UnsuppliedName)
                and key != ""
                and normalize_dev_system(key) == key
                for key in self.assumptions["DEV_SYSTEM"]
            ],
            dtype=bool,
        )

    def validate(self) -> Dict[str, Any]:
        """
        Validate assumptions configuration.

        Returns:
            Dictionary with validation results
        """
        validation = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "systems_found": (
                list(self.assumptions["DEV_SYSTEM"].unique())
                if "DEV_SYSTEM" in self.assumptions.columns
                else []
            ),
            "parameters_found": [
                col for col in self.assumptions.columns if col != "DEV_SYSTEM"
            ],
        }

        # Check required systems
        required_systems = {"dry", "subsea15", "subsea20", "default"}
        found_systems = set(validation["systems_found"])
        missing_systems = required_systems - found_systems

        if missing_systems:
            validation["warnings"].append(
                f"Missing development systems: {missing_systems}"
            )

        # get() selects a row by DEV_SYSTEM, so a table without that column
        # cannot supply a value. One usable system is enough; the warning
        # above covers the others.
        if "DEV_SYSTEM" not in self.assumptions.columns:
            validation["errors"].append("Missing DEV_SYSTEM column")
            validation["valid"] = False
        elif not self._named_rows().any():
            # No current row has a supplied name that get() can match (zero
            # rows; every name null, blank, only "-" and "_", or edited to a
            # key get() never builds), so get() raises for all three
            # standard systems (#2625, #2647).
            validation["errors"].append(
                "No DEV_SYSTEM row has a supplied, nonblank name"
            )
            validation["valid"] = False

        # Check required parameters. Fixed OPEX and the rig rate are mandatory
        # reads in CashflowEngine.generate_monthly_cashflow, so a table
        # without them (or with a blank cell) is not valid for cash flow.
        required_params = {
            "HOST_CAPEX_MM",
            "SURF_PER_WELL_MM",
            "ROYALTY_RATE",
            "VARIABLE_OPEX_$/BBL",
            "DISCOUNT_RATE_ANNUAL",
            "FIXED_OPEX_MM_PER_YEAR",
            "MODU_LOADED_DAYRATE_MM",
        }
        found_params = set(validation["parameters_found"])
        missing_params = required_params - found_params

        if missing_params:
            validation["errors"].append(
                f"Missing required parameters: {missing_params}"
            )
            validation["valid"] = False

        # Nullable pandas comparisons skip pd.NA during any()/all(). Check
        # completeness before applying the existing parameter-specific bounds.
        nonnegative = {
            "HOST_CAPEX_MM",
            "SURF_PER_WELL_MM",
            "DISCOUNT_RATE_ANNUAL",
            "FIXED_OPEX_MM_PER_YEAR",
            "MODU_LOADED_DAYRATE_MM",
        }
        for param in sorted(required_params & found_params):
            values = np.array(
                [_reader_float(v) for v in self.assumptions[param]], dtype=float
            )
            invalid = ~np.isfinite(values)
            if invalid.any():
                rows = self.assumptions.loc[invalid]
                systems = rows["DEV_SYSTEM"] if "DEV_SYSTEM" in rows else rows.index
                validation["errors"].append(
                    f"Missing or non-finite values in {param} for "
                    + ", ".join(map(str, systems))
                )
                validation["valid"] = False
            if param in nonnegative and (values < 0).any():
                validation["errors"].append(f"Negative values found in {param}")
                validation["valid"] = False

        return validation


class PriceDeckManager:
    """
    Manages WTI and oil price deck loading and interpolation.
    """

    def __init__(self, wti_df: Optional[pd.DataFrame] = None):
        """
        Initialize price deck manager.

        Args:
            wti_df: DataFrame with columns: year_month, wti_price
        """
        self.wti_df = wti_df

    @classmethod
    def from_excel(
        cls, file_path: Union[str, Path], sheet_name: str = "WTI"
    ) -> "PriceDeckManager":
        """
        Load WTI price deck from Excel.

        Args:
            file_path: Path to Excel workbook
            sheet_name: Sheet name with WTI prices

        Returns:
            PriceDeckManager instance
        """
        try:
            df = pd.read_excel(file_path, sheet_name=sheet_name)
            return cls(df)
        except Exception as e:
            raise ConfigurationError(f"Failed to load WTI prices from {file_path}: {e}")

    def get_price(self, year_month: str, default: float = 75.0) -> float:
        """
        Get WTI price for a specific year-month.

        Args:
            year_month: Year-month string (e.g., '2024-01')
            default: Default price if not found

        Returns:
            WTI price in $/BBL
        """
        if self.wti_df is None:
            return default

        # Try exact match
        mask = self.wti_df["year_month"] == year_month
        if mask.any():
            price = self.wti_df.loc[mask, "wti_price"].iloc[0]
            return float(price) if pd.notna(price) else default

        return default


def load_configuration(config_dir: Union[str, Path]) -> Dict[str, Any]:
    """
    Load complete FDAS configuration from directory.

    Args:
        config_dir: Directory containing configuration files

    Returns:
        Dictionary with assumptions_manager and price_deck_manager

    Raises:
        ConfigurationError: If configuration cannot be loaded
    """
    config_path = Path(config_dir)

    if not config_path.exists():
        raise ConfigurationError(f"Configuration directory not found: {config_dir}")

    config = {}

    # Load assumptions
    assumptions_file = config_path / "default_assumptions.xlsx"
    if assumptions_file.exists():
        config["assumptions_manager"] = AssumptionsManager.from_excel(assumptions_file)
    else:
        # Use defaults
        config["assumptions_manager"] = AssumptionsManager()

    # Load WTI prices
    wti_file = config_path / "wti_monthly.xlsx"
    if wti_file.exists():
        config["price_deck_manager"] = PriceDeckManager.from_excel(wti_file)
    else:
        config["price_deck_manager"] = PriceDeckManager()

    return config
