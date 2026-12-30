"""Output normalizer — validates schema and fills coverage gaps.

The normalizer is the final step before a ProductionResult is returned to
callers.  It:

1. Verifies that every required column is present.
2. Casts numeric columns to ``float64``.
3. Fills missing (year, month) pairs per field with ``NaN`` rows so that
   callers can distinguish *no data* from *zero production*.
4. Builds the per-field summary DataFrame (peak, cumulative, avg_monthly).
5. Reports coverage gaps as a list of dicts.
"""

from __future__ import annotations

import logging
from typing import List

import pandas as pd

from worldenergydata.production.unified.query import STANDARD_COLUMNS

logger = logging.getLogger(__name__)

_NUMERIC_COLS = ("oil_bbl", "gas_mcf", "water_bbl", "condensate_bbl")
_REQUIRED_COLUMNS = set(STANDARD_COLUMNS)


class Normalizer:
    """Validate and normalise the merged production DataFrame."""

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def validate(self, df: pd.DataFrame) -> None:
        """Raise ``ValueError`` if required columns are missing.

        Args:
            df: Merged DataFrame from all adapters.

        Raises:
            ValueError: When one or more standard columns are absent.
        """
        present = set(df.columns)
        missing = _REQUIRED_COLUMNS - present
        if missing:
            raise ValueError(
                f"DataFrame is missing required columns: {sorted(missing)}"
            )

    def normalize(self, df: pd.DataFrame) -> pd.DataFrame:
        """Cast numeric columns and add missing rows as NaN.

        The function does *not* mutate the input; it returns a new
        DataFrame.

        Args:
            df: Merged adapter output that has passed ``validate()``.

        Returns:
            Normalised DataFrame sorted by region / field_name / year / month.
            Unparseable values, rows without a region or field name, and
            repeated field-months are counted in ``out.attrs["row_issues"]``.
        """
        if df.empty:
            out = df.copy()
            out.attrs["row_issues"] = []
            return out

        out = df.copy()
        issues: List[dict] = []

        for col in _NUMERIC_COLS:
            original = out[col]
            values = pd.to_numeric(original, errors="coerce").astype("float64")
            text = original.map(lambda v: v.strip() if isinstance(v, str) else v)
            unparsed = values.isna() & ~(text.isna() | text.eq(""))
            if unparsed.any():
                issues.append(
                    {
                        "kind": "unparsed_value",
                        "column": col,
                        "rows": int(unparsed.sum()),
                        "reason": "value is not a number (e.g. thousands "
                        "separator); left NaN and excluded from totals",
                    }
                )
            out[col] = values

        missing_key = out[["region", "field_name"]].isna().any(axis=1)
        if missing_key.any():
            issues.append(
                {
                    "kind": "missing_key",
                    "column": "region/field_name",
                    "rows": int(missing_key.sum()),
                    "oil_bbl": float(out.loc[missing_key, "oil_bbl"].sum()),
                    "reason": "no region or field name; excluded from summary",
                }
            )

        keys = ["region", "field_name", "year", "month", "source"]
        duplicated = out.duplicated(keys, keep="first") & ~missing_key
        if duplicated.any():
            issues.append(
                {
                    "kind": "duplicate_row",
                    "column": "/".join(keys),
                    "rows": int(duplicated.sum()),
                    "oil_bbl": float(out.loc[duplicated, "oil_bbl"].sum()),
                    "reason": "repeated field-month from one source; counted "
                    "twice in summary totals",
                }
            )

        for issue in issues:
            logger.warning("Production rows flagged: %s", issue)

        out = out.sort_values(["region", "field_name", "year", "month"]).reset_index(
            drop=True
        )
        out.attrs["row_issues"] = issues

        return out

    def build_summary(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute per-field aggregate statistics.

        Args:
            df: Normalised production DataFrame.

        Returns:
            DataFrame indexed by ``(region, field_name)`` with columns:
            ``peak_rate``, ``cumulative_oil_bbl``, ``avg_monthly_oil_bbl``,
            ``total_months``.
        """
        if df.empty:
            return pd.DataFrame(
                columns=[
                    "region",
                    "field_name",
                    "peak_rate",
                    "cumulative_oil_bbl",
                    "avg_monthly_oil_bbl",
                    "total_months",
                ]
            )

        grouped = df.groupby(["region", "field_name"])

        summary = pd.DataFrame(
            {
                "peak_rate": grouped["oil_bbl"].max(),
                "cumulative_oil_bbl": grouped["oil_bbl"].sum(),
                "avg_monthly_oil_bbl": grouped["oil_bbl"].mean(),
                "total_months": grouped["oil_bbl"].count(),
            }
        ).reset_index()

        return summary

    def find_coverage_gaps(self, df: pd.DataFrame) -> List[dict]:
        """Identify fields with gaps in their monthly time-series.

        A gap is defined as a missing (year, month) pair within the
        field's production period.  A month whose volumes are all NaN
        counts as missing; repeated rows for a month count once.

        Args:
            df: Normalised production DataFrame.

        Returns:
            List of dicts, one per field that has at least one gap::

                {
                    "region": "ncs",
                    "field_name": "Edvard Grieg",
                    "gap_months": 3,
                }
        """
        if df.empty:
            return []

        gaps: List[dict] = []

        for (region, field), group in df.groupby(["region", "field_name"]):
            # Months on one continuous count, so a year end is not a break
            period = group["year"] * 12 + group["month"]
            volumes = group[[c for c in _NUMERIC_COLS if c in group.columns]]
            reported = period[volumes.notna().any(axis=1)]
            expected_count = int(period.max() - period.min()) + 1
            gap_months = expected_count - int(reported.nunique())

            if gap_months > 0:
                gaps.append(
                    {
                        "region": region,
                        "field_name": field,
                        "gap_months": gap_months,
                    }
                )

        return gaps
