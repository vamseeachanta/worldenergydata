"""Alaska field-level crude + NGL record transforms.

The example catalogue uses synthetic field labels, not an inventory of actual fields.
Test fixtures use generated values, not measured production.
The loader preserves caller-supplied labels without requiring catalogue membership.

Units. Crude and NGL are daily rates in barrels per day (bbl/d), and
``annual_total`` returns volumes in barrels (bbl). ``ALASKA_UNITS`` and
``ALASKA_ANNUAL_UNITS`` are the one definition; every frame carries its units
as ``frame.attrs["units"]``. EIA publishes Alaska crude production as a daily
rate in "Thousand Barrels per Day" (the ...2.M state series, same pattern as
the Texas address cited in ``state_production.py``):
https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=MCRFPAK2&f=M
Callers loading that series must multiply by 1,000 to give bbl/d; this loader
does not convert. That page was not retrieved for this change (#1605).
"""

import logging
from dataclasses import dataclass
from typing import Any, ClassVar, Dict, List

import pandas as pd

from ._inputs import parse_label, parse_month, parse_quantity

logger = logging.getLogger(__name__)

# Synthetic example labels, not an inventory of actual fields.
ALASKA_FIELDS: List[str] = [
    "Synthetic Field A",
    "Synthetic Field B",
    "Synthetic Field C",
]

# Unit of each quantity column (see the module docstring for the EIA source).
ALASKA_UNITS: Dict[str, str] = {"crude_bopd": "bbl/d", "ngl_bopd": "bbl/d"}
ALASKA_ANNUAL_UNITS: Dict[str, str] = {
    "months": "months",
    "crude_bbl": "bbl",
    "ngl_bbl": "bbl",
}


@dataclass
class AlaskaFieldRecord:
    """Single monthly production record for one Alaska North Slope field."""

    period: str
    field: str
    crude_bopd: float
    ngl_bopd: float

    UNITS: ClassVar[Dict[str, str]] = ALASKA_UNITS

    @property
    def total_liquids_bopd(self) -> float:
        """Total liquids = crude + NGL in bopd."""
        return self.crude_bopd + self.ngl_bopd


class AlaskaProductionLoader:
    """Load and normalise Alaska North Slope field-level production data."""

    _REQUIRED_COLS = ["period", "field", "crude_bopd", "ngl_bopd"]
    UNITS: ClassVar[Dict[str, str]] = ALASKA_UNITS

    def load(self, records: List[Dict[str, Any]]) -> pd.DataFrame:
        """Convert raw Alaska field records to normalised DataFrame.

        Args:
            records: List of dicts with 'period', 'field',
                     'crude_bopd', 'ngl_bopd' keys.

        Returns:
            DataFrame with columns: period, field, crude_bopd, ngl_bopd, and
            their unit (bbl/d) in ``attrs["units"]``.
            Empty DataFrame (same columns) if records is empty. A rate that
            is absent or null stays unknown (NaN) and is never read as zero.

        Raises:
            ValueError: A period is not a YYYY-MM month, a field name is
                missing, or a rate is negative, infinite or not a number.
        """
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

        frame = pd.DataFrame(rows, columns=self._REQUIRED_COLS)
        frame.attrs["units"] = dict(self.UNITS)
        return frame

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
            DataFrame with columns: field, year, months, crude_bbl, ngl_bbl,
            and their units in ``attrs["units"]`` (``ALASKA_ANNUAL_UNITS``).
            ``months`` is the number of months supplied, so a total below 12
            months is visible as a part year. An unknown rate in any supplied
            month makes that total unknown (NaN).

        Raises:
            ValueError: A field has two rows for one month.
        """
        columns = ["field", "year", "months", "crude_bbl", "ngl_bbl"]
        if df.empty:
            empty = pd.DataFrame(columns=columns)
            empty.attrs["units"] = dict(ALASKA_ANNUAL_UNITS)
            return empty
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
        totals = (
            volumes.groupby(["field", "year"])
            .agg(lambda values: values.sum(min_count=len(values)))
            .reset_index()
        )
        totals.attrs["units"] = dict(ALASKA_ANNUAL_UNITS)
        return totals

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
