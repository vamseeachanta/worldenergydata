"""ABOUTME: BSEE WAR/OGOR operations-timeline helpers (promoted from scripts/).
ABOUTME: Deterministic well-operation milestones + the .bin OGOR-A loader fallback.

These helpers were previously defined inline in
``scripts/lower_tertiary/generate_field_economics_report.py``. They are promoted
here so the engine path (``uv run python -m worldenergydata <input.yml>``) and
other ``src/`` modules (e.g. the well-benchmarking orchestrator) can import them
without ``sys.path`` hacks. Behaviour is unchanged: the report generator now
re-exports these names from this module.

Two responsibilities live here:

1.  **OGOR-A ``.bin`` fallback loader.** The V30 reproducer reads OGOR-A from
    yearly ``.zip`` archives. When a checkout only carries the pickled ``.bin``
    DataFrames, :func:`ensure_ogor_loader` monkeypatches ``load_ogor_production``
    to read legacy and rebuilt ``.bin`` files using the same column schema /
    normalisation as the zip loader, so downstream aggregation is identical.

2.  **Operations timeline.** Deterministic well-operation milestones (well-added
    / completion / workover / recompletion / re-entry / sidetrack / spud) derived
    from BSEE WAR (Well Activity Reports) + OGOR-A production. Markers only; they
    do not feed any cashflow model.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path

import pandas as pd

from worldenergydata.bsee.analysis import war_activity_codes as _war_activity_codes
from worldenergydata.bsee.analysis.annual_duration_summary import _integer
from worldenergydata.bsee.analysis.gulf_uptime import _api12
from worldenergydata.bsee.data.ogor import OGOR_COLUMN_NAMES as OGOR_COLUMNS
from worldenergydata.bsee.data.ogor import read_ogor_history
from worldenergydata.bsee.data.production_duplicates import OGOR_RECORD_KEY
from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.common.validation import PatternRule
from worldenergydata.lower_tertiary import v30_reproducer

logger = logging.getLogger(__name__)

# WAR activity-code -> display string, derived from the canonical definition
# file ``bsee/analysis/data/war_activity_codes.yml`` (#1065).
#
# PROVENANCE CORRECTION: this dict previously carried the comment "Source: BSEE
# Well Activity Report codes". That was false. BSEE publishes NO code list for
# ``WELL_ACTIVITY_CD``; six of these twelve tokens are borrowed from the
# separate, published ``BOREHOLE_STAT_CD`` domain (an inference of ours), and
# six -- WO, PND, CHZ, MPF, REC, TBK -- are undocumented anywhere.
#
# These are therefore DISPLAY strings and not definitions. They are preserved
# verbatim because ``lower_tertiary.well_benchmark`` selects interventions by
# matching this exact text, so editing them would silently move published
# intervention counts. For what a code actually means -- including which ones
# have no defensible meaning at all -- use
# ``worldenergydata.bsee.analysis.war_activity_codes.activity_labels()``, which
# omits the undocumented codes rather than guessing at them.
@functools.cache
def _war_activity_labels() -> dict[str, str]:
    """``WAR_ACTIVITY_LABELS``, built once on first use (see ``__getattr__``)."""
    return dict(_war_activity_codes.LEGACY_DISPLAY_LABELS)


def __getattr__(name: str) -> dict[str, str]:
    """Build ``WAR_ACTIVITY_LABELS`` on first use, not at import (PEP 562)."""
    if name == "WAR_ACTIVITY_LABELS":
        return _war_activity_labels()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Activity codes that constitute a "critical operation" that moves field value:
#   - first production of a well (well-added) -> derived from OGOR, not WAR
#   - workover / recompletion / re-entry / sidetrack -> WAR
#   - temporary abandonment / plug & abandon (Abandon-stage milestones) -> WAR;
#     WAR_ACTIVITY_LABELS maps TA -> "Temporary abandonment" and
#     PA -> "Plug & abandon" so build_operations_timeline() emits the
#     decommissioning / Abandon stage of the field life-cycle.
INTERVENTION_CODES = {"WO", "REC", "ST", "TA", "PA"}


# ---------------------------------------------------------------------------
# .bin OGOR loader (used only when the .zip archives are not present)
# ---------------------------------------------------------------------------


def _ogor_bin_dir() -> Path:
    return get_module_data_safe("bsee") / "bin" / "historical_production_yearly"


def _zips_present() -> bool:
    zip_dir = get_module_data_safe("bsee") / "zip" / "historical_production_yearly"
    if not zip_dir.exists():
        return False
    return any(zip_dir.glob("ogora*delimit.zip"))


@functools.lru_cache(maxsize=8)
def _load_ogor_from_bin_cached(start_year: int, end_year: int) -> pd.DataFrame:
    """Memoized OGOR-A ``.bin`` read (each frame is ~300MB; loaded once)."""
    return _load_ogor_from_bin_uncached(start_year, end_year)


def load_ogor_from_bin(start_year: int = 2000, end_year: int = 2026) -> pd.DataFrame:
    """Read legacy or rebuilt OGOR-A pickles for inclusive integer years.

    Python and NumPy integer years are accepted, excluding booleans and
    durations. Validate before cache lookup so equal floats cannot hit it.

    Replicates the normalisation that
    :func:`v30_reproducer.load_ogor_production` applies to the zip-sourced
    frames so that downstream aggregation is identical.

    The yearly archives are named ``ogora<year>delimit.bin``. BSEE keeps the
    most-recent (in-progress) year in an *un-suffixed* ``ogoradelimit.bin``
    file. Include its records within ``[start_year, end_year]`` unless a
    yearly file already covers the same OGOR-A record key. The returned
    API well numbers are 12-digit strings.

    The parsed frame is memoized and returned as a copy: a benchmark run reads
    the same window several times (well selection, per-well production, decline)
    and the ~300MB deserialization otherwise dominates. Callers always slice +
    ``.copy()`` before mutating, so handing out copies keeps this safe.
    """
    return _load_ogor_from_bin_cached(
        _integer(start_year, "start_year"), _integer(end_year, "end_year")
    ).copy()


def _parse_days_on_prod(raw: pd.Series) -> pd.Series:
    """Producing days as numbers; a blank stays NaN (unknown).

    The text arrives as e.g. ``10`` or ``"10"``. Only one surrounding pair of
    quotes is removed. Any other nonblank text that is not a number (``1"5``,
    ``abc``) raises with the original value, instead of becoming a valid
    count or a silent NaN. The text sentinels ``None``, ``NaN`` and ``nan``
    (as pandas writes a missing value) count as blank, not as bad text.
    """
    text = raw.astype(str).str.strip()
    quoted = text.str.startswith('"') & text.str.endswith('"') & (text.str.len() >= 2)
    text = text.where(~quoted, text.str[1:-1].str.strip())
    blank = raw.isna() | text.isin(["", "nan", "NaN", "None"])
    days = pd.to_numeric(text.where(~blank), errors="coerce")
    bad = days.isna() & ~blank
    if bad.any():
        raise ValueError(
            "OGOR-A DAYS_ON_PROD has non-numeric values "
            f"{sorted(set(raw[bad].astype(str)))[:5]}"
        )
    return days


def _parse_production_month(raw: pd.Series) -> pd.Series:
    """``PRODUCTION_DATE`` as ``YYYYMM`` numbers; a blank stays NaN.

    We interpret the six production month positions as ``YYYYMM``. One
    surrounding pair of quotes is removed. Any other nonblank value that is
    not an integral six-digit ``YYYYMM`` with month 01-12 that converts to
    the loader's date type (``2024/02``, ``202413``, ``202402.5``,
    ``20240201``, ``240201``, ``abc``) raises with the original value,
    instead of becoming NaN, NaT or a wrong year and dropping the row's
    production further on.
    """
    text = raw.astype(str).str.strip()
    quoted = text.str.startswith('"') & text.str.endswith('"') & (text.str.len() >= 2)
    text = text.where(~quoted, text.str[1:-1].str.strip())
    blank = raw.isna() | text.isin(["", "nan", "NaN", "None"])
    num = pd.to_numeric(text.where(~blank), errors="coerce")
    valid = (num % 1 == 0) & num.between(100001, 999912) & (num % 100).between(1, 12)
    # The loader turns the month into datetime64[ns] (1677-09-21 to
    # 2262-04-11). A month outside it (240201) would become NaT and be
    # dropped by every date filter, so it must fail here, as unreadable.
    as_text = num.where(valid).dropna().astype("int64").astype(str)
    dated = pd.to_datetime(as_text, format="%Y%m", errors="coerce")
    valid = valid & dated.reindex(num.index).notna()
    bad = ~blank & ~valid
    if bad.any():
        raise ValueError(
            "OGOR-A PRODUCTION_DATE has values that are not YYYYMM months "
            f"{sorted(set(raw[bad].astype(str)))[:5]}"
        )
    return num


_VOLUME_COLUMNS = (
    "MON_O_PROD_VOL",
    "MON_G_PROD_VOL",
    "MON_WTR_PROD_VOL",
    "INJECTION_VOLUME",
)


def _refuse_undated_volume(frame: pd.DataFrame, periods: pd.Series, name: str) -> None:
    """Raise if a row with a blank ``PRODUCTION_DATE`` carries any volume.

    Such a row cannot be placed in a month: date filters and the well
    benchmark's date window would drop it with its volume. A blank-month row
    with zero volume is harmless and kept.
    """
    cols = [c for c in _VOLUME_COLUMNS if c in frame.columns]
    volume = pd.DataFrame(
        {
            c: pd.to_numeric(
                frame[c].astype(str).str.replace('"', "", regex=False).str.strip(),
                errors="coerce",
            ).fillna(0.0)
            for c in cols
        }
    )
    undated = periods.isna() & volume.ne(0).any(axis=1)
    if undated.any():
        raise ValueError(
            f"OGOR-A {name}: {int(undated.sum())} rows have volume but a blank "
            "PRODUCTION_DATE"
        )


def _bin_record_keys(frame: pd.DataFrame) -> pd.MultiIndex:
    """Compare OGOR key columns with parsed YYYYMM months, without editing rows.

    Codes are text or integer-valued numbers; leading zeros of a digit-only
    code are ignored, so ``013`` matches 13. A lease is digits with an
    optional letter prefix. Unit fields may be missing, and a unit agreement
    may identify production without a lease.
    """
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("Expected an OGOR-A DataFrame")

    def code(value):
        """Read a text or integral CSV code, leaving missing fields blank."""
        if isinstance(value, str):
            text = value.strip()
            if len(text) >= 2 and text[0] == text[-1] == '"':
                text = text[1:-1].strip()
            if '"' in text:
                raise ValueError(f"Invalid OGOR-A {col}: {value!r}")
            return text
        if value is None or value is pd.NA:
            return ""
        if pd.api.types.is_float(value):
            if pd.isna(value):
                return ""
            if value.is_integer():
                return str(int(value))
        if pd.api.types.is_integer(value):
            return str(value)
        raise ValueError(f"Invalid OGOR-A {col}: {value!r}")

    keys = frame.loc[:, list(OGOR_RECORD_KEY)].copy()
    if keys.empty:
        return pd.MultiIndex.from_frame(keys)
    for col in OGOR_RECORD_KEY:
        if col == "PRODUCTION_DATE":
            if _parse_production_month(keys[col]).isna().any():
                raise ValueError("Missing OGOR-A PRODUCTION_DATE")
            continue
        # read_csv names empty header fields "Unnamed: <position>".
        keys[col] = (
            keys[col].map(code).replace(f"Unnamed: {OGOR_COLUMNS.index(col)}", "")
        )
        if col not in {"LEASE_NUMBER", "UNIT_AGT_NUMBER", "UNIT_ALOC_SUFFIX"}:
            if keys[col].eq("").any():
                raise ValueError(f"Missing OGOR-A {col}")
    leases = keys["LEASE_NUMBER"].str.replace(" ", "", regex=False).str.upper()
    if (leases.eq("") & keys["UNIT_AGT_NUMBER"].eq("")).any():
        raise ValueError("Missing OGOR-A LEASE_NUMBER and UNIT_AGT_NUMBER")
    lease_rule = PatternRule("LEASE_NUMBER", r"^[A-Z]?[0-9]+$")
    for lease in leases.unique():
        if lease and not lease_rule.validate(lease).is_valid:
            raise ValueError(f"Invalid OGOR-A LEASE_NUMBER: {lease!r}")
    keys["LEASE_NUMBER"] = leases
    keys["PRODUCT_CODE"] = keys["PRODUCT_CODE"].str.upper()
    # read_csv infers 00016 or 013 as 16 or 13 in the body but keeps the
    # padded header text. Remove padding only from digit-only codes in every
    # key column, retaining one digit for zero; G00016 keeps its padding.
    for col in OGOR_RECORD_KEY:
        if col != "PRODUCTION_DATE":
            keys[col] = keys[col].str.replace(r"^0+([0-9]+)$", r"\1", regex=True)
    return pd.MultiIndex.from_frame(keys)


def _load_ogor_from_bin_uncached(
    start_year: int = 2000, end_year: int = 2026
) -> pd.DataFrame:
    """Load inclusive Python or NumPy integer years, excluding bool and durations.

    Legacy BINs may store API12 as text or integral numbers. The Gulf
    validator also accepts 11 digits starting with 1 or 4 when the initial
    zero was lost. Missing and malformed identifiers raise ValueError.
    """
    start_year = _integer(start_year, "start_year")
    end_year = _integer(end_year, "end_year")
    bin_dir = _ogor_bin_dir()

    bin_paths: list[Path] = []
    for year in range(start_year, end_year + 1):
        p = bin_dir / f"ogora{year}delimit.bin"
        if p.exists():
            bin_paths.append(p)
    current = bin_dir / "ogoradelimit.bin"
    if current.exists():
        bin_paths.append(current)

    historical_months: set[int] = set()
    frames: list[pd.DataFrame] = []
    for bin_path in bin_paths:
        frame = read_ogor_history(bin_path)
        # The inferred header keeps the leading zero that the numeric body loses.
        # Keep the same well identity for both overlap checks and first production.
        frame["API_WELL_NUMBER"] = _api12(frame["API_WELL_NUMBER"])
        periods = _parse_production_month(frame["PRODUCTION_DATE"])
        frame["PRODUCTION_DATE"] = periods
        _refuse_undated_volume(frame, periods, bin_path.name)
        if bin_path == current:
            # A yearly bin may cover only part of a month. Prefer it only
            # for matching records, leaving other wells and intervals intact.
            in_range = (periods // 100).between(start_year, end_year)
            overlap = in_range & periods.isin(historical_months)
            if overlap.any():
                months = periods[overlap].unique()
                yearly = pd.concat(
                    [f.loc[f["PRODUCTION_DATE"].isin(months)] for f in frames]
                )
                matches = _bin_record_keys(frame.loc[overlap]).isin(
                    _bin_record_keys(yearly)
                )
                overlap.loc[overlap] = matches
                if matches.any():
                    logger.warning(
                        "Using yearly OGOR-A rows instead of %s for matching records in %s",
                        current.name,
                        sorted(set(periods[overlap])),
                    )
            frame = frame.loc[in_range & ~overlap]
            if frame.empty:
                continue
        else:
            historical_months.update(periods.dropna().unique().tolist())
        frames.append(frame)

    if not frames:
        raise FileNotFoundError(f"No OGOR .bin production files found in {bin_dir}")

    df = pd.concat(frames, ignore_index=True)

    df["LEASE_NUMBER"] = (
        df["LEASE_NUMBER"]
        .astype(str)
        .str.strip()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.upper()
    )
    df["MON_O_PROD_VOL"] = pd.to_numeric(
        df["MON_O_PROD_VOL"].astype(str).str.replace('"', "", regex=False).str.strip(),
        errors="coerce",
    ).fillna(0.0)
    df["DAYS_ON_PROD"] = _parse_days_on_prod(df["DAYS_ON_PROD"])
    for col in ("PRODUCT_CODE", "WELL_STAT_CD"):
        df[col] = (
            df[col]
            .astype(str)
            .str.strip()
            .str.replace('"', "", regex=False)
            .str.upper()
        )
    df["date"] = pd.to_datetime(df["PRODUCTION_DATE"], format="%Y%m", errors="coerce")
    return df


def detect_latest_ogor_month() -> pd.Timestamp:
    """Auto-detect the latest fully-available OGOR-A production month.

    Scans every OGOR-A ``.bin`` file (yearly ``ogora<year>delimit.bin`` plus the
    un-suffixed current-year ``ogoradelimit.bin``) and returns the month-start
    of the maximum ``PRODUCTION_DATE`` period found. Reads from data, never
    hardcoded.
    """
    bin_dir = _ogor_bin_dir()
    max_period: int | None = None
    for bin_path in sorted(bin_dir.glob("ogora*delimit.bin")):
        if ".bak" in bin_path.name:
            continue
        frame = read_ogor_history(bin_path)
        periods = _parse_production_month(frame["PRODUCTION_DATE"]).dropna()
        if len(periods):
            file_max = int(periods.max())
            if max_period is None or file_max > max_period:
                max_period = file_max
    if max_period is None:
        raise FileNotFoundError(f"No OGOR .bin files found in {bin_dir}")
    return pd.Timestamp(f"{max_period // 100}-{max_period % 100:02d}-01")


def month_end_str(month_start: pd.Timestamp) -> str:
    """Return the YYYY-MM-DD of the last day of ``month_start``'s month."""
    return str((month_start + pd.offsets.MonthEnd(0)).date())


