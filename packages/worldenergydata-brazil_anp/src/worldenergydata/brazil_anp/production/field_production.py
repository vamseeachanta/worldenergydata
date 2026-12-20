"""Aggregate well-level records to field-level production."""

import logging
from typing import Dict

import pandas as pd

logger = logging.getLogger(__name__)


class FieldProductionAggregator:
    """Aggregate well records into field-month totals."""

    def aggregate(self, well_df: pd.DataFrame) -> pd.DataFrame:
        if well_df.empty:
            return pd.DataFrame(
                columns=[
                    "field",
                    "date",
                    "oil_bbl",
                    "condensate_bbl",
                    "gas_mcf",
                    "gas_m3",
                    "water_bbl",
                    "oil_bbl_per_day",
                    "well_count",
                    "water_cut",
                ]
            )

        numeric_cols = [
            "oil_bbl",
            "condensate_bbl",
            "gas_mcf",
            "gas_m3",
            "water_bbl",
            "oil_bbl_per_day",
        ]
        numeric_cols = [col for col in numeric_cols if col in well_df.columns]
        grouped = well_df.groupby(["field", "date"])

        # A month where no well reports a stream is unknown, not zero.
        agg = grouped[numeric_cols].sum(min_count=1).reset_index()
        agg["well_count"] = grouped["well"].nunique().values

        total_liquid = agg["oil_bbl"] + agg["water_bbl"]
        # No liquid gives a water cut of 0; an unknown or negative total gives none.
        divisor = total_liquid.mask(total_liquid == 0, 1.0).where(total_liquid >= 0)
        agg["water_cut"] = agg["water_bbl"] / divisor

        return agg

    def get_field_summary(self, agg_df: pd.DataFrame, field_name: str) -> Dict:
        """Summarize observed field-month rows, including recorded zeros.

        Raises:
            ValueError: If no observations match ``field_name``, including when
                the aggregate is empty. Missing observations cannot establish
                zero production.
        """
        field_data = agg_df[agg_df["field"] == field_name]
        if field_data.empty:
            raise ValueError(f"No production records for field {field_name!r}")

        oil = field_data["oil_bbl"]
        reported = int(oil.notna().sum())
        return {
            # Unknown months are left out of the total and counted; with no
            # reported month the total is NaN, not 0 (PRO-123).
            "total_oil_bbl": oil.sum(min_count=1),
            "oil_months_reported": reported,
            "oil_months_missing": len(field_data) - reported,
            "avg_daily_rate": field_data["oil_bbl_per_day"].mean(),
            "max_water_cut": field_data["water_cut"].max(),
            "total_months": len(field_data),
            "peak_oil_bbl": field_data["oil_bbl"].max(),
        }
