"""Spain CORES adapter for per-field monthly production (#763)."""

from __future__ import annotations

import re
from typing import Any, List, Tuple

import numpy as np
import pandas as pd

from worldenergydata.production.unified.adapters.base import (
    AbstractProductionAdapter,
    _whole_number,
)
from worldenergydata.production.unified.query import STANDARD_COLUMNS, ProductionQuery


class SpainCoresAdapter(AbstractProductionAdapter):
    """Spain CORES production adapter backed by fixture or injected loader."""

    region: str = "spain"

    def __init__(self, loader: Any | None = None) -> None:
        self.loader = loader if loader is not None else self._default_loader()

    def fetch(self, query: ProductionQuery) -> pd.DataFrame:
        df = self._loader_to_standard_columns(self._load_from_loader(query))
        df = self._filter_by_fields(df, query.fields)
        df = self._filter_by_date(df, query.start, query.end)
        return df.reset_index(drop=True)

    def available_fields(self) -> List[str]:
        df = self._loader_to_standard_columns(
            self._load_from_loader(ProductionQuery(regions=[self.region]))
        )
        return sorted(df["field_name"].dropna().unique().tolist())

    def date_range(self) -> Tuple[str, str]:
        df = self._loader_to_standard_columns(
            self._load_from_loader(ProductionQuery(regions=[self.region]))
        )
        if df.empty:
            return ("", "")
        periods = df["year"].astype(int) * 100 + df["month"].astype(int)
        start = int(periods.min())
        end = int(periods.max())
        return (
            f"{start // 100:04d}-{start % 100:02d}",
            f"{end // 100:04d}-{end % 100:02d}",
        )

    def _load_from_loader(self, query: ProductionQuery) -> pd.DataFrame:
        if query.fields and hasattr(self.loader, "load_field_production"):
            frames = [
                self.loader.load_field_production(field_name)
                for field_name in query.fields
            ]
            frames = [frame for frame in frames if frame is not None and len(frame) > 0]
            if not frames:
                return pd.DataFrame()
            return pd.concat(frames, ignore_index=True)
        if hasattr(self.loader, "load_all_production"):
            return self.loader.load_all_production()
        if hasattr(self.loader, "load_oil_production") or hasattr(
            self.loader, "load_gas_production"
        ):
            return self._merge_product_frames()
        raise TypeError(
            "Spain CORES loader must expose load_all_production(), "
            "load_field_production(field_name), or product-specific "
            "load_oil_production()/load_gas_production() methods"
        )

    def _merge_product_frames(self) -> pd.DataFrame:
        """Join nonempty oil and gas frames on field name, year and month.

        Years must fit int64 and months must be between 1 and 12, even without
        date bounds. Accept exact whole numbers and decimal integer text with
        optional sign, surrounding whitespace and leading zeros.
        Missing or blank field names stay unjoined. Missing volumes are allowed.
        """
        frames = []
        keys = ["field_name", "year", "month"]
        if hasattr(self.loader, "load_oil_production"):
            frames.append(self.loader.load_oil_production())
        if hasattr(self.loader, "load_gas_production"):
            frames.append(self.loader.load_gas_production())
        frames = [frame for frame in frames if frame is not None and len(frame) > 0]
        if not frames:
            return pd.DataFrame()
        # pandas joins missing names together. Keep unnamed readings separate
        # and refuse repeated keys that would copy the other volume (#1164).
        keyed, unkeyed = [], []
        limits = np.iinfo(np.int64)
        for frame in frames:
            frame = frame.copy(deep=False)
            for column in ("year", "month"):
                periods = []
                for cell in frame[column].astype(object):
                    if isinstance(cell, str) and re.fullmatch(
                        r"[+-]?[0-9]+", cell.strip()
                    ):
                        cell = int(cell)
                    whole = _whole_number(cell)
                    # The shared filter tolerates roundoff. Join keys must be exact.
                    if (
                        whole is None
                        or cell != whole
                        or not limits.min <= whole <= limits.max
                        or (column == "month" and not 1 <= whole <= 12)
                    ):
                        raise ValueError(f"Invalid CORES {column} key: {cell!r}")
                    periods.append(whole)
                frame[column] = periods

            names = frame["field_name"].astype("string").str.strip()
            has_key = names.notna() & (names != "")
            has_key = has_key.fillna(False).astype(bool)
            # Check and join on the stripped names and integer periods the output shows.
            frame_keyed = frame.loc[has_key].copy()
            frame_keyed["field_name"] = names.loc[has_key].astype(object)
            keyed.append(frame_keyed)
            unkeyed.append(frame.loc[~has_key])
            repeated = frame_keyed.duplicated(keys, keep=False)
            if repeated.any():
                raise ValueError(
                    f"{int(repeated.sum())} rows share a field name, year and "
                    "month with another row (more than one row for a key); "
                    "joining them would copy the other product's volume"
                )
        merged = keyed[0].copy()
        for frame in keyed[1:]:
            merged = merged.merge(frame, how="outer", on=keys, validate="one_to_one")
        rest = [frame for frame in unkeyed if len(frame)]
        if not rest:
            return merged
        return pd.concat([merged, *rest], ignore_index=True)

    def _loader_to_standard_columns(self, loader_df: pd.DataFrame) -> pd.DataFrame:
        if loader_df is None or loader_df.empty:
            return self._empty_frame()

        out = pd.DataFrame()
        out["field_name"] = self._field_names(loader_df["field_name"])
        out["region"] = self.region
        out["year"] = loader_df["year"].astype(int)
        out["month"] = loader_df["month"].astype(int)
        out["oil_bbl"] = _numeric_or_default(loader_df, "oil_bbl", default=np.nan)
        out["gas_mcf"] = _numeric_or_default(loader_df, "gas_mcf", default=np.nan)
        out["water_bbl"] = _numeric_or_default(loader_df, "water_bbl", default=np.nan)
        out["condensate_bbl"] = _numeric_or_default(
            loader_df,
            "condensate_bbl",
            default=np.nan,
        )
        out["source"] = "cores"
        return out[list(STANDARD_COLUMNS)]

    @staticmethod
    def _default_loader() -> Any:
        try:
            from worldenergydata.spain.production.cores_loader import (
                CoresFixtureProductionLoader,
            )

            return CoresFixtureProductionLoader()
        except ModuleNotFoundError:
            return _EmbeddedCoresFixtureLoader()


