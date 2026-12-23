"""HSE Risk Index Data Assembler.

Loads incident data from multiple regulatory sources (BSEE, OSHA,
Marine Safety, PHMSA, EPA TRI), classifies each record using the
unified activity taxonomy, and aggregates per-activity metrics for
downstream risk scoring.

Usage:
    assembler = DataAssembler()
    sources = {
        "bsee": bsee_df,
        "osha": osha_df,
        "marine_safety": marine_df,
        "phmsa": phmsa_df,
        "epa_tri": tri_df,
    }
    metrics = assembler.assemble(sources)
"""

from __future__ import annotations

import logging
import numbers
import re
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd

from worldenergydata.safety_analysis.taxonomy.incident_classifier import (
    IncidentClassifier,
)

logger = logging.getLogger(__name__)

VALID_SOURCES = frozenset({"bsee", "osha", "marine_safety", "phmsa", "epa_tri"})

# Output columns for the assembled metrics DataFrame
OUTPUT_COLUMNS = [
    "activity_code",
    "activity_name",
    "total_incidents",
    "fatalities",
    "injuries",
    "fatality_rate",
    "injury_rate",
    "tri_carcinogen_lbs",
    "inc_rate",
    "confidence",
    "sources",
    "weighted_incident_count",
]


def _strict_numeric(values: pd.Series, label: str) -> pd.Series:
    """Return numbers, NaN where blank; raise on text that is not a number.

    ``pd.to_numeric(errors="coerce")`` turned text such as ``"1,234"`` or
    ``"n/a"`` into NaN, which the totals then counted as zero. No source read
    here documents thousands separators, so such text is refused, with the
    number of values, rather than guessed (issue #2511).
    """
    text = values.astype("string").str.strip()
    blank = values.isna() | text.eq("").fillna(True)
    # Blanks are masked again after conversion: to_numeric reads a datetime
    # column as its int64 nanoseconds, so NaT would become -2**63, not NaN.
    numbers = pd.to_numeric(values.where(~blank), errors="coerce").mask(blank)
    bad = ~blank & numbers.isna()
    if bad.any():
        raise ValueError(
            f"{label}: {int(bad.sum())} of {len(values)} values are not numbers "
            "(thousands separators and text are not read)"
        )
    return numbers


# Plain decimal text only: ASCII digits, optional sign, point and exponent.
# Decimal() alone would also take "1_000", "NaN", "Infinity" and non-ASCII
# digits, none of which is a count written by a source.
_COUNT_TEXT = re.compile(
    r"(?P<sign>[+-]?)(?P<mantissa>[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[eE](?P<exp_sign>[+-]?)[0-9]+)?"
)
# Conversion safeguard, the same for every input type: a nonzero count of
# 10**100 or more (more than 100 digits) is refused before it is built as an
# int, so text such as "1e999999999" cannot make int() allocate a billion
# digits. Zero written with any exponent ("0e100") is zero and is accepted.
_COUNT_LIMIT = 10**100
_COUNT_MAX_DIGITS = 100


def _whole_or_reason(value: Any) -> Union[int, str]:
    """Return a non-negative whole count as an exact ``int``, else a reason.

    The reason is one of "blank", "not_number", "not_whole" or "too_large".
    Every check runs on the value as given, before any narrowing conversion.
    """
    if value is None or value is pd.NA or value is pd.NaT:
        return "blank"
    if isinstance(value, (bool, np.bool_)):
        return "not_number"
    # np.timedelta64 subclasses np.signedinteger, so it passes
    # isinstance(value, numbers.Integral) and int() gives its tick count
    # (one day in ns = 86,400,000,000,000). Refuse it, and np.datetime64,
    # before the integer branch.
    if isinstance(value, (np.timedelta64, np.datetime64)):
        return "not_number"
    if isinstance(value, numbers.Integral):
        value = int(value)
        if value < 0:
            return "not_whole"
        return "too_large" if value >= _COUNT_LIMIT else value
    if isinstance(value, (float, np.floating)):
        # Checked in the value's own dtype: float(np.longdouble(1) + eps)
        # rounds to 1.0, so converting first would hide the fraction.
        if np.isnan(value):
            return "blank"
        if not np.isfinite(value) or value < 0:
            return "not_whole"
        numerator, denominator = value.as_integer_ratio()  # exact in any dtype
        if denominator != 1:
            return "not_whole"
        return "too_large" if numerator >= _COUNT_LIMIT else numerator
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return "blank"
        match = _COUNT_TEXT.fullmatch(text)
        if not match:
            return "not_number"
        if not match["mantissa"].strip("0."):
            return 0  # zero with any sign or exponent
        try:
            value = Decimal(text)
        except InvalidOperation:
            # Exponent beyond what Decimal can hold, e.g. "1e99999999999999999999".
            if match["sign"] == "-" or match["exp_sign"] == "-":
                return "not_whole"
            return "too_large"
    elif not isinstance(value, Decimal):
        # Timestamps, timedeltas, dates and other objects in an object column.
        return "not_number"

    if not value.is_finite() or value < 0:
        return "not_whole"
    if value.is_zero():
        return 0
    if value.adjusted() >= _COUNT_MAX_DIGITS:
        return "too_large"
    if value != value.to_integral_value():
        return "not_whole"
    return int(value)


