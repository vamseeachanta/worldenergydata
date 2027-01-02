"""
ABOUTME: Data-driven Safety Analysis risk score calibrator using real BSEE HSE incident data.
ABOUTME: SafetyCalibrator.fit(hse_df) -> calibrated risk matrix from incident frequencies.
"""

from __future__ import annotations

import logging
import re
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from numbers import Number
from typing import Optional

import numpy as np
import pandas as pd
from dateutil import parser as _dateutil_parser
from dateutil.parser._parser import _timelex
from dateutil.parser.isoparser import isoparser as _IsoParserBase

from worldenergydata.safety_analysis.skill import (
    _ASSET_MODIFIER,
    _SCENARIO_BASE,
    _VALID_ASSET_TYPES,
    _VALID_SCENARIOS,
    _risk_level_from_score,
)

logger = logging.getLogger(__name__)

# Words pandas reads as the current clock; they state no year.
_CLOCK_WORDS = frozenset({"today", "now", "yesterday", "tomorrow"})
# ISO week date at the start of a value: 2014-W27-1, 2014W271, 2014-W27.
_ISO_WEEK = re.compile(r"\s*([+-]?\d{4})-?W(\d{2})(?:-?(\d))?")
# Free text: fraction digits past the sixth, after seconds (S, SS or HHMMSS).
_FRACTION = re.compile(r"(?<=\d)[.,](\d{7,})")
# ISO fraction of a second inside the time part.
_ISO_FRACTION = re.compile(rb"[.,]([0-9]+)")
# ISO clock: two-digit hours, minutes and seconds, then a fraction, then the
# zone. dateutil reads each field with ``int``, which takes "+1" and " 1".
_ISO_CLOCK = re.compile(rb"[0-9]{2}(?::?[0-9]{2}){0,2}(?:[.,][0-9]+)?(?=[-+Zz]|\Z)")
# ISO offsets: Z, or one sign and unsigned two-digit hours and minutes.
_ISO_ZONE = re.compile(rb"[Zz]|[+-][0-9]{2}(?::?[0-9]{2})?")
# A UTC or GMT name just before a signed offset: "UTC+05:30" means +05:30.
_UTC_PREFIX = re.compile(r"(?<![A-Za-z])(?:UTC|GMT)\s*(?=[+-]\d)")


class _ZoneRecordingResult(_dateutil_parser.parser._result):
    """dateutil's parse result that logs every zone name and offset it sets."""

    def __init__(self):
        object.__setattr__(self, "zone_events", None)
        super().__init__()
        object.__setattr__(self, "zone_events", [])

    def __setattr__(self, name, value):
        if name in ("tzname", "tzoffset") and self.zone_events is not None:
            self.zone_events.append((name, value))
        super().__setattr__(name, value)

    def numeric_zones(self) -> int:
        """Offsets the parser read from digits (+0530, -05:00, +3).

        A zone name sets ``tzname`` then ``tzoffset`` in one step (as does
        the UTC default for a zero offset); a numeric zone sets ``tzoffset``
        alone. dateutil keeps only the last one, so "+0060+0000" reads as UTC.
        """
        events = self.zone_events
        return sum(
            1
            for j, (name, value) in enumerate(events)
            if name == "tzoffset"
            and value is not None
            and not (j and events[j - 1][0] == "tzname" and events[j - 1][1])
        )


class _ZoneRecordingParser(_dateutil_parser.parser):
    """dateutil's free-text parser; ``result`` keeps the last parse result."""

    _result = _ZoneRecordingResult

    def _parse(self, timestr, **kwargs):
        res, skipped = super()._parse(timestr, **kwargs)
        self.result = res
        return res, skipped