def _numeric_or_default(
    frame: pd.DataFrame,
    column: str,
    *,
    default: float,
) -> pd.Series:
    if column in frame.columns:
        values = AbstractProductionAdapter._volume_values(frame[column], column)
        if pd.isna(default):
            return values
        return values.fillna(default)
    return pd.Series(default, index=frame.index, dtype="float64")


class _EmbeddedCoresFixtureLoader:
    """Direct-source Ayoluengo sample fallback for production-only installs."""

    _DEFAULT_BBL_PER_TONNE = 7.33
    _GAS_GWH_TO_MCF = 3290.0
    _ROWS = [
        {"field_name": "Ayoluengo", "year": 1968, "month": 1, "oil_bbl": 69356.46},
        {"field_name": "Ayoluengo", "year": 1968, "month": 2, "oil_bbl": 92160.09},
        {"field_name": "Ayoluengo", "year": 1968, "month": 3, "oil_bbl": 87468.89},
        {"field_name": "Ayoluengo", "year": 1968, "month": 4, "oil_bbl": 101175.99},
        {"field_name": "Ayoluengo", "year": 1968, "month": 5, "oil_bbl": 96712.02},
        {"field_name": "Ayoluengo", "year": 1968, "month": 6, "oil_bbl": 55656.69},
    ]

    def load_all_production(self) -> pd.DataFrame:
        frame = pd.DataFrame(self._ROWS)
        frame["gas_mcf"] = np.nan  # this oil sample has no gas series
        return frame

    def load_field_production(self, field_name: str) -> pd.DataFrame:
        frame = self.load_all_production()
        mask = frame["field_name"].astype(str).str.lower() == field_name.lower()
        return frame[mask].copy()

    def metadata(self) -> dict:
        return {
            "source_name": "CORES Indigenous Crude Oil Production",
            "source_url": (
                "https://www.cores.es/sites/default/files/archivos/estadisticas/"
                "crude-oil-production.xlsx"
            ),
            "statistics_page": "https://www.cores.es/en/estadisticas",
            "source_unit": "tonnes",
            "normalized_unit": "bbl",
            "conversion": "oil_bbl = tonnes * cited_field_density_factors",
            "conversion_factors": {
                "gas_gwh_to_mcf": self._GAS_GWH_TO_MCF,
                "oil_tonnes_to_bbl_default": self._DEFAULT_BBL_PER_TONNE,
            },
            "oil_conversion_audit": {
                "schema_version": 1,
                "generated_at": "2026-07-04T00:00:00Z",
                "registry_version": "fixture-default-density",
                "registry_date": "2026-07-04",
                "conversion_basis": "cited_field_density_factors",
                "coverage_status": "defaulted",
                "oil_field_count": 1,
                "used_fields": [],
                "defaulted_fields": ["Ayoluengo"],
                "missing_fields": [],
                "default_bbl_per_tonne": self._DEFAULT_BBL_PER_TONNE,
                "factors": [],
            },
        }