def ensure_ogor_loader() -> str:
    """If OGOR zips are missing, monkeypatch the loader to read .bin instead.

    Returns a short string describing which source is used (for the report).
    """
    if _zips_present():
        return "BSEE OGOR-A yearly zip archives"
    v30_reproducer.load_ogor_production = load_ogor_from_bin  # type: ignore[assignment]
    # The financial reproducer imported the symbol by reference; patch there too.
    import worldenergydata.lower_tertiary.v30_financial_reproducer as fin

    fin.load_ogor_production = load_ogor_from_bin  # type: ignore[assignment]
    return "BSEE OGOR-A pickled .bin DataFrames (zip archives absent in checkout)"


# ---------------------------------------------------------------------------
# Operations timeline from WAR + OGOR
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=4)
def _read_war_bin(name: str) -> pd.DataFrame:
    """Read a WAR .bin once and memoize it.

    The WAR tables (~64MB combined) are read for every lease and every window;
    deriving operations for a multi-lease field otherwise deserializes the same
    pickles dozens of times. Callers copy before mutating, so caching is safe.
    """
    war_dir = get_module_data_safe("bsee") / "bin" / "war"
    return pd.read_pickle(war_dir / name)


def _norm_lease(s: pd.Series) -> pd.Series:
    return (
        s.astype(str)
        .str.strip()
        .str.upper()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
    )


