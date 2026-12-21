# ABOUTME: Cross-database marine safety incident analysis combining MAIB, IMO, EMSA, TSB.
# ABOUTME: Unified query, correlation analysis, and trend identification across 4 authorities.

"""
Cross-database marine safety incident correlation analysis.

Provides a unified query interface and analytical layer across four major
marine safety investigation authorities: MAIB (UK), IMO (international),
EMSA (European), and TSB (Canada). Reads live importer paths (configured
with file paths). A query with no loadable source raises
:class:`~worldenergydata.common.exceptions.DataSourceNotConfiguredError`;
built-in synthetic records are used only with ``allow_synthetic=True`` and
are labelled (``data_freshness``, ``synthetic_sources`` and
``data.attrs["data_kind"]``).

Public API
----------
- CrossDatabaseQuery  — filter parameters
- CrossDatabaseResult — query output (data, counts, correlations)
- CrossDatabaseAnalyzer — query, correlations, trend_analysis, top_incident_types,
                          risk_hotspots
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from worldenergydata.common.exceptions import DataSourceNotConfiguredError
from worldenergydata.marine_safety._cross_database_data import (
    SEVERITY_SCORES,
    SYNTHETIC_INCIDENTS,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class CrossDatabaseQuery:
    """Parameters for querying the cross-database incident store.

    All fields are optional; omitting them returns the full dataset.
    Multiple filters are combined with AND logic.
    """

    sources: list[str] = field(default_factory=lambda: ["maib", "imo", "emsa", "tsb"])
    incident_types: Optional[list[str]] = None
    vessel_types: Optional[list[str]] = None
    start_year: Optional[int] = None
    end_year: Optional[int] = None
    regions: Optional[list[str]] = None


@dataclass
class CrossDatabaseResult:
    """Result of a cross-database query."""

    data: pd.DataFrame
    query: CrossDatabaseQuery
    total_incidents: int
    by_source: dict
    correlations: dict
    # "live" (every row from a configured importer), "mixed" (live rows plus
    # synthetic rows for synthetic_sources; allow_synthetic=True only) or
    # "synthetic" (no live source; allow_synthetic=True only).
    data_freshness: str = "live"
    synthetic_sources: list = field(default_factory=list)
    # Requested sources with no configured importer (strict mode); they are
    # absent from ``data`` and ``by_source`` rather than counted as zero.
    unavailable_sources: list = field(default_factory=list)
    # Live records the importer read but the query left out, per source:
    # ``{"not_parsed": n, "no_identifier": m, "invalid_count": k}``, where
    # ``invalid_count`` is records with a negative casualty count (#2445).
    # Synthetic sources have none.
    records_left_out: dict = field(default_factory=dict)
    # Returned incidents per source whose fatality or injury count the source
    # does not give. Such counts are null (``pd.NA``), never zero, and their
    # severity is null.
    casualties_unknown: dict = field(default_factory=dict)
    # Incidents per source left out by a start_year/end_year filter because
    # their date is unreadable, so their year is unknown (#2511). Empty when
    # no year filter is given.
    undated_left_out: dict = field(default_factory=dict)


# What each source needs in ``importer_config`` to load real records.
_IMPORTER_CONFIG_HINTS: dict[str, str] = {
    "maib": "importer_config={'maib': {'occurrences_file': <MAIB occurrences CSV>}}",
    "imo": "importer_config={'imo': {'source_path': <IMO GISIS CSV>}}",
    "tsb": "importer_config={'tsb': {'occurrence_file': <TSB occurrence CSV>}}",
    "emsa": "no EMSA importer exists (EMCIP access is restricted); drop 'emsa' from sources",
}
_LIVE_SOURCES = ("maib", "imo", "tsb")


# ---------------------------------------------------------------------------
# Helper normalizer functions
# ---------------------------------------------------------------------------

# Known incident types in the unified schema
_KNOWN_INCIDENT_TYPES = {
    "collision",
    "grounding",
    "fire",
    "flooding",
    "capsizing",
    "man_overboard",
    "personnel_injury",
    "machinery_failure",
    "structural",
    "explosion",
    "other",
}

# Map from importer-produced types to schema types
_INCIDENT_TYPE_MAP = {
    "collision": "collision",
    "contact": "collision",
    "grounding": "grounding",
    "stranding": "grounding",
    "fire": "fire",
    "fire on board": "fire",
    "explosion": "explosion",
    "flooding": "flooding",
    "sinking": "flooding",
    "foundering": "flooding",
    "capsizing": "capsizing",
    "capsize": "capsizing",
    "personnel_injury": "personnel_injury",
    "fatality": "personnel_injury",
    "man_overboard": "man_overboard",
    "person_overboard": "man_overboard",
    "equipment_failure": "machinery_failure",
    "loss_of_propulsion": "machinery_failure",
    "loss_of_control": "machinery_failure",
    "machinery_failure": "machinery_failure",
    "structural_failure": "structural",
    "structural": "structural",
    "weather_related": "other",
    "near_miss": "other",
    "pollution": "other",
    "environmental": "other",
    "other": "other",
}

# Known vessel types in unified schema
_VESSEL_TYPE_MAP = {
    "tanker": "tanker",
    "fishing": "fishing",
    "passenger": "passenger",
    "bulk_carrier": "bulk_carrier",
    "cargo": "general_cargo",
    "cargo_vessel": "general_cargo",
    "general_cargo": "general_cargo",
    "container": "container",
    "offshore": "offshore",
    "supply_vessel": "offshore",
    "anchor_handling": "offshore",
    "tug": "tug",
    "tugboat": "tug",
    "other": "other",
}

# Regions used in unified schema
_NORTH_SEA_STATES = {
    "united kingdom",
    "uk",
    "norway",
    "denmark",
    "netherlands",
    "germany",
    "belgium",
    "scotland",
    "england",
    "wales",
    "north sea",
}
_ATLANTIC_STATES = {
    "ireland",
    "france",
    "portugal",
    "spain",
    "bay of biscay",
    "atlantic",
    "newfoundland",
    "nova scotia",
    "maritime",
    "maritimes",
}
_MEDITERRANEAN_STATES = {
    "spain",
    "france",
    "italy",
    "greece",
    "turkey",
    "malta",
    "croatia",
    "mediterranean",
    "adriatic",
    "aegean",
}


def _normalize_incident_type(raw: str) -> str:
    """Map raw incident type string to unified schema type."""
    if not raw:
        return "other"
    key = raw.strip().lower().replace(" ", "_")
    # Direct lookup
    if key in _INCIDENT_TYPE_MAP:
        return _INCIDENT_TYPE_MAP[key]
    # Substring match
    for candidate, mapped in _INCIDENT_TYPE_MAP.items():
        if candidate in key or key in candidate:
            return mapped
    return "other"


def _normalize_vessel_type(raw: str) -> str:
    """Map raw vessel type string to unified schema type."""
    if not raw:
        return "other"
    key = raw.strip().lower().replace(" ", "_").replace("-", "_")
    # Direct lookup
    if key in _VESSEL_TYPE_MAP:
        return _VESSEL_TYPE_MAP[key]
    # Substring match
    for candidate, mapped in _VESSEL_TYPE_MAP.items():
        if candidate in key:
            return mapped
    return "other"


def _normalize_vessel_type_maib(vessel: dict) -> str:
    """Map MAIB ship types to the unified vessel type.

    MAIB states the type in levels: "Cargo ship" > "Liquid Cargo" > "Oil
    tanker". Level 1 alone would make tankers, bulk carriers and container
    ships all general cargo, and tugs and offshore vessels "other".
    """
    level1, level2, level3 = (
        str(vessel.get(f"ship_type_l{level}") or "").strip().lower()
        for level in (1, 2, 3)
    )
    if level1 == "fishing vessel":  # before level 2: "Fishing vessel" > "Dredger"
        return "fishing"
    if level2 in ("liquid cargo", "tanquer"):  # "Tanquer" is MAIB's spelling
        return "tanker"
    if level3 == "bulk carrier":
        return "bulk_carrier"
    if level3 == "container ship":
        return "container"
    if level1 == "passenger ship" or level2 == "passenger":
        return "passenger"
    if level2.startswith("tug"):
        return "tug"
    if level1 == "fixed offshore drilling units" or level2 in (
        "offshore supply ship",
        "other offshore ship",
        "modu",
        "floating platform",
    ):
        return "offshore"
    return _normalize_vessel_type(level1 or str(vessel.get("vessel_type") or ""))


def _normalize_region_maib(location: str) -> str:
    """Map MAIB coastal_state / national_location to unified region.

    Approximate: all UK waters count as North Sea. A place outside the listed
    states, or no place, is "other".
    """
    loc_lower = (location or "").strip().lower()
    if loc_lower == "uk":
        return "north_sea"
    if any(s in loc_lower for s in _NORTH_SEA_STATES - {"uk"}):
        return "north_sea"
    if any(s in loc_lower for s in _ATLANTIC_STATES):
        return "atlantic"
    if any(s in loc_lower for s in _MEDITERRANEAN_STATES):
        return "mediterranean"
    return "other"


def _normalize_region_imo(location: str) -> str:
    """Map IMO location_description / area to unified region."""
    if not location:
        return "other"
    loc_lower = location.strip().lower()
    if "north sea" in loc_lower or "english channel" in loc_lower:
        return "north_sea"
    if "mediterranean" in loc_lower or "adriatic" in loc_lower or "aegean" in loc_lower:
        return "mediterranean"
    if "atlantic" in loc_lower or "biscay" in loc_lower:
        return "atlantic"
    if "pacific" in loc_lower:
        return "pacific"
    if "indian" in loc_lower or "malacca" in loc_lower:
        return "indian_ocean"
    if "gulf of mexico" in loc_lower or "caribbean" in loc_lower:
        return "gulf_of_mexico"
    if "arctic" in loc_lower:
        return "arctic"
    return "other"


def _normalize_region_tsb(province: str, region: str = "") -> str:
    """Map TSB province / region string to unified region."""
    combined = f"{province} {region}".strip().lower()
    if not combined:
        return "atlantic"  # Default for TSB (Canadian authority)
    if any(s in combined for s in ["british columbia", " bc", "(bc)", "pacific"]):
        return "pacific"
    if any(s in combined for s in ["nunavut", "northwest", "arctic", "(nu)", "(nt)"]):
        return "arctic"
    # Atlantic provinces
    if any(
        s in combined
        for s in [
            "nova scotia",
            "new brunswick",
            "newfoundland",
            "prince edward",
            "(ns)",
            "(nb)",
            "(nl)",
            "(pe)",
            "atlantic",
        ]
    ):
        return "atlantic"
    if any(
        s in combined for s in ["quebec", "ontario", "(qc)", "(on)", "st. lawrence"]
    ):
        return "atlantic"
    return "atlantic"


def _normalize_date(value: Any) -> Optional[str]:
    """Return YYYY-MM-DD, or None when the record has no date."""
    return None if value is None or pd.isna(value) else str(value)[:10] or None


def _dated(data: pd.DataFrame) -> pd.DataFrame:
    """Return the rows with a readable date, with their year added."""
    df = data.copy()
    years = pd.to_datetime(df["date"], errors="coerce").dt.year
    undated = int(years.isna().sum())
    if undated:
        logger.warning("%d incidents without a date left out of yearly counts", undated)
    df = df[years.notna()]
    df["year"] = years.dropna().astype(int)
    return df


def _casualty_count(value: Any) -> Optional[int]:
    """Return a casualty count, or None when the source does not give one.

    An absent count is unknown, not zero: "no casualty data" must not read as
    "nobody was hurt" (#2450). A negative count is not a count of people, so it
    raises ``ValueError`` rather than passing through (#2445).
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    count = int(value)
    if count < 0:
        raise ValueError(f"negative casualty count: {value!r}")
    return count


def _calc_severity(fatalities: Optional[int], injuries: Optional[int]) -> Optional[str]:
    """Return the severity label, or None when the counts do not establish it.

    One known fatality makes an incident "fatal" whatever the injury count.
    Otherwise both counts must be known; an unknown count gives None, never
    "moderate".
    """
    fat = _casualty_count(fatalities)
    inj = _casualty_count(injuries)
    if fat is not None and fat >= 1:
        return "fatal"
    if fat is None or inj is None:
        return None
    if inj >= 3:
        return "very_serious"
    if inj >= 1:
        return "serious"
    return "moderate"


# ---------------------------------------------------------------------------
# Per-source normalizers
# ---------------------------------------------------------------------------


def _normalize_maib(parsed: dict) -> dict:
    """Map MAIB parsed dict to SCHEMA_COLUMNS format."""
    vessel = parsed.get("vessel") or {}
    location = parsed.get("location") or {}
    fat = _casualty_count(parsed.get("fatalities"))
    inj = _casualty_count(parsed.get("injuries"))
    coastal_state = location.get("coastal_state", "") or location.get(
        "national_location_l1", ""
    )
    return {
        "source": "maib",
        "incident_id": str(parsed.get("source_incident_id", "")),
        "date": _normalize_date(parsed.get("incident_date")),
        "incident_type": _normalize_incident_type(parsed.get("incident_type", "")),
        "vessel_type": _normalize_vessel_type_maib(vessel),
        "region": _normalize_region_maib(coastal_state),
        "fatalities": fat,
        "injuries": inj,
        "severity": _calc_severity(fat, inj),
        "description": str(parsed.get("description", "")),
    }


def _normalize_imo(parsed: dict) -> dict:
    """Map IMO GISIS parsed dict to SCHEMA_COLUMNS format."""
    fat = _casualty_count(parsed.get("fatalities"))
    inj = _casualty_count(parsed.get("injuries"))
    location_desc = str(parsed.get("location_description", "") or "")
    return {
        "source": "imo",
        "incident_id": str(parsed.get("source_incident_id", "")),
        "date": _normalize_date(parsed.get("incident_date")),
        "incident_type": _normalize_incident_type(str(parsed.get("incident_type", ""))),
        "vessel_type": _normalize_vessel_type(str(parsed.get("vessel_type", ""))),
        "region": _normalize_region_imo(location_desc),
        "fatalities": fat,
        "injuries": inj,
        "severity": _calc_severity(fat, inj),
        "description": str(parsed.get("description", "")),
    }


def _normalize_tsb(parsed: dict) -> dict:
    """Map TSB parsed dict to SCHEMA_COLUMNS format."""
    fat = _casualty_count(parsed.get("fatalities"))
    inj = _casualty_count(parsed.get("injuries"))
    location = parsed.get("location") or {}
    province = str(location.get("province", "") or "")
    region = str(location.get("region", "") or "")
    return {
        "source": "tsb",
        "incident_id": str(parsed.get("source_incident_id", "")),
        "date": _normalize_date(parsed.get("incident_date")),
        "incident_type": _normalize_incident_type(parsed.get("incident_type", "")),
        "vessel_type": _normalize_vessel_type(
            str((parsed.get("vessel") or {}).get("vessel_type", ""))
        ),
        "region": _normalize_region_tsb(province, region),
        "fatalities": fat,
        "injuries": inj,
        "severity": _calc_severity(fat, inj),
        "description": str(parsed.get("description", "")),
    }


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------


class CrossDatabaseAnalyzer:
    """
    Unified query and analysis layer over MAIB, IMO, EMSA, and TSB incident
    datasets.

    Reads live importer paths (configured via ``importer_config``). By
    default :meth:`query` raises
    :class:`~worldenergydata.common.exceptions.DataSourceNotConfiguredError`
    when no source is configured, when a configured importer fails, or when
    none of the requested sources is configured; it never substitutes
    synthetic records. Requested sources that are not configured are listed
    in ``result.unavailable_sources`` and left out of the data.

    Parameters
    ----------
    importer_config:
        Optional dict mapping source name to kwargs for the importer.
        Supported keys: ``"maib"``, ``"imo"``, ``"tsb"``.
        EMSA has no importer (access-restricted).
    allow_synthetic:
        Opt in to the built-in synthetic records (off by default). Sources
        that are not configured, or whose importer fails, are then filled
        from the synthetic set, and the result is labelled
        ``data_freshness="synthetic"`` or ``"mixed"``, with
        ``synthetic_sources`` and ``data.attrs["data_kind"]`` set.

        Example::

            CrossDatabaseAnalyzer(importer_config={
                "maib": {"occurrences_file": Path("maib_occurrences.csv")},
                "tsb": {"occurrence_file": Path("occurrence.csv")},
            })
    """

    # Canonical column order for result DataFrames
    SCHEMA_COLUMNS: list[str] = [
        "source",
        "incident_id",
        "date",
        "incident_type",
        "vessel_type",
        "region",
        "fatalities",
        "injuries",
        "severity",
        "description",
    ]

    def __init__(
        self,
        importer_config: Optional[Dict[str, Any]] = None,
        *,
        allow_synthetic: bool = False,
    ) -> None:
        self.importer_config = importer_config or {}
        self.allow_synthetic = bool(allow_synthetic)
        self._data: Optional[pd.DataFrame] = None
        # Per live source: records read but left out of the data (#2450).
        self._left_out: Dict[str, Dict[str, int]] = {}

    # ------------------------------------------------------------------
    # Internal data-loading helpers
    # ------------------------------------------------------------------

    def _load_from_importer(self, source: str) -> pd.DataFrame:
        """
        Instantiate the appropriate importer and return a normalised DataFrame.

        Raises on any error (caller wraps in try/except and falls through to
        synthetic data).
        """
        cfg = self.importer_config[source]

        if source == "maib":
            from worldenergydata.marine_safety.importers.maib_importer import (
                MAIBImporter,
            )

            importer = MAIBImporter(
                occurrences_file=cfg["occurrences_file"],
                vessels_file=cfg.get("vessels_file"),
                persons_file=cfg.get("persons_file"),
                session=None,
            )
            normalizer = _normalize_maib

        elif source == "imo":
            from worldenergydata.marine_safety.importers.imo_importer import (
                IMOGISISImporter,
            )

            importer = IMOGISISImporter(
                source_path=cfg["source_path"],
                session=None,  # type: ignore[arg-type]
            )
            normalizer = _normalize_imo

        elif source == "tsb":
            from worldenergydata.marine_safety.importers.tsb_importer import (
                TSBImporter,
            )

            importer = TSBImporter(
                occurrence_file=cfg["occurrence_file"],
                vessels_file=cfg.get("vessels_file"),
                injuries_file=cfg.get("injuries_file"),
                session=None,
            )
            normalizer = _normalize_tsb

        else:
            raise ValueError(f"Unknown source for live import: {source!r}")

        rows: List[dict] = []
        left_out = {"not_parsed": 0, "no_identifier": 0, "invalid_count": 0}
        for raw in importer.read_source():
            parsed = importer.parse_record(raw)
            if parsed is None:
                left_out["not_parsed"] += 1
                continue
            try:
                normalized = normalizer(parsed)
            except ValueError as exc:
                # A negative casualty count is refused, not passed on (#2445).
                logger.warning(
                    "%s: record %s left out: %s",
                    source,
                    parsed.get("source_incident_id", "?"),
                    exc,
                )
                left_out["invalid_count"] += 1
                continue
            if normalized.get("incident_id"):
                rows.append(normalized)
            else:
                left_out["no_identifier"] += 1
        self._left_out[source] = left_out
        if any(left_out.values()):
            logger.warning(
                "%s: %d records not parsed, %d without an identifier and %d with "
                "a negative casualty count left out",
                source,
                left_out["not_parsed"],
                left_out["no_identifier"],
                left_out["invalid_count"],
            )

        if not rows:
            raise RuntimeError(f"No valid records parsed from {source} importer")

        return pd.DataFrame(rows)

    @staticmethod
    def _not_configured(source: str, reason: str, cause: Exception | None = None):
        hint = _IMPORTER_CONFIG_HINTS.get(source, "importer_config for this source")
        return DataSourceNotConfiguredError(
            source=f"marine_safety.{source}",
            reason=reason,
            configure=hint,
            opt_in="CrossDatabaseAnalyzer(..., allow_synthetic=True)",
            cause=cause,
        )

    def _load_base(self) -> Tuple[pd.DataFrame, str, List[str]]:
        """
        Load data from the configured live importers.

        Without ``allow_synthetic`` a configured importer that fails raises
        :class:`DataSourceNotConfiguredError`, and so does an analyzer with no
        configured importer at all. With ``allow_synthetic=True`` failed or
        unconfigured sources are filled from the built-in synthetic records.

        Returns
        -------
        (DataFrame, freshness_label, synthetic_sources)
            freshness_label is ``"live"`` (no synthetic rows), ``"mixed"``
            or ``"synthetic"`` (no live rows).
        """
        frames: List[pd.DataFrame] = []
        self._left_out = {}

        for source in _LIVE_SOURCES:
            if source not in self.importer_config:
                continue
            try:
                frames.append(self._load_from_importer(source))
            except Exception as exc:
                if not self.allow_synthetic:
                    raise self._not_configured(
                        source,
                        f"configured importer failed: {type(exc).__name__}: {exc}",
                        cause=exc,
                    ) from exc
                # Explicit opt-in: this source is filled synthetically below.

        if not frames and not self.allow_synthetic:
            raise DataSourceNotConfiguredError(
                source="marine_safety",
                reason="no importer configured",
                configure=(
                    "CrossDatabaseAnalyzer(importer_config={...}) with at least one "
                    "of " + "; ".join(_IMPORTER_CONFIG_HINTS[s] for s in _LIVE_SOURCES)
                ),
                opt_in="CrossDatabaseAnalyzer(allow_synthetic=True)",
            )

        live_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        live_sources = set(live_df["source"].unique()) if frames else set()

        if not self.allow_synthetic:
            return self._add_derived_columns(live_df), "live", []

        synthetic_df = pd.DataFrame(SYNTHETIC_INCIDENTS)
        missing_df = synthetic_df[~synthetic_df["source"].isin(live_sources)]
        synthetic_sources = sorted(missing_df["source"].unique().tolist())
        if frames and not missing_df.empty:
            combined = pd.concat([live_df, missing_df], ignore_index=True)
            freshness = "mixed"
        elif frames:
            combined, freshness = live_df, "live"
        else:
            combined, freshness = synthetic_df, "synthetic"
        return self._add_derived_columns(combined), freshness, synthetic_sources

    def _add_derived_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add year and severity_score columns for internal use.

        Casualty counts become nullable integers (``Int64``): an unknown
        count stays ``pd.NA``. An unknown severity has no score (NaN).
        """
        df = df.copy()
        for col in ("fatalities", "injuries"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="raise").astype("Int64")
        df["year"] = pd.to_datetime(df["date"], errors="coerce").dt.year
        df["severity_score"] = df["severity"].map(SEVERITY_SCORES)
        return df

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def query(self, q: CrossDatabaseQuery) -> CrossDatabaseResult:
        """
        Execute a cross-database query with optional filters.

        Parameters
        ----------
        q:
            Query parameters.  Default ``CrossDatabaseQuery()`` returns all
            incidents from all four sources.

        Returns
        -------
        CrossDatabaseResult
            ``data`` contains only the canonical schema columns.
            ``by_source`` counts reflect the *filtered* dataset.
            ``data_freshness`` is ``"live"``, ``"mixed"`` or ``"synthetic"``
            (the latter two only with ``allow_synthetic=True``);
            ``data.attrs["data_kind"]`` carries the same label and
            ``synthetic_sources`` names the sources whose rows are synthetic.

            Unknown casualty counts stay null (``pd.NA``) and their
            ``severity`` is null; ``casualties_unknown`` (and
            ``data.attrs["casualties_unknown"]``) gives how many returned
            incidents per source have an unknown fatality or injury count.
            A sum of ``fatalities`` or ``injuries`` skips them, so it is a
            total over the known counts only, not over every incident.
            ``records_left_out`` (and ``data.attrs["records_left_out"]``)
            gives, per live source, the records read but left out because
            they did not parse, had no identifier or gave a negative casualty
            count.

        Raises
        ------
        ValueError
            ``q.start_year`` is later than ``q.end_year``.
        DataSourceNotConfiguredError
            Without ``allow_synthetic``: no importer configured, a configured
            importer failed, or none of ``q.sources`` is configured.
        """
        if None not in (q.start_year, q.end_year) and q.start_year > q.end_year:
            raise ValueError(
                f"start_year {q.start_year} is later than end_year {q.end_year}"
            )
        df, freshness, synthetic_sources = self._load_base()

        unavailable: List[str] = []
        if q.sources and not self.allow_synthetic:
            loaded = set(df["source"].unique())
            unavailable = [s for s in q.sources if s not in loaded]
            if len(unavailable) == len(q.sources):
                raise self._not_configured(
                    unavailable[0],
                    "none of the requested sources "
                    f"{unavailable} has a configured importer",
                )

        if q.sources:
            df = df[df["source"].isin(q.sources)]
        if q.incident_types:
            df = df[df["incident_type"].isin(q.incident_types)]
        if q.vessel_types:
            df = df[df["vessel_type"].isin(q.vessel_types)]
        undated_left_out: dict = {}
        if q.start_year is not None or q.end_year is not None:
            undated = df[df["year"].isna()]
            undated_left_out = {
                str(src): int(n) for src, n in undated["source"].value_counts().items()
            }
            if undated_left_out:
                logger.warning(
                    "%d incidents without a readable date left out by the year filter",
                    sum(undated_left_out.values()),
                )
        if q.start_year is not None:
            df = df[df["year"] >= q.start_year]
        if q.end_year is not None:
            df = df[df["year"] <= q.end_year]
        if q.regions:
            df = df[df["region"].isin(q.regions)]

        df = df.reset_index(drop=True)

        by_source: dict = {}
        for src in q.sources or df["source"].unique().tolist():
            if src in unavailable:
                continue  # not loaded: absent, not a count of zero
            by_source[src] = int((df["source"] == src).sum())

        # Only return columns that exist in the data
        available_cols = [c for c in self.SCHEMA_COLUMNS if c in df.columns]
        data = df[available_cols].copy()
        returned_synthetic = sorted(
            s for s in synthetic_sources if s in set(df["source"].unique())
        )
        if freshness == "mixed" and not returned_synthetic:
            freshness = "live"  # filters removed every synthetic row
        elif freshness == "mixed" and len(returned_synthetic) == df["source"].nunique():
            freshness = "synthetic"  # filters removed every live row
        data.attrs["data_kind"] = freshness
        data.attrs["synthetic_sources"] = returned_synthetic
        data.attrs["unavailable_sources"] = unavailable
        unknown_mask = df["fatalities"].isna() | df["injuries"].isna()
        casualties_unknown = {
            src: int((unknown_mask & (df["source"] == src)).sum()) for src in by_source
        }
        left_out = {
            src: dict(counts)
            for src, counts in self._left_out.items()
            if not q.sources or src in q.sources
        }
        data.attrs["casualties_unknown"] = casualties_unknown
        data.attrs["records_left_out"] = left_out
        data.attrs["undated_left_out"] = undated_left_out

        return CrossDatabaseResult(
            data=data,
            query=q,
            total_incidents=len(df),
            by_source=by_source,
            correlations={},
            data_freshness=freshness,
            synthetic_sources=returned_synthetic,
            unavailable_sources=unavailable,
            records_left_out=left_out,
            casualties_unknown=casualties_unknown,
            undated_left_out=undated_left_out,
        )

    def correlations(self, data: pd.DataFrame) -> dict:
        """
        Compute cross-source correlation metrics.

        Parameters
        ----------
        data:
            DataFrame in the unified schema (typically ``result.data``).

        Returns
        -------
        dict with keys:
          ``incident_type_severity``
              DataFrame — mean severity score (1–5) per incident type, over
              the incidents whose severity is known. ``incidents`` is the
              number of incidents of the type and ``severity_unknown`` the
              number left out of the mean (unknown casualty counts); a type
              with no known severity has a NaN mean.
          ``vessel_type_region``
              DataFrame — vessel_type × region occurrence count matrix.
          ``source_overlap_rate``
              float — share of type/year/region groups reported by 2+ sources.
          ``trend_yoy``
              DataFrame — year-over-year totals by source.

        The last two leave out incidents without a date.
        """
        df = data.copy()
        df["severity_score"] = df["severity"].map(SEVERITY_SCORES)

        # Incident type vs mean severity score
        type_sev = (
            df.groupby("incident_type")["severity_score"]
            .agg(
                mean_severity_score="mean",
                incidents="size",
                severity_unknown=lambda s: int(s.isna().sum()),
            )
            .reset_index()
            .sort_values("mean_severity_score", ascending=False)
        )

        # Vessel type × region occurrence matrix
        vt_region = df.groupby(["vessel_type", "region"]).size().unstack(fill_value=0)

        # Source overlap rate — groups where 2+ sources report the same
        # incident_type / year / region combination
        overlap_key = ["incident_type", "year", "region"]
        dated = _dated(data)
        grouped = dated.groupby(overlap_key)["source"].nunique()
        overlap_count = int((grouped >= 2).sum())
        total_groups = len(grouped)
        overlap_rate = overlap_count / total_groups if total_groups > 0 else 0.0

        # Year-over-year totals by source
        trend = (
            dated.groupby(["year", "source"])
            .size()
            .reset_index(name="count")
            .sort_values(["year", "source"])
        )
        trend.attrs["undated_left_out"] = len(data) - len(dated)

        return {
            "incident_type_severity": type_sev,
            "vessel_type_region": vt_region,
            "source_overlap_rate": float(overlap_rate),
            "trend_yoy": trend,
        }

    def trend_analysis(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Year-over-year incident counts by source and incident type.

        Incidents without a date are left out; ``attrs["undated_left_out"]``
        gives their number.

        Returns
        -------
        DataFrame with columns: year, source, incident_type, count.
        """
        dated = _dated(data)
        trend = (
            dated.groupby(["year", "source", "incident_type"])
            .size()
            .reset_index(name="count")
            .sort_values(["year", "source", "incident_type"])
        )
        # The undated incidents are counted beside the table (#2511).
        trend.attrs["undated_left_out"] = len(data) - len(dated)
        return trend

    def top_incident_types(self, data: pd.DataFrame, n: int = 10) -> pd.DataFrame:
        """
        Top-n incident types by total count across all sources.

        Returns
        -------
        DataFrame with columns: incident_type, count.
        Rows are sorted descending by count.
        """
        return (
            data.groupby("incident_type")
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
            .head(n)
            .reset_index(drop=True)
        )

    def risk_hotspots(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Region × incident_type occurrence count matrix.

        Returns
        -------
        DataFrame indexed by region with incident_type columns.
        Cell values are incident counts (int, zero-filled).
        """
        return data.groupby(["region", "incident_type"]).size().unstack(fill_value=0)