class _IsoParser(_IsoParserBase):
    """dateutil's ISO parser that keeps all fraction digits and checks offsets.

    dateutil keeps six fraction digits, so 24:00:00.000000001 passed as
    midnight, and it reads offset digits with ``int``, so +-1:00 and +00-60
    passed. One instance per string: ``fraction`` holds that string's digits.
    """

    def __init__(self):
        super().__init__()
        self.fraction = ""

    def _parse_isotime(self, timestr):
        if _ISO_CLOCK.match(timestr) is None:
            # Not ISO; the free-text parser gets it (and refuses "00:+1:00").
            raise ValueError("Malformed ISO time")
        match = _ISO_FRACTION.search(timestr)
        self.fraction = match.group(1).decode() if match else ""
        components = super()._parse_isotime(timestr)
        if components[0] == 24 and self.fraction.strip("0"):
            raise ValueError("Hour may only be 24 at 24:00:00.000")
        return components

    def _parse_tzstr(self, tzstr, zero_as_utc=True):
        if _ISO_ZONE.fullmatch(tzstr) is None:
            raise ValueError("Malformed ISO time zone offset")
        return super()._parse_tzstr(tzstr, zero_as_utc=zero_as_utc)


# ---------------------------------------------------------------------------
# Mapping: (incident_type, sub_key) -> [(asset_type, scenario), ...]
# ---------------------------------------------------------------------------

HSE_TO_SAFETY_MAP: dict[tuple[str, str], list[tuple[str, str]]] = {
    # equipment_failure rows keyed on lowercase equipment_type
    ("equipment_failure", "bop"): [
        ("wellhead", "overpressure"),
        ("riser", "overpressure"),
    ],
    ("equipment_failure", "crane"): [
        ("platform", "dropped_object"),
        ("vessel", "dropped_object"),
    ],
    ("equipment_failure", "fire_detection"): [
        ("platform", "fire_explosion"),
        ("vessel", "fire_explosion"),
    ],
    ("equipment_failure", "hipps"): [
        ("wellhead", "overpressure"),
        ("platform", "overpressure"),
    ],
    ("equipment_failure", "safety_valve"): [
        ("riser", "overpressure"),
        ("wellhead", "overpressure"),
    ],
    # spill rows keyed on lowercase spill_location keywords
    ("spill", "pipeline"): [
        ("subsea_pipeline", "corrosion"),
        ("subsea_pipeline", "structural"),
    ],
    ("spill", "platform"): [
        ("platform", "corrosion"),
        ("platform", "structural"),
    ],
    # injury rows keyed on lowercase injury_type keywords
    ("injury", "fire"): [
        ("platform", "fire_explosion"),
        ("vessel", "fire_explosion"),
    ],
    ("injury", "structural"): [
        ("platform", "structural"),
        ("vessel", "structural"),
    ],
    ("injury", "dropped_object"): [
        ("platform", "dropped_object"),
        ("vessel", "dropped_object"),
    ],
}

MIN_INCIDENTS_FOR_CALIBRATION = 10

_SEVERITY_WEIGHTS: dict[str, float] = {
    "fatality": 2.0,
    "lost_time": 1.5,
    "recordable": 1.0,
    "near_miss": 0.5,
    "minor": 0.3,
}

_VALID_INCIDENT_TYPES = {"equipment_failure", "spill", "injury", "violation"}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class CalibrationRecord:
    asset_type: str
    scenario: str
    incident_count: int
    incidents_per_year: float
    calibrated_score: float
    confidence: str  # "high" (>=50), "medium" (10-49), "low" (<10 rule-based)
    data_driven: bool


@dataclass
class CalibrationReport:
    total_incidents_used: int
    date_range: tuple[str, str]
    years_covered: float
    records: list[CalibrationRecord] = field(default_factory=list)
    coverage_pct: float = 0.0
    #: Input rows left out of the observation span (#2511): blank or absent
    #: ``incident_date``, and text that is not a date. ``years_covered`` is NaN
    #: (and every ``incidents_per_year`` NaN) when no row has a readable date.
    dates_missing: int = 0
    dates_unreadable: int = 0

    def to_dataframe(self) -> pd.DataFrame:
        """Return DataFrame with calibration record fields."""
        rows = [
            {
                "asset_type": r.asset_type,
                "scenario": r.scenario,
                "incident_count": r.incident_count,
                "incidents_per_year": r.incidents_per_year,
                "calibrated_score": r.calibrated_score,
                "confidence": r.confidence,
                "data_driven": r.data_driven,
            }
            for r in self.records
        ]
        return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Calibrator