def derive_first_production_dates(
    lease_num: str, end_date: str = "2025-05-31"
) -> pd.DataFrame:
    """First production month per API well for a lease (well-added events)."""
    end_year = max(2025, int(end_date[:4]))
    ogor = v30_reproducer.load_ogor_production(start_year=2000, end_year=end_year)
    ogor = ogor[(ogor["date"] >= "2000-09-01") & (ogor["date"] <= end_date)]
    ogor = ogor[ogor["LEASE_NUMBER"] == lease_num.upper()]
    ogor = ogor[ogor["MON_O_PROD_VOL"] > 0].copy()
    if ogor.empty:
        return pd.DataFrame(columns=["API_WELL_NUMBER", "date", "operation", "detail"])
    ogor["API_WELL_NUMBER"] = ogor["API_WELL_NUMBER"].astype(str).str.strip()
    first = (
        ogor.sort_values("date")
        .groupby("API_WELL_NUMBER", as_index=False)["date"]
        .min()
    )
    first["operation"] = "Well online (first production)"
    first["detail"] = first["API_WELL_NUMBER"].apply(lambda a: f"API {a}")
    return first[["API_WELL_NUMBER", "date", "operation", "detail"]]


def derive_war_operations(lease_num: str, end_date: str = "2025-05-31") -> pd.DataFrame:
    """Critical well operations from WAR data for a lease.

    Returns completion and intervention milestones, including temporary and
    permanent abandonment. Each row: API_WELL_NUMBER, date, operation, detail.
    WAR labels are legacy display strings; their inferred/unknown provenance
    is recorded in ``bsee/analysis/data/war_activity_codes.yml``.
    """
    main = _read_war_bin("mv_war_main.bin")
    prop = _read_war_bin("mv_war_main_prop.bin")

    main = main.copy()
    main["SURF_LEASE_NUM"] = _norm_lease(main["SURF_LEASE_NUM"])
    main = main[main["SURF_LEASE_NUM"] == lease_num.upper()]
    if main.empty:
        return pd.DataFrame(columns=["API_WELL_NUMBER", "date", "operation", "detail"])

    j = main.merge(
        prop[["SN_WAR", "WELL_ACTIVITY_CD"]],
        on="SN_WAR",
        how="left",
    )
    j["act"] = j["WELL_ACTIVITY_CD"].astype(str).str.strip().str.upper()
    j["date"] = pd.to_datetime(j["WAR_START_DT"], errors="coerce")
    j["API_WELL_NUMBER"] = j["API_WELL_NUMBER"].astype(str).str.strip()
    # A missing display name must not discard a dated operation for a known
    # API. Names supply display details, not milestone identity.
    j["WELL_NAME"] = j["WELL_NAME"].fillna("").astype(str).str.strip()
    j = j.dropna(subset=["date"])
    j = j[j["date"] <= end_date]

    rows: list[dict] = []
    # For each well + activity-code, take the earliest WAR date as the
    # milestone for that operation phase (deterministic).
    grouped = (
        j.groupby(["API_WELL_NUMBER", "act"], as_index=False)
        .agg(
            date=("date", "min"),
            WELL_NAME=("WELL_NAME", lambda names: next((n for n in names if n), "")),
        )
        .sort_values("date")
    )
    for _, r in grouped.iterrows():
        code = r["act"]
        # Drilling (DRL) is sourced from drilling-data spud dates (more
        # complete + cost-aligned) via derive_spud_milestones; keep only
        # completions and interventions from WAR here to avoid duplicates.
        if code == "COM" or code in INTERVENTION_CODES:
            label = _war_activity_labels().get(code, code)
            well = str(r["WELL_NAME"]).strip()
            rows.append(
                {
                    "API_WELL_NUMBER": r["API_WELL_NUMBER"],
                    "date": r["date"],
                    "operation": label,
                    "detail": (
                        f"{well} ({r['API_WELL_NUMBER']})"
                        if well
                        else f"API {r['API_WELL_NUMBER']}"
                    ),
                }
            )
    return pd.DataFrame(
        rows, columns=["API_WELL_NUMBER", "date", "operation", "detail"]
    )


