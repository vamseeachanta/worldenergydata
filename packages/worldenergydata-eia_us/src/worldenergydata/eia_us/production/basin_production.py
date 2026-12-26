"""DPR (Drilling Productivity Report) basin-level production loader.

Covers the seven EIA DPR regions:
  Permian, Bakken, Eagle Ford, DJ Basin (Niobrara),
  Appalachian, Haynesville, Anadarko

Each region has monthly data for:
  - Rig count
  - New well IP (initial production) in bopd
  - Legacy decline in bopd (negative — represents aggregate output loss
    from all previously drilled wells)
  - Total production in bopd

Units. EIA published the DPR tables with oil production in barrels per day
and rigs as a count (Drilling Productivity Report, discontinued in 2024 and
folded into the Short-Term Energy Outlook):
https://www.eia.gov/petroleum/drilling/
This loader takes and returns those units unchanged: bbl/d for every
production column and rigs for ``rig_count``. ``BASIN_UNITS`` is the one
definition; every loaded frame carries it as ``frame.attrs["units"]``. The
DPR workbook was not retrieved for this change, so the live column labels
are not confirmed here (#1605).
"""

import logging
from dataclasses import dataclass
from typing import Any, ClassVar, Dict, List

import pandas as pd

from ._inputs import parse_label, parse_month, parse_quantity

logger = logging.getLogger(__name__)

# EIA DPR region names
DPR_BASINS: List[str] = [
    "Permian",
    "Bakken",
    "Eagle Ford",
    "DJ Basin",
    "Appalachian",
    "Haynesville",
    "Anadarko",
]

# Unit of each quantity column (see the module docstring for the EIA source).
BASIN_UNITS: Dict[str, str] = {
    "rig_count": "rigs",
    "new_well_ip_bopd": "bbl/d",
    "legacy_decline_bopd": "bbl/d",
    "total_production_bopd": "bbl/d",
}


@dataclass
class BasinRecord:
    """Single monthly DPR record for one basin."""

    period: str
    basin: str
    rig_count: float
    new_well_ip_bopd: float
    legacy_decline_bopd: float  # Always <= 0
    total_production_bopd: float

    UNITS: ClassVar[Dict[str, str]] = BASIN_UNITS

    @property
    def net_change_bopd(self) -> float:
        """Net monthly production change = new well additions + legacy decline."""
        return self.new_well_ip_bopd + self.legacy_decline_bopd


class BasinProductionLoader:
    """Load and normalise EIA DPR basin-level production data."""

    _REQUIRED_COLS = [
        "period",
        "basin",
        "rig_count",
        "new_well_ip_bopd",
        "legacy_decline_bopd",
        "total_production_bopd",
    ]
    UNITS: ClassVar[Dict[str, str]] = BASIN_UNITS

    def load(self, records: List[Dict[str, Any]]) -> pd.DataFrame:
        """Convert raw DPR records to normalised basin production DataFrame.

        Args:
            records: List of dicts with DPR field names.

        Returns:
            DataFrame with columns matching _REQUIRED_COLS, and the unit of
            each quantity column in ``attrs["units"]`` (``BASIN_UNITS``).
            Empty DataFrame (same columns) if records is empty. A number that
            is absent or null stays unknown (NaN) and is never read as zero.

        Raises:
            ValueError: A period is not a YYYY-MM month, a basin name is
                missing, or a number is infinite or not numeric. Only the
                legacy decline may be negative.
        """
        rows = []
        for rec in records:
            rows.append(
                {
                    "period": parse_month(rec),
                    "basin": parse_label(rec, "basin"),
                    "rig_count": parse_quantity(rec, "rig_count"),
                    "new_well_ip_bopd": parse_quantity(rec, "new_well_ip_bopd"),
                    "legacy_decline_bopd": parse_quantity(
                        rec, "legacy_decline_bopd", allow_negative=True
                    ),
                    "total_production_bopd": parse_quantity(
                        rec, "total_production_bopd"
                    ),
                }
            )

        frame = pd.DataFrame(rows, columns=self._REQUIRED_COLS)
        frame.attrs["units"] = dict(self.UNITS)
        return frame

    def filter_basin(self, df: pd.DataFrame, basin: str) -> pd.DataFrame:
        """Return rows for a specific basin (exact match)."""
        return df[df["basin"] == basin].copy()

    def filter_period(self, df: pd.DataFrame, period: str) -> pd.DataFrame:
        """Return rows for a specific YYYY-MM period."""
        return df[df["period"] == period].copy()

    def to_records(self, df: pd.DataFrame) -> List[BasinRecord]:
        """Convert DataFrame rows to BasinRecord dataclass instances."""
        result = []
        for _, row in df.iterrows():
            result.append(
                BasinRecord(
                    period=row["period"],
                    basin=row["basin"],
                    rig_count=row["rig_count"],
                    new_well_ip_bopd=row["new_well_ip_bopd"],
                    legacy_decline_bopd=row["legacy_decline_bopd"],
                    total_production_bopd=row["total_production_bopd"],
                )
            )
        return result