def _exact_count_total(values: pd.Series, label: str) -> int:
    """Return the exact total of a column of whole, non-negative counts.

    Each value is checked as written and summed as a Python ``int``, so the
    total neither rounds nor wraps (issue #2511, after-merge read of #2628):

    - ``pd.to_numeric`` rounded text first: "1.00000000000000001" became 1
      and "-1e-400" became 0, so both passed the whole and sign checks.
      Text is now read with ``Decimal``, exactly.
    - ``Series.sum`` added in the column's own type: 2,049 float16 ones
      summed to 2,048, and two int64 counts of 2**62 summed to -2**63
      (exact total 2**63).
    - ``pd.to_numeric`` read a datetime as its int64 nanoseconds (one day
      became 86,400,000,000,000 counts). Dates, durations (also a NumPy
      ``timedelta64`` inside an object column) and booleans are refused.
    - NumPy floats are checked in their own dtype, not after ``float()``.

    Raises ValueError on a blank, text that is not a number, a value that is
    fractional, negative or not finite, a nonzero value of 10**100 or more,
    or a date, duration or boolean.
    """
    dtype = values.dtype
    if (
        pd.api.types.is_datetime64_any_dtype(dtype)
        or pd.api.types.is_timedelta64_dtype(dtype)
        or isinstance(dtype, pd.PeriodDtype)
        or pd.api.types.is_bool_dtype(dtype)
    ):
        raise ValueError(
            f"{label}: column holds {dtype} values; dates, durations and "
            "true/false flags are not counts"
        )

    reasons = {"blank": 0, "not_number": 0, "not_whole": 0, "too_large": 0}
    total = 0
    for value in values.tolist():
        result = _whole_or_reason(value)
        if isinstance(result, str):
            reasons[result] += 1
        else:
            total += result

    n = len(values)
    if reasons["blank"]:
        raise ValueError(
            f"{label}: {reasons['blank']} of {n} counts are blank; "
            "the INC rate cannot be computed with unknown counts"
        )
    if reasons["not_number"]:
        raise ValueError(
            f"{label}: {reasons['not_number']} of {n} values are not numbers "
            "(thousands separators, text, dates, durations and true/false "
            "are not read)"
        )
    if reasons["not_whole"]:
        raise ValueError(
            f"{label}: {reasons['not_whole']} of {n} counts are not whole "
            "numbers of zero or more"
        )
    if reasons["too_large"]:
        raise ValueError(
            f"{label}: {reasons['too_large']} of {n} counts have more than "
            f"{_COUNT_MAX_DIGITS} digits (10**100 or more)"
        )
    return total