def detect_reentries(lease_num: str, end_date: str = "2025-05-31") -> pd.DataFrame:
    """Detect re-entries / recompletions via API completion-suffix changes.

    BSEE encodes recompletions / re-entries as a new completion suffix on the
    same wellbore (e.g. ``...3300`` -> ``...3301``). The first WAR/production
    record for a non-zero suffix on an existing wellbore marks a re-entry.
    """
    main = _read_war_bin("mv_war_main.bin").copy()
    main["SURF_LEASE_NUM"] = _norm_lease(main["SURF_LEASE_NUM"])
    main = main[main["SURF_LEASE_NUM"] == lease_num.upper()]
    if main.empty:
        return pd.DataFrame(columns=["API_WELL_NUMBER", "date", "operation", "detail"])
    main["date"] = pd.to_datetime(main["WAR_START_DT"], errors="coerce")
    main["API_WELL_NUMBER"] = main["API_WELL_NUMBER"].astype(str).str.strip()
    main = main.dropna(subset=["date"])
    main = main[main["date"] <= end_date]

    # Wellbore = first 12 digits of API; suffix = remaining digits.
    main["wellbore"] = main["API_WELL_NUMBER"].str[:12]
    main["suffix"] = main["API_WELL_NUMBER"].str[12:]
    rows: list[dict] = []
    for wb, grp in main.groupby("wellbore"):
        suffixes = sorted(grp["suffix"].dropna().unique())
        nonzero = [s for s in suffixes if s and s.strip("0")]
        for sfx in nonzero:
            sub = grp[grp["suffix"] == sfx]
            first_date = sub["date"].min()
            well = str(sub["WELL_NAME"].iloc[0]).strip()
            api = sub["API_WELL_NUMBER"].iloc[0]
            rows.append(
                {
                    "API_WELL_NUMBER": api,
                    "date": first_date,
                    "operation": "Re-entry / recompletion",
                    "detail": f"{well} ({api}, suffix {sfx})",
                }
            )
    return pd.DataFrame(
        rows, columns=["API_WELL_NUMBER", "date", "operation", "detail"]
    )


