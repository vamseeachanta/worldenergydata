"""Alaska field-level crude + NGL record transforms.

The example catalogue uses synthetic field labels, not an inventory of actual fields.
Test fixtures use generated values, not measured production.
The loader preserves caller-supplied labels without requiring catalogue membership.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List

import pandas as pd

from ._inputs import parse_label, parse_month, parse_quantity

logger = logging.getLogger(__name__)

# Synthetic example labels, not an inventory of actual fields.
ALASKA_FIELDS: List[str] = [
    "Synthetic Field A",
    "Synthetic Field B",
    "Synthetic Field C",
]


@dataclass
class AlaskaFieldRecord:
    """Single monthly production record for one Alaska North Slope field."""

    period: str
    field: str
    crude_bopd: float
    ngl_bopd: float

    @property
    def total_liquids_bopd(self) -> float:
        """Total liquids = crude + NGL in bopd."""
        return self.crude_bopd + self.ngl_bopd


class AlaskaProductionLoader:
    """Load and normalise Alaska North Slope field-level production data."""

    _REQUIRED_COLS = ["period", "field", "crude_bopd", "ngl_bopd"]

    def load(self, records: List[Dict[str, Any]]) -> pd.DataFrame:
        """Convert raw Alaska field records to normalised DataFrame.

        Args:
            records: List of dicts with 'period', 'field',
                     'crude_bopd', 'ngl_bopd' keys.

        Returns:
            DataFrame with columns: period, field, crude_bopd, ngl_bopd.
            Empty DataFrame (same columns) if records is empty. A rate that
            is absent or null stays unknown (NaN) and is never read as zero.

        Raises:
            ValueError: A period is not a YYYY-MM month, a field name is
                missing, or a rate is negative, infinite or not a number.
        """
        if not records:
            return pd.DataFrame(columns=self._REQUIRED_COLS)

        rows = []
        for rec in records:
            rows.append(
                {
                    "period": parse_month(rec),
                    "field": parse_label(rec, "field"),
                    "crude_bopd": parse_quantity(rec, "crude_bopd"),
                    "ngl_bopd": parse_quantity(rec, "ngl_bopd"),
                }
            )

        return pd.DataFrame(rows)[self._REQUIRED_COLS].reset_index(drop=True)

    def filter_field(self, df: pd.DataFrame, field: str) -> pd.DataFrame:
        """Return rows for a specific field (exact match)."""
        return df[df["field"] == field].copy()

    def filter_period(self, df: pd.DataFrame, period: str) -> pd.DataFrame:
        """Return rows for a specific YYYY-MM period."""
        return df[df["period"] == period].copy()

    def annual_total(self, df: pd.DataFrame) -> pd.DataFrame:
        """Sum the volume produced in the supplied months, per field and year.

        Each month contributes its daily rate times the days in that month.

        Returns:
            DataFrame with columns: field, year, months, crude_bbl, ngl_bbl.
            ``months`` is the number of months supplied, so a total below 12
            months is visible as a part year. An unknown rate in any supplied
            month makes that total unknown (NaN).

        Raises:
            ValueError: A field has two rows for one month.
        """
        columns = ["field", "year", "months", "crude_bbl", "ngl_bbl"]
        if df.empty:
            return pd.DataFrame(columns=columns)
        if df.duplicated(["field", "period"]).any():
            raise ValueError("Duplicate field/month rows in annual_total")

        month = pd.PeriodIndex(df["period"], freq="M")
        volumes = pd.DataFrame(
            {
                "field": df["field"].to_numpy(),
                "year": month.year,
                "months": 1,
                "crude_bbl": df["crude_bopd"].to_numpy() * month.days_in_month,
                "ngl_bbl": df["ngl_bopd"].to_numpy() * month.days_in_month,
            }
        )
        return (
            volumes.groupby(["field", "year"])
            .agg(lambda values: values.sum(min_count=len(values)))
            .reset_index()
        )

    def to_records(self, df: pd.DataFrame) -> List[AlaskaFieldRecord]:
        """Convert DataFrame rows to AlaskaFieldRecord dataclass instances."""
        result = []
        for _, row in df.iterrows():
            result.append(
                AlaskaFieldRecord(
                    period=row["period"],
                    field=row["field"],
                    crude_bopd=row["crude_bopd"],
                    ngl_bopd=row["ngl_bopd"],
                )
            )
        return result