class DataAssembler:
    """Loads and aggregates HSE data from multiple sources for risk scoring.

    The assembler takes pre-loaded DataFrames keyed by source name,
    classifies each record via the IncidentClassifier, and produces
    a single DataFrame with one row per activity containing aggregated
    metrics (fatalities, injuries, rates, etc.).

    Class Attributes:
        SOURCE_WEIGHTS: Reliability weights per data source.
        MINIMUM_INCIDENT_THRESHOLD: Below this count, confidence is "low".
    """

    SOURCE_WEIGHTS: Dict[str, float] = {
        "bsee": 0.30,
        "marine_safety": 0.25,
        "osha": 0.20,
        "phmsa": 0.15,
        "epa_tri": 0.10,
    }

    MINIMUM_INCIDENT_THRESHOLD: int = 10

    # Confidence thresholds for classification quality
    _HIGH_CONFIDENCE_THRESHOLD: float = 0.70
    _MEDIUM_CONFIDENCE_THRESHOLD: float = 0.40

    def __init__(self, classifier: Optional[IncidentClassifier] = None) -> None:
        self.classifier = classifier or IncidentClassifier()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def assemble(self, sources: Dict[str, pd.DataFrame]) -> pd.DataFrame:
        """Classify incidents from all sources and aggregate per activity.

        Args:
            sources: Mapping of source name to DataFrame. Valid source
                names: bsee, osha, marine_safety, phmsa, epa_tri.

        Returns:
            DataFrame with one row per activity and columns defined in
            OUTPUT_COLUMNS.

        Raises:
            ValueError: If an unrecognized source key is provided.
        """
        # Validate source keys
        for key in sources:
            if key not in VALID_SOURCES:
                raise ValueError(
                    f"Unknown source '{key}'. Valid: {sorted(VALID_SOURCES)}"
                )

        classified_frames: List[pd.DataFrame] = []
        for source_name, df in sources.items():
            if df is None:
                raise TypeError(f"Source '{source_name}' DataFrame is None")
            if len(df) == 0:
                continue
            classified = self._classify_source(df, source_name)
            classified_frames.append(classified)

        if not classified_frames:
            return self._empty_result()

        combined = pd.concat(classified_frames, ignore_index=True)
        return self._aggregate_metrics(combined)

    def compute_inc_rate(
        self,
        incs_df: pd.DataFrame,
        inspections_df: pd.DataFrame,
    ) -> float:
        """Compute INC (incident of non-compliance) rate from BSEE data.

        INC rate = (WARNING_INCS + COMP_SHUTIN_INCS) / total_inspections

        Args:
            incs_df: BSEE INCs DataFrame with WARNING_INCS and
                COMP_SHUTIN_INCS columns.
            inspections_df: BSEE inspections DataFrame (one row per
                inspection event).

        Returns:
            INC rate as a float. Returns 0.0 if no inspections exist.

        Raises:
            ValueError: a count column is absent, or a count is blank, text
                that is not a number, fractional, negative, a date, a
                duration or true/false. ``sum`` skipped blanks and joined
                text counts ("0","1","2" read as 12), so the rate was wrong
                without a message (issue #2511). Counts are checked as
                written and totalled as Python ints (see
                ``_exact_count_total``), so the total neither rounds nor wraps.
        """
        total_inspections = len(inspections_df)
        if total_inspections == 0:
            return 0.0

        total_violations = 0
        for column in ("WARNING_INCS", "COMP_SHUTIN_INCS"):
            if column not in incs_df.columns:
                raise ValueError(f"{column}: column missing from the INCs table")
            total_violations += _exact_count_total(incs_df[column], column)

        return total_violations / total_inspections

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------

    def _classify_source(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """Classify each record in a DataFrame and add activity columns.

        Iterates rows, passes each as a dict to the classifier, and
        appends the classification result columns.

        Args:
            df: Source DataFrame with source-specific columns.
            source: Source identifier for the classifier.

        Returns:
            Copy of the DataFrame with added columns: activity,
            activity_name, subactivity, classification_confidence, source.
        """
        result = df.copy()

        activities: List[str] = []
        activity_names: List[str] = []
        subactivities: List[str] = []
        confidences: List[float] = []

        for _, row in df.iterrows():
            record = row.to_dict()
            # Normalize source-specific fields for the classifier
            record = self._normalize_record(record, source)
            classification = self.classifier.classify(record, source)
            activities.append(classification.activity)
            activity_names.append(classification.activity_name)
            subactivities.append(classification.subactivity)
            confidences.append(classification.confidence)

        result["activity"] = activities
        result["activity_name"] = activity_names
        result["subactivity"] = subactivities
        result["classification_confidence"] = confidences
        result["source"] = source

        # Ensure fatalities and injuries columns exist
        if "fatalities" not in result.columns:
            result["fatalities"] = 0
        if "injuries" not in result.columns:
            result["injuries"] = 0

        # For EPA TRI: compute carcinogen release column
        if source == "epa_tri":
            result["_tri_carcinogen_lbs"] = self._compute_tri_carcinogen(df)
        else:
            result["_tri_carcinogen_lbs"] = 0.0

        return result

    def _normalize_record(self, record: Dict[str, Any], source: str) -> Dict[str, Any]:
        """Normalize source-specific field names for the classifier.

        The classifier expects certain field names depending on the
        source. This method ensures the record has the expected keys.
        """
        if source == "phmsa":
            # Map PHMSA columns to what the classifier expects
            if "MAP_EIGHT_CAUSE" in record and "cause_category" not in record:
                record["cause_category"] = record["MAP_EIGHT_CAUSE"]
            if "MAP_EIGHT_SUBCAUSE" in record and "subcause" not in record:
                record["subcause"] = record["MAP_EIGHT_SUBCAUSE"]
            if "CAUSE" in record and "cause_category" not in record:
                record["cause_category"] = record["CAUSE"]
        elif source == "epa_tri":
            # Map EPA TRI columns to what the classifier expects
            if "chemical" in record and "chemical_name" not in record:
                record["chemical_name"] = record["chemical"]
        elif (
            source == "marine_safety"
            and "incident_type" not in record
            and "INCIDENT_TYPE" not in record
        ):
            # Map alternate incident type column names
            for key in ("type", "TYPE"):
                if key in record:
                    record["incident_type"] = record[key]
                    break
        return record

    @staticmethod
    def _compute_tri_carcinogen(df: pd.DataFrame) -> pd.Series:
        """Compute per-record carcinogen release amounts for EPA TRI data.

        Returns the on-site release total for records where carcinogen
        is YES, and 0.0 otherwise.
        """
        carcinogen_col = None
        for col_name in ("carcinogen", "CARCINOGEN", "Carcinogen"):
            if col_name in df.columns:
                carcinogen_col = col_name
                break

        release_col = None
        for col_name in (
            "on-site release total",
            "ON-SITE RELEASE TOTAL",
            "on_site_release_total",
        ):
            if col_name in df.columns:
                release_col = col_name
                break

        if carcinogen_col is None or release_col is None:
            return pd.Series(0.0, index=df.index)

        is_carcinogen = df[carcinogen_col].astype(str).str.upper() == "YES"
        release_amounts = _strict_numeric(df[release_col], release_col).fillna(0.0)
        return release_amounts.where(is_carcinogen, 0.0)

    # ------------------------------------------------------------------
    # Aggregation
    # ------------------------------------------------------------------

    def _aggregate_metrics(self, classified: pd.DataFrame) -> pd.DataFrame:
        """Aggregate per-activity metrics from classified records.

        Groups by activity_code and computes:
        - total_incidents, fatalities, injuries
        - fatality_rate, injury_rate
        - tri_carcinogen_lbs
        - weighted_incident_count (source-weight adjusted)
        - confidence (based on count and classification quality)
        - sources (list of contributing sources)

        Args:
            classified: Classified records with activity and source columns.

        Returns:
            DataFrame with one row per activity_code.
        """
        # Ensure numeric types. A blank count is unknown: it adds nothing to the
        # total and is counted per activity in ``attrs["casualties_unknown"]``.
        # Text that is not a number raises instead of counting as zero.
        unknown: Dict[str, pd.Series] = {}
        for column in ("fatalities", "injuries"):
            numbers = _strict_numeric(classified[column], column)
            unknown[column] = numbers.isna()
            classified[column] = numbers.fillna(0)

        # Compute per-record weight based on source
        classified["_weight"] = classified["source"].map(self.SOURCE_WEIGHTS)

        grouped = classified.groupby("activity", sort=False)

        rows: List[Dict[str, Any]] = []
        for activity_code, group in grouped:
            total = len(group)
            fatalities = int(group["fatalities"].sum())
            injuries = int(group["injuries"].sum())
            fatality_rate = fatalities / total if total > 0 else 0.0
            injury_rate = injuries / total if total > 0 else 0.0

            tri_lbs = float(group["_tri_carcinogen_lbs"].sum())

            # Source-weighted incident count
            weighted = float(group["_weight"].sum())

            # Average classification confidence
            avg_conf = float(group["classification_confidence"].mean())

            # Contributing sources
            source_list = sorted(group["source"].unique().tolist())

            # Activity name from first occurrence
            activity_name = group["activity_name"].iloc[0]

            # Confidence level
            confidence = self._compute_confidence(
                pd.Series(
                    {
                        "total_incidents": total,
                        "avg_classification_confidence": avg_conf,
                    }
                )
            )

            rows.append(
                {
                    "activity_code": activity_code,
                    "activity_name": activity_name,
                    "total_incidents": total,
                    "fatalities": fatalities,
                    "injuries": injuries,
                    "fatality_rate": fatality_rate,
                    "injury_rate": injury_rate,
                    "tri_carcinogen_lbs": tri_lbs,
                    "inc_rate": 0.0,  # Populated externally via compute_inc_rate
                    "confidence": confidence,
                    "sources": source_list,
                    "weighted_incident_count": weighted,
                }
            )

        result = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
        result.attrs["casualties_unknown"] = {
            column: {
                str(code): int(count)
                for code, count in mask.groupby(classified["activity"], sort=False)
                .sum()
                .items()
                if count
            }
            for column, mask in unknown.items()
        }
        return result

    def _compute_confidence(self, activity_data: pd.Series) -> str:
        """Return confidence level based on incident count and quality.

        Logic:
            - "low" if total_incidents < MINIMUM_INCIDENT_THRESHOLD
            - "high" if total_incidents >= threshold AND avg classification
              confidence >= HIGH_CONFIDENCE_THRESHOLD
            - "medium" otherwise

        Args:
            activity_data: Series with 'total_incidents' and
                'avg_classification_confidence' keys.

        Returns:
            One of "high", "medium", "low".
        """
        count = activity_data.get("total_incidents", 0)
        avg_conf = activity_data.get("avg_classification_confidence", 0.0)

        if count < self.MINIMUM_INCIDENT_THRESHOLD:
            return "low"
        if avg_conf >= self._HIGH_CONFIDENCE_THRESHOLD:
            return "high"
        return "medium"

    @staticmethod
    def _empty_result() -> pd.DataFrame:
        """Return an empty DataFrame with the correct output schema."""
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    # ------------------------------------------------------------------
    # Static file loaders
    # ------------------------------------------------------------------

    @staticmethod
    def load_bsee_incidents(path: Union[str, Path]) -> pd.DataFrame:
        """Load BSEE accident investigation data from pipe-delimited file.

        Args:
            path: Path to mv_acc_investigations.txt

        Returns:
            DataFrame with BSEE incident columns. Adds fatalities and
            injuries columns derived from ACCIDENT_TYPE.
        """
        path = Path(path)
        df = pd.read_csv(path, sep="|", dtype=str)
        # Strip whitespace from column names
        df.columns = df.columns.str.strip().str.strip('"')
        # Strip whitespace from string values
        for col in df.select_dtypes(include="object"):
            df[col] = df[col].str.strip()

        # Derive fatalities and injuries from ACCIDENT_TYPE
        acc_type = df.get("ACCIDENT_TYPE", pd.Series(dtype=str))
        acc_lower = acc_type.str.lower().fillna("")
        df["fatalities"] = acc_lower.str.contains("fatality").astype(int)
        df["injuries"] = (
            acc_lower.str.contains("injury")
            | acc_lower.str.contains("lta")
            | acc_lower.str.contains("rw/jt")
        ).astype(int)

        logger.info("Loaded %d BSEE incidents from %s", len(df), path)
        return df

    @staticmethod
    def load_osha_accidents(
        accident_path: Union[str, Path],
        injury_path: Optional[Union[str, Path]] = None,
    ) -> pd.DataFrame:
        """Load OSHA accident data, optionally joining injury details.

        Args:
            accident_path: Path to osha_accident.csv
            injury_path: Optional path to osha_accident_injury.csv

        Returns:
            DataFrame with OSHA accident columns. If injury_path
            is provided, joins injury counts per summary_nr.
        """
        accident_path = Path(accident_path)
        df = pd.read_csv(accident_path, dtype=str, low_memory=False)
        if injury_path is not None:
            # A repeated accident would repeat its injuries in the join below
            # and count the accident twice.
            repeated = int(df["summary_nr"].duplicated().sum())
            if repeated:
                raise ValueError(
                    f"{accident_path.name}: {repeated} repeated summary_nr values; "
                    "each accident must appear once"
                )

        # Derive fatalities from fatality flag
        df["fatalities"] = (df.get("fatality", "").fillna("") == "X").astype(int)

        if injury_path is not None:
            injury_path = Path(injury_path)
            inj_df = pd.read_csv(injury_path, dtype=str, low_memory=False)
            # Count injuries per summary_nr
            injury_counts = (
                inj_df.groupby("summary_nr").size().reset_index(name="injuries")
            )
            df = df.merge(injury_counts, on="summary_nr", how="left")
            df["injuries"] = df["injuries"].fillna(0).astype(int)
            # Injury rows without a matching accident (or without summary_nr)
            # cannot be placed; count them beside the result.
            unmatched = int(len(inj_df) - df["injuries"].sum())
            df.attrs["injury_rows_unmatched"] = unmatched
            if unmatched:
                logger.warning(
                    "%d of %d OSHA injury rows have no matching accident; "
                    "left out of the injury counts",
                    unmatched,
                    len(inj_df),
                )
        else:
            df["injuries"] = 0

        logger.info("Loaded %d OSHA accidents from %s", len(df), accident_path)
        return df

    @staticmethod
    def load_marine_incidents(db_path: Union[str, Path]) -> pd.DataFrame:
        """Load marine safety incidents from SQLite database.

        Args:
            db_path: Path to marine_safety.db

        Returns:
            DataFrame with marine incident columns.
        """
        db_path = Path(db_path)
        conn = sqlite3.connect(str(db_path))
        try:
            df = pd.read_sql_query(
                "SELECT * FROM incidents",
                conn,
            )
        finally:
            conn.close()

        logger.info("Loaded %d marine incidents from %s", len(df), db_path)
        return df

    @staticmethod
    def load_phmsa_incidents(directory: Union[str, Path]) -> pd.DataFrame:
        """Load PHMSA pipeline incident data from Excel files.

        Reads all .xlsx files in the directory, looking for data sheets
        (sheets that are not field definition sheets).

        Args:
            directory: Path to directory containing PHMSA Excel files.

        Returns:
            Concatenated DataFrame with PHMSA incident columns.
        """
        directory = Path(directory)
        frames: List[pd.DataFrame] = []
        unreadable: List[str] = []

        for xlsx_path in sorted(directory.glob("*.xlsx")):
            try:
                xls = pd.ExcelFile(xlsx_path)
                # Find the data sheet (not the fields/dictionary sheet)
                data_sheets = [
                    s
                    for s in xls.sheet_names
                    if "field" not in s.lower() and "dict" not in s.lower()
                ]
                for sheet in data_sheets:
                    df = pd.read_excel(xls, sheet_name=sheet)
                    if len(df) > 0:
                        frames.append(df)
            except Exception:
                logger.warning(
                    "Failed to read PHMSA file: %s", xlsx_path, exc_info=True
                )
                unreadable.append(xlsx_path.name)

        if not frames:
            empty = pd.DataFrame()
            empty.attrs["files_unreadable"] = unreadable
            return empty

        combined = pd.concat(frames, ignore_index=True)

        # Normalize fatality/injury columns
        for src, dst in [("FATAL", "fatalities"), ("INJURE", "injuries")]:
            if src in combined.columns:
                # A blank count stays unknown (NaN); text raises.
                combined[dst] = _strict_numeric(combined[src], src)
            elif dst not in combined.columns:
                combined[dst] = 0

        # Rows of files that could not be read are absent; name the files.
        combined.attrs["files_unreadable"] = unreadable
        logger.info("Loaded %d PHMSA incidents from %s", len(combined), directory)
        return combined

    @staticmethod
    def load_epa_tri(path: Union[str, Path]) -> pd.DataFrame:
        """Load EPA TRI chemical release data.

        Args:
            path: Path to the combined TRI CSV file.

        Returns:
            DataFrame with TRI release columns.
        """
        path = Path(path)
        df = pd.read_csv(path, dtype=str, low_memory=False)

        # TRI records do not have fatalities/injuries
        df["fatalities"] = 0
        df["injuries"] = 0

        # Ensure release total is numeric
        for col_name in ("on-site release total", "ON-SITE RELEASE TOTAL"):
            if col_name in df.columns:
                df[col_name] = _strict_numeric(df[col_name], col_name).fillna(0.0)

        logger.info("Loaded %d EPA TRI records from %s", len(df), path)
        return df