def derive_spud_milestones(dev_name: str, end_date: str = "2025-05-31") -> pd.DataFrame:
    """Drilling (spud) milestones from the V30 drilling data for a development.

    The WAR feed only reaches back to ~2014, so it misses early appraisal
    bores — yet the cashflow model dates D&C capital from ``WELL_SPUD_DATE``
    (``_get_dev_dnc_dates``). Pulling spud dates from the SAME drilling source
    the cost model uses makes the annotations align with the early outflows
    (e.g. Julia's 2008 appraisal bore), closing that gap. One marker per
    wellbore spud (re-drills/sidetracks each carry their own spud date).
    """
    from worldenergydata.lower_tertiary.v30_financial_reproducer import _norm_name
    from worldenergydata.lower_tertiary.v30_reproducer import (
        load_v30_drilling,
        load_v30_leases,
    )

    dnc = load_v30_drilling().copy()
    leases = load_v30_leases()
    lease_name_to_dev = dict(
        zip(leases["LEASE_NAME"].apply(_norm_name), leases["DEV_NAME"])
    )
    dnc["development"] = dnc["LEASE_NAME"].apply(_norm_name).map(lease_name_to_dev)
    dnc = dnc[dnc["development"] == dev_name].copy()
    dnc["date"] = pd.to_datetime(dnc["WELL_SPUD_DATE"], errors="coerce")
    dnc = dnc.dropna(subset=["date"])
    dnc = dnc[dnc["date"] <= end_date]
    rows: list[dict] = []
    for _, r in dnc.sort_values("date").iterrows():
        well = str(r.get("WELL_NAME", "")).strip()
        api = str(r.get("API_WELL_NUMBER", "")).strip()
        rows.append(
            {
                "API_WELL_NUMBER": api,
                "date": r["date"],
                "operation": "Drilling (spud)",
                "detail": well or api,
            }
        )
    return pd.DataFrame(
        rows, columns=["API_WELL_NUMBER", "date", "operation", "detail"]
    )