# ---------------------------------------------------------------------------


class SafetyCalibrator:
    """
    Calibrates Safety Analysis risk scores from real BSEE HSE incident data.

    Usage::

        df = SafetyCalibrator.synthetic_hse_dataframe()
        calibrator = SafetyCalibrator()
        calibrator.fit(df)
        report = calibrator.calibration_report()
        result = calibrator.assess("riser", "corrosion")
    """

    def __init__(self) -> None:
        self._calibrated_matrix: dict[tuple[str, str], float] = {}
        self._report: Optional[CalibrationReport] = None
        self._fitted = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fit(self, hse_df: pd.DataFrame) -> "SafetyCalibrator":
        """Fit calibration from HSE incident DataFrame."""
        if hse_df.empty:
            # No rows, or rows without columns: rule-based scores, and no
            # observed span, so no rate (#2633 follow-up). Every row lacks a
            # date when the column is absent. A previous fit is cleared.
            self._calibrated_matrix = {}
            dates_missing = 0 if "incident_date" in hse_df.columns else len(hse_df)
            self._fitted = True
            self._report = CalibrationReport(
                total_incidents_used=0,
                date_range=("", ""),
                years_covered=float("nan"),
                records=self._build_fallback_records({}),
                coverage_pct=0.0,
                dates_missing=dates_missing,
            )
            return self

        years_covered, date_range, dates_missing, dates_unreadable = (
            self._parse_date_range(hse_df)
        )
        span_known = not np.isnan(years_covered)
        if span_known:
            years_covered = max(years_covered, 1.0)

        # Count weighted incidents per (asset_type, scenario)
        combo_counts: dict[tuple[str, str], float] = {}
        combo_raw_counts: dict[tuple[str, str], int] = {}
        total_mapped = 0

        for _, row in hse_df.iterrows():
            combos = self._map_row_to_safety_analysis(row)
            if not combos:
                continue
            severity = str(row.get("severity", "recordable")).lower()
            weight = _SEVERITY_WEIGHTS.get(severity, 1.0)
            for combo in combos:
                combo_counts[combo] = combo_counts.get(combo, 0.0) + weight
                combo_raw_counts[combo] = combo_raw_counts.get(combo, 0) + 1
                total_mapped += 1

        # Compute incidents_per_year and normalize. Scores are relative, so
        # without a span they use the weighted counts and the rate is NaN.
        divisor = years_covered if span_known else 1.0
        freq_map: dict[tuple[str, str], float] = {
            k: v / divisor for k, v in combo_counts.items()
        }
        max_freq = max(freq_map.values()) if freq_map else 1.0

        records = self._build_records(
            combo_raw_counts, freq_map, max_freq, years_covered
        )
        if not span_known:
            for record in records:
                record.incidents_per_year = float("nan")

        # Derive coverage percentage
        data_driven_count = sum(1 for r in records if r.data_driven)
        total_combos = len(_VALID_ASSET_TYPES) * len(_VALID_SCENARIOS)
        coverage_pct = (
            (data_driven_count / total_combos) * 100.0 if total_combos else 0.0
        )

        # Store calibrated matrix
        self._calibrated_matrix = {
            (r.asset_type, r.scenario): r.calibrated_score for r in records
        }

        self._report = CalibrationReport(
            total_incidents_used=total_mapped,
            date_range=date_range,
            years_covered=years_covered,
            records=records,
            coverage_pct=coverage_pct,
            dates_missing=dates_missing,
            dates_unreadable=dates_unreadable,
        )
        self._fitted = True
        return self

    def calibration_report(self) -> CalibrationReport:
        """Return calibration report. Raises RuntimeError if fit() not called."""
        if not self._fitted:
            raise RuntimeError(
                "SafetyCalibrator.fit() must be called before calibration_report()."
            )
        return self._report  # type: ignore[return-value]

    def risk_score(self, asset_type: str, scenario: str) -> tuple[float, bool]:
        """Return (score, is_data_driven). Falls back to rule-based if unfitted."""
        rule_score = self._rule_based_score(asset_type, scenario)
        if not self._fitted:
            return rule_score, False
        key = (asset_type, scenario)
        if key in self._calibrated_matrix:
            return self._calibrated_matrix[key], True
        return rule_score, False

    def assess(self, asset_type: str, scenario: str) -> dict:
        """
        Return assessment dict compatible with SafetyResult fields.
        Keys: asset_type, scenario, risk_score, risk_level, data_driven, confidence.
        """
        score, is_data_driven = self.risk_score(asset_type, scenario)
        confidence = self._confidence_for(asset_type, scenario)
        return {
            "asset_type": asset_type,
            "scenario": scenario,
            "risk_score": round(score, 4),
            "risk_level": _risk_level_from_score(score),
            "data_driven": is_data_driven,
            "confidence": confidence,
        }

    def calibrated_matrix_df(self) -> pd.DataFrame:
        """Return 6x6 DataFrame (asset_types x scenarios) of calibrated scores."""
        asset_types = list(_VALID_ASSET_TYPES)
        scenarios = list(_VALID_SCENARIOS)
        data = {}
        for scenario in scenarios:
            col = []
            for asset_type in asset_types:
                score, _ = self.risk_score(asset_type, scenario)
                col.append(round(score, 4))
            data[scenario] = col
        return pd.DataFrame(data, index=asset_types)

    # ------------------------------------------------------------------
    # Static helpers
    # ------------------------------------------------------------------

    @staticmethod
    def synthetic_hse_dataframe(n_incidents: int = 200) -> pd.DataFrame:
        """
        Generate a realistic synthetic HSE DataFrame for testing.
        Produces incidents with realistic equipment_type/incident_type distributions
        matching BSEE GoM historical patterns.
        Operator labels are neutral codenames with no real organisation mapping.
        """
        rng = np.random.default_rng(42)

        incident_types = ["equipment_failure", "spill", "injury", "violation"]
        incident_weights = [0.35, 0.25, 0.30, 0.10]

        equipment_types = ["bop", "crane", "fire_detection", "hipps", "safety_valve"]
        equipment_weights = [0.30, 0.20, 0.20, 0.15, 0.15]

        spill_locations = ["pipeline", "platform", "wellhead", "riser"]
        spill_weights = [0.40, 0.35, 0.15, 0.10]

        injury_types = ["fire", "structural", "dropped_object", "chemical", "slip"]
        injury_weights = [0.20, 0.20, 0.30, 0.15, 0.15]

        severities = ["fatality", "lost_time", "recordable", "near_miss", "minor"]
        severity_weights = [0.02, 0.10, 0.35, 0.30, 0.23]

        # Date range: 2015-01-01 to 2024-12-31 (~10 years)
        start_ts = pd.Timestamp("2015-01-01")
        end_ts = pd.Timestamp("2024-12-31")
        date_range_days = (end_ts - start_ts).days
        random_days = rng.integers(0, date_range_days, size=n_incidents)
        incident_dates = [start_ts + pd.Timedelta(days=int(d)) for d in random_days]

        chosen_incident_types = rng.choice(
            incident_types, size=n_incidents, p=incident_weights
        )
        chosen_severities = rng.choice(severities, size=n_incidents, p=severity_weights)

        equipment_type_col = []
        spill_location_col = []
        injury_type_col = []

        for inc_type in chosen_incident_types:
            if inc_type == "equipment_failure":
                equipment_type_col.append(
                    str(rng.choice(equipment_types, p=equipment_weights))
                )
                spill_location_col.append(None)
                injury_type_col.append(None)
            elif inc_type == "spill":
                equipment_type_col.append(None)
                spill_location_col.append(
                    str(rng.choice(spill_locations, p=spill_weights))
                )
                injury_type_col.append(None)
            elif inc_type == "injury":
                equipment_type_col.append(None)
                spill_location_col.append(None)
                injury_type_col.append(str(rng.choice(injury_types, p=injury_weights)))
            else:
                equipment_type_col.append(None)
                spill_location_col.append(None)
                injury_type_col.append(None)

        return pd.DataFrame(
            {
                "incident_type": chosen_incident_types,
                "equipment_type": equipment_type_col,
                "spill_location": spill_location_col,
                "injury_type": injury_type_col,
                "severity": chosen_severities,
                "incident_date": incident_dates,
                # Issue #1240 (2026): synthetic rows use neutral operator codenames.
                "operator": rng.choice(
                    [
                        "OPERATOR-A",
                        "OPERATOR-B",
                        "OPERATOR-C",
                        "OPERATOR-D",
                        "OPERATOR-E",
                    ],
                    size=n_incidents,
                ),
                "facility_name": [
                    f"Platform_{rng.integers(1, 50)}" for _ in range(n_incidents)
                ],
            }
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _map_row_to_safety_analysis(self, row: pd.Series) -> list[tuple[str, str]]:
        """Map a single HSE incident row to Safety Analysis (asset_type, scenario) pairs."""
        incident_type = str(row.get("incident_type", "")).lower()
        combos: list[tuple[str, str]] = []

        if incident_type == "equipment_failure":
            equip = str(row.get("equipment_type", "") or "").lower()
            key = ("equipment_failure", equip)
            combos = list(HSE_TO_SAFETY_MAP.get(key, []))

        elif incident_type == "spill":
            location = str(row.get("spill_location", "") or "").lower()
            for loc_key in ("pipeline", "platform"):
                if loc_key in location:
                    combos = list(HSE_TO_SAFETY_MAP.get(("spill", loc_key), []))
                    break

        elif incident_type == "injury":
            inj_type = str(row.get("injury_type", "") or "").lower()
            for inj_key in ("fire", "structural", "dropped_object"):
                if inj_key in inj_type:
                    combos = list(HSE_TO_SAFETY_MAP.get(("injury", inj_key), []))
                    break

        return combos

    def _build_records(
        self,
        raw_counts: dict[tuple[str, str], int],
        freq_map: dict[tuple[str, str], float],
        max_freq: float,
        years_covered: float,
    ) -> list[CalibrationRecord]:
        """Build CalibrationRecord list for all 36 (asset, scenario) combos."""
        records = []
        for asset_type in _VALID_ASSET_TYPES:
            for scenario in _VALID_SCENARIOS:
                key = (asset_type, scenario)
                count = raw_counts.get(key, 0)
                freq = freq_map.get(key, 0.0)
                rule_score = self._rule_based_score(asset_type, scenario)

                if count >= MIN_INCIDENTS_FOR_CALIBRATION:
                    raw_data_score = freq / max_freq if max_freq > 0 else 0.0
                    # Blend: 60% data, 40% rule-based
                    blended = 0.6 * raw_data_score + 0.4 * rule_score
                    calibrated = float(np.clip(blended, 0.05, 0.95))
                    data_driven = True
                    confidence = "high" if count >= 50 else "medium"
                else:
                    calibrated = rule_score
                    data_driven = False
                    confidence = "low"

                records.append(
                    CalibrationRecord(
                        asset_type=asset_type,
                        scenario=scenario,
                        incident_count=count,
                        incidents_per_year=round(freq, 4),
                        calibrated_score=round(calibrated, 4),
                        confidence=confidence,
                        data_driven=data_driven,
                    )
                )
        return records

    def _build_fallback_records(
        self, raw_counts: dict[tuple[str, str], int]
    ) -> list[CalibrationRecord]:
        """Build fully rule-based records (used when DataFrame is empty)."""
        records = []
        for asset_type in _VALID_ASSET_TYPES:
            for scenario in _VALID_SCENARIOS:
                key = (asset_type, scenario)
                count = raw_counts.get(key, 0)
                score = self._rule_based_score(asset_type, scenario)
                records.append(
                    CalibrationRecord(
                        asset_type=asset_type,
                        scenario=scenario,
                        incident_count=count,
                        # Fallback means no observed span, so no rate.
                        incidents_per_year=float("nan"),
                        calibrated_score=round(score, 4),
                        confidence="low",
                        data_driven=False,
                    )
                )
        return records

    @staticmethod
    def _rule_based_score(asset_type: str, scenario: str) -> float:
        """Compute rule-based score from Safety Analysis static matrices."""
        base = _SCENARIO_BASE.get(scenario, 0.5)
        modifier = _ASSET_MODIFIER.get(asset_type, 1.0)
        return float(np.clip(base * modifier, 0.0, 1.0))

    def _confidence_for(self, asset_type: str, scenario: str) -> str:
        """Return confidence label for a given combo."""
        if not self._fitted or self._report is None:
            return "low"
        for rec in self._report.records:
            if rec.asset_type == asset_type and rec.scenario == scenario:
                return rec.confidence
        return "low"

    def _parse_date_range(
        self, hse_df: pd.DataFrame
    ) -> tuple[float, tuple[str, str], int, int]:
        """Return (years_covered, (min, max), dates_missing, dates_unreadable).

        Rows without a readable date are left out of the span and counted;
        ``years_covered`` is NaN when no row has one. Numeric values are
        refused: integer years would otherwise be read as nanoseconds after
        1970. Text must state a year: a clock time such as ``12:00`` is
        unreadable, not today's date.
        """
        if "incident_date" not in hse_df.columns:
            logger.warning(
                "incident_date column absent: %d incidents have no date, "
                "so incidents_per_year is not computed",
                len(hse_df),
            )
            return float("nan"), ("", ""), len(hse_df), 0
        values = hse_df["incident_date"].astype(object)
        blank = values.map(
            lambda v: v is None
            or (isinstance(v, str) and not v.strip())
            or (not isinstance(v, str) and bool(pd.isna(v)))
        )
        numbers = [
            v for v in values[~blank] if isinstance(v, (Number, np.number, np.bool_))
        ]
        if numbers:
            raise ValueError(
                f"incident_date must hold dates, not numbers: {len(numbers)} "
                f"numeric values such as {numbers[0]!r}"
            )
        dates = self._read_dates(values, blank)
        dates_missing = int(blank.sum())
        dates_unreadable = int((dates.isna() & ~blank).sum())
        if dates_missing or dates_unreadable:
            logger.warning(
                "incident_date: %d blank and %d unreadable of %d rows left "
                "out of the observation span",
                dates_missing,
                dates_unreadable,
                len(hse_df),
            )
        dates = dates.dropna()
        if dates.empty:
            return float("nan"), ("", ""), dates_missing, dates_unreadable
        min_date = dates.min()
        max_date = dates.max()
        # Whole days from integer nanoseconds: a pandas Timedelta stops at
        # 106751 days, but both ends may sit near opposite pandas limits.
        days = (max_date.value - min_date.value) // 86_400_000_000_000
        years = max(days / 365.25, 1.0)
        return (
            years,
            (str(min_date.date()), str(max_date.date())),
            dates_missing,
            dates_unreadable,
        )

    @staticmethod
    def _read_dates(values: pd.Series, blank: pd.Series) -> pd.Series:
        """Read each non-blank value as a date; NaT where it is not one.

        Text is read one value at a time, so the result does not depend on
        row order (pandas infers one format from the first value and rejects
        the rest). Date and datetime objects are converted together. Values
        with a time zone are moved to UTC and compared as plain UTC times, so
        they can sit beside values without one.
        """
        dates = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
        present = values[~blank]
        if present.empty:
            return dates
        is_text = present.map(lambda v: isinstance(v, str)).to_numpy(dtype=bool)
        out = pd.Series(pd.NaT, index=present.index, dtype="datetime64[ns]")
        if is_text.any():
            out[is_text] = [
                SafetyCalibrator._read_text_date(v) for v in present[is_text]
            ]
        if (~is_text).any():
            objs = present[~is_text]
            parsed = pd.to_datetime(objs, errors="coerce", utc=True)
            out[~is_text] = parsed.dt.tz_localize(None).to_numpy()
        dates[~blank] = out.to_numpy()
        return dates

    @staticmethod
    def _read_text_date(text: str) -> pd.Timestamp:
        """Read one date string; NaT unless it gives a year and a usable zone.

        ISO 8601 first (all its calendar forms: 2014-06-30, 2014-W27-1,
        2014-181), then other written dates. Words for the current time
        (``today``, ``now``) state no year, so they are unreadable.
        """
        text = SafetyCalibrator._drop_zone_comments(text.strip())
        if text is None:
            return pd.NaT
        if text.lower() in _CLOCK_WORDS:
            return pd.NaT
        week = _ISO_WEEK.match(text)
        if week is not None:
            # dateutil accepts week 53 in every year; ISO has it only in long
            # years (2014-W53-1 does not exist; 2015-W53-1 does).
            try:
                date.fromisocalendar(
                    int(week.group(1)), int(week.group(2)), int(week.group(3) or 1)
                )
            except ValueError:
                return pd.NaT
        parser = _IsoParser()
        try:
            parsed = parser.isoparse(text)
        except ValueError as exc:
            if "time zone offset" in str(exc) or "Hour may only be 24" in str(exc):
                # ISO form with an impossible offset (+00:60, +25:00, +-1:00)
                # or a time past 24:00.
                return pd.NaT
            return SafetyCalibrator._read_free_text_date(text)
        except OverflowError:
            return pd.NaT
        return SafetyCalibrator._as_utc_timestamp(
            parsed, SafetyCalibrator._extra_ns(parser.fraction)
        )

    @staticmethod
    def _drop_zone_comments(text: str) -> Optional[str]:
        """Drop every comment when a numeric zone remains; None if unbalanced.

        RFC 5322 section 3.3 lets comments sit beside the zone, repeated and
        nested (section 3.2.2), and a backslash pair inside one is a literal
        character (section 3.2.1): "+0530 (India \\) IST)" is one comment.
        Each comment becomes one space wherever it sits, so a label between
        two offsets or before a final year cannot hide or reset an offset;
        the numeric zone governs. Comments are dropped only if the ISO or the
        free-text parser reads a zone from what is left, so "2014-06-30 (EST)"
        (no clock, so -30 is part of the date) keeps its unresolved label and
        stays unreadable.
        """
        depth, escaped, pieces, start = 0, False, [], 0
        for i, char in enumerate(text):
            if depth:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if not depth:
                        start = i + 1
            elif char == "(":
                pieces.append(text[start:i])
                depth = 1
            elif char == ")":
                return None
        if depth:
            return None
        if not pieces:
            return text
        pieces.append(text[start:])
        body = " ".join(pieces).strip()
        try:
            iso_zone = _IsoParser().isoparse(body).tzinfo is not None
        except (ValueError, OverflowError):
            iso_zone = False
        if iso_zone:
            return body
        _, zones = SafetyCalibrator._parse_free_text(body, datetime(2000, 1, 1))
        return body if zones else text

    @staticmethod
    def _extra_ns(fraction: str) -> int:
        """Nanoseconds in the 7th-9th fraction digits, which dateutil drops.

        Digits past the ninth are truncated, as are the parser's.
        """
        return int(fraction[6:9].ljust(3, "0")) if len(fraction) > 6 else 0

    @staticmethod
    def _read_free_text_date(text: str) -> pd.Timestamp:
        """Read one non-ISO date string; NaT unless it states a year.

        The parser fills missing parts from a default date (pandas uses today),
        so a clock time would become today's date. Parsing against two
        defaults a year apart shows whether the year came from the text.
        A zone the parser cannot resolve, or a numeric offset outside
        00:00-23:59 (see ``_has_impossible_offset``), makes the value
        unreadable rather than a local time.
        """
        # dateutil reads "UTC+3" the POSIX way (UTC-3); drop the name instead.
        text = _UTC_PREFIX.sub("", text)
        first, zones = SafetyCalibrator._parse_free_text(text, datetime(2000, 1, 1))
        second, _ = SafetyCalibrator._parse_free_text(text, datetime(2001, 1, 1))
        if first is None or second is None or first.year != second.year:
            return pd.NaT
        # The parser keeps the last of several zones, so "+25:00 +0000" read
        # as +00:00. RFC 5322 section 3.3 has one zone.
        if zones > 1 or SafetyCalibrator._has_impossible_offset(text, first):
            return pd.NaT
        match = _FRACTION.search(text)
        return SafetyCalibrator._as_utc_timestamp(
            first, SafetyCalibrator._extra_ns(match.group(1) if match else "")
        )

    @staticmethod
    def _parse_free_text(
        text: str, default: datetime
    ) -> tuple[Optional[datetime], int]:
        """dateutil's free-text parse and the numeric zones it read.

        The datetime is None if the parse fails or the zone is unknown.
        """
        parser = _ZoneRecordingParser()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", _dateutil_parser.UnknownTimezoneWarning)
                parsed = parser.parse(text, default=default)
        except (ValueError, OverflowError, _dateutil_parser.UnknownTimezoneWarning):
            parsed = None
        result = getattr(parser, "result", None)
        return parsed, result.numeric_zones() if result is not None else 0

    @staticmethod
    def _has_impossible_offset(text: str, parsed: datetime) -> bool:
        """True if the parser read a numeric offset with hours > 23 or minutes > 59.

        dateutil reads +HHMM, +H:MM, +HH:MM and +H after a time (also after a
        zone name, as in UTC+00:60) and folds the parts into seconds, so 00:60
        becomes a valid 01:00. Call it only for text with one numeric zone.
        Each sign followed by digits is a candidate; an out-of-range part
        counts only if the parser took it as the offset: setting that part to
        00 then changes the parsed offset. A dashed year with no time
        (06-30-1990) is not an offset, so the offset is unchanged.
        """

        def offset(value: datetime):
            try:
                return value.utcoffset()
            except ValueError:  # 24 hours or more
                return "out of range"

        original = offset(parsed)
        tokens = _timelex.split(text)
        for i, token in enumerate(tokens[:-1]):
            digits = tokens[i + 1]
            if token not in ("+", "-") or not digits.isdigit():
                continue
            if len(digits) == 4:
                bad = [(i + 1, "00" + digits[2:])] if int(digits[:2]) > 23 else []
                bad += [(i + 1, digits[:2] + "00")] if int(digits[2:]) > 59 else []
            elif (
                i + 3 < len(tokens) and tokens[i + 2] == ":" and tokens[i + 3].isdigit()
            ):
                bad = [(i + 1, "00")] if int(digits) > 23 else []
                bad += [(i + 3, "00")] if int(tokens[i + 3]) > 59 else []
            elif len(digits) <= 2:
                bad = [(i + 1, "00")] if int(digits) > 23 else []
            else:
                continue
            for index, replacement in bad:
                changed = list(tokens)
                changed[index] = replacement
                fixed, _ = SafetyCalibrator._parse_free_text(
                    "".join(changed), datetime(2000, 1, 1)
                )
                # 00 is always a valid part, so a failed reparse means the
                # digits were not an offset.
                if fixed is not None and offset(fixed) != original:
                    return True
        return False

    @staticmethod
    def _as_utc_timestamp(value: datetime, extra_ns: int = 0) -> pd.Timestamp:
        """Plain UTC Timestamp; NaT if the offset or the date is out of range.

        ``extra_ns`` is added before the range check, so the pandas limits
        apply to the complete time (1677-09-21 00:12:43.145224193 passes).
        """
        try:
            if value.tzinfo is not None:
                offset = value.utcoffset()
                if offset is None or abs(offset) >= timedelta(hours=24):
                    return pd.NaT
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
            # pandas holds nanoseconds: 1677-09-21 to 2262-04-11 only.
            # Count nanoseconds in Python integers: pandas casts to ns
            # before adding, so it would reject the minimum less 1 us.
            delta = value - datetime(1970, 1, 1)
            ns = (delta.days * 86_400 + delta.seconds) * 10**9
            ns += delta.microseconds * 1_000 + extra_ns
            if not pd.Timestamp.min.value <= ns <= pd.Timestamp.max.value:
                return pd.NaT
            return pd.Timestamp(ns, unit="ns")
        except (ValueError, OverflowError):
            return pd.NaT