def leases_for_dev(dev_name: str) -> list[str]:
    """All V30 lease numbers mapped to *dev_name* (deterministic, sorted).

    Lets a multi-lease field (e.g. Jack St Malo spans 6 leases) be reported
    without the caller naming each lease — the operations timeline then covers
    every lease's wells, not just one.
    """
    from worldenergydata.lower_tertiary.v30_reproducer import load_v30_leases

    lz = load_v30_leases()
    return sorted(
        {
            str(ln).strip().upper()
            for ln, dev in zip(lz["LEASE_NUM"], lz["DEV_NAME"])
            if dev == dev_name and str(ln).strip()
        }
    )


def build_operations_timeline(
    leases: str | list[str],
    end_date: str = "2025-05-31",
    dev_name: str | None = None,
) -> pd.DataFrame:
    """Combined, de-duplicated, deterministic operations timeline for a field.

    ``leases`` may be a single lease number or a list (multi-lease fields).
    Drilling milestones come from the drilling data (spud dates, cost-aligned
    and complete back to first appraisal); WAR supplies completions and
    interventions (workover/recompletion/sidetrack). ``dev_name`` enables the
    drilling-data spud markers; without it, drilling falls back to WAR only.
    """
    if isinstance(leases, str):
        leases = [leases]
    parts: list[pd.DataFrame] = []
    for lease_num in leases:
        parts.append(derive_first_production_dates(lease_num, end_date))
        parts.append(derive_war_operations(lease_num, end_date))
        parts.append(detect_reentries(lease_num, end_date))
    if dev_name:
        parts.append(derive_spud_milestones(dev_name, end_date))
    non_empty = [p for p in parts if not p.empty]
    if not non_empty:
        return pd.DataFrame(columns=["API_WELL_NUMBER", "date", "operation", "detail"])
    ops = pd.concat(non_empty, ignore_index=True)
    # Collapse only TRULY identical events across leases. Key on the wellbore
    # API + date + operation (+ detail) so distinct wells that happen to share a
    # name/date are NOT merged (human-readable detail alone is unsafe identity).
    ops = ops.drop_duplicates(subset=["API_WELL_NUMBER", "date", "operation", "detail"])
    ops["month"] = ops["date"].dt.to_period("M").dt.to_timestamp()
    ops = ops.sort_values(["date", "operation"]).reset_index(drop=True)
    return ops
