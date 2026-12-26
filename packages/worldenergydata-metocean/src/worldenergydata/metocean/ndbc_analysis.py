# ABOUTME: Pure analysis functions for NDBC wave data processing (WRK-316).
# ABOUTME: Parsing, scatter matrices, seasonal filtering, Weibull fits, wave roses.
"""
NDBC Analysis Functions

Pure functional helpers for NDBC buoy data:
- stdmet_columns: Record keys of an NDBC stdmet header line.
- parse_stdmet_line: Parse one line from an NDBC stdmet text file.
- parse_stdmet_file: Parse a complete NDBC stdmet text file.
- build_scatter_matrix: Build an Hs/Tp scatter matrix.
- filter_by_season: Filter a DataFrame to specific calendar months.
- fit_weibull_hs: Fit a 2- or 3-parameter Weibull distribution to Hs data.
- wave_rose: Build a directional Hs breakdown from records.

No network I/O or database access is performed by any function in this module.
"""

from __future__ import annotations

import gzip
import logging
import pathlib
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd
from scipy.stats import weibull_min

from worldenergydata.metocean.constants import NDBC_MISSING_VALUES

logger = logging.getLogger(__name__)

# Default Hs and Tp bin edges for scatter matrices
_DEFAULT_HS_BINS: List[float] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
_DEFAULT_TP_BINS: List[float] = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20]
_MIN_WEIBULL_SAMPLES = 3


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


# Header names of the NDBC stdmet files, realtime and yearly historical, to
# the record keys. The yearly files use ``YYYY``/``YY``, ``WD`` and ``BAR`` in
# some years; see worldenergydata-wiki ``wiki/noaa/ndbc-standard-meteorological.md``.
_STDMET_HEADER_KEYS: Dict[str, str] = {
    "YY": "year",
    "YYYY": "year",
    "MM": "month",
    "DD": "day",
    "hh": "hour",
    "mm": "minute",
    "WDIR": "wdir",
    "WD": "wdir",
    "WSPD": "wspd",
    "GST": "gst",
    "WVHT": "hs",
    "DPD": "dpd",
    "APD": "apd",
    "MWD": "mwd",
    "PRES": "pres",
    "BAR": "pres",
    "ATMP": "atmp",
    "WTMP": "wtmp",
    "DEWP": "dewp",
    "VIS": "vis",
    "PTDY": "ptdy",
    "TIDE": "tide",
}
# The 19 columns of the realtime layout, read by position when no header is given.
_REALTIME_COLUMNS: List[str] = [
    "year",
    "month",
    "day",
    "hour",
    "minute",
    "wdir",
    "wspd",
    "gst",
    "hs",
    "dpd",
    "apd",
    "mwd",
    "pres",
    "atmp",
    "wtmp",
    "dewp",
    "vis",
    "ptdy",
    "tide",
]
_VALUE_KEYS = _REALTIME_COLUMNS[5:]


def stdmet_columns(line: str) -> Optional[List[Optional[str]]]:
    """
    Return the record keys of an NDBC stdmet header line, or ``None``.

    A header line starts with ``YY``, ``YYYY`` or ``#YY``. The units line
    (``#yr mo ...``) and data lines are not headers. A header name that is
    not a known stdmet column maps to ``None`` and its column is not read.
    """
    tokens = line.split()
    if not tokens or tokens[0].lstrip("#") not in ("YY", "YYYY"):
        return None
    tokens[0] = tokens[0].lstrip("#")
    return [_STDMET_HEADER_KEYS.get(t) for t in tokens]


def parse_stdmet_line(
    line: str, columns: Optional[Sequence[Optional[str]]] = None
) -> Optional[Dict[str, Any]]:
    """
    Parse one line from an NDBC standard meteorological text file.

    Comment lines (``#``) and lines with fewer than 5 tokens return ``None``.

    ``columns`` are the record keys of the file's header, from
    :func:`stdmet_columns`; :func:`parse_stdmet_file` passes them. The
    yearly historical files differ from the realtime layout: they have no
    PTDY, years before 2005 have no minute column, and years before 2000
    have no TIDE. With ``columns`` a line must have one token per column,
    otherwise ``ValueError`` is raised; a missing minute column reads as 0.

    Without ``columns`` the line is read by position in the 19-column
    realtime layout:
        0: YY, 1: MM, 2: DD, 3: hh, 4: mm,
        5: WDIR, 6: WSPD, 7: GST, 8: WVHT (hs),
        9: DPD, 10: APD, 11: MWD, 12: PRES,
        13: ATMP, 14: WTMP, 15: DEWP, 16: VIS, 17: PTDY, 18: TIDE

    Returns:
        dict with keys ``observation_time``, ``hs``, ``dpd``, ``apd``,
        ``mwd``, ``wtmp``, ``wdir``, ``wspd``, ``gst``, ``pres``,
        ``atmp``, ``dewp``, ``vis``, ``ptdy``, ``tide``; values may
        be ``None`` for missing-value sentinels or absent columns.
    """
    if not line or line.startswith("#"):
        return None

    parts = line.split()
    if len(parts) < 5:
        return None

    if columns is None:
        names: Sequence[Optional[str]] = _REALTIME_COLUMNS
    else:
        if len(parts) != len(columns):
            raise ValueError(
                f"stdmet line has {len(parts)} tokens, the header has {len(columns)} columns"
            )
        names = columns
    tokens = {
        name: parts[i]
        for i, name in enumerate(names)
        if name is not None and i < len(parts)
    }

    def _val(key: str) -> Optional[float]:
        raw = tokens.get(key)
        if raw is None or raw in NDBC_MISSING_VALUES:
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    try:
        year = int(tokens["year"])
        month = int(tokens["month"])
        day = int(tokens["day"])
        hour = int(tokens["hour"])
        minute = int(tokens.get("minute", "0"))
    except (ValueError, KeyError):
        return None

    if year < 100:
        year = 2000 + year if year < 50 else 1900 + year

    try:
        obs_time = datetime(year, month, day, hour, minute)
    except ValueError:
        return None

    record: Dict[str, Any] = {"observation_time": obs_time}
    record.update({key: _val(key) for key in _VALUE_KEYS})
    return record


def parse_stdmet_file(
    path: Union[str, pathlib.Path],
) -> List[Dict[str, Any]]:
    """
    Parse a complete NDBC standard meteorological text file.

    Reads every non-comment line through :func:`parse_stdmet_line`, by the
    columns of the last header line read (:func:`stdmet_columns`); lines
    before any header are read in the 19-column realtime layout.
    Supports plain ``.txt`` and gzip-compressed ``.txt.gz`` files.
    Returns an empty list when the file is absent (does not raise).

    Args:
        path: Filesystem path to the NDBC stdmet file.

    Returns:
        List of record dicts (may be empty).
    """
    file_path = pathlib.Path(path)
    if not file_path.exists():
        logger.warning("NDBC data file not found: %s", file_path)
        return []

    try:
        if file_path.suffix == ".gz":
            with gzip.open(file_path, "rt", encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        else:
            with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
    except OSError as exc:
        logger.error("Failed to read NDBC file %s: %s", file_path, exc)
        return []

    records: List[Dict[str, Any]] = []
    columns: Optional[List[Optional[str]]] = None
    for line in lines:
        header = stdmet_columns(line)
        if header is not None:
            columns = header
            continue
        rec = parse_stdmet_line(line.rstrip("\n"), columns)
        if rec is not None:
            records.append(rec)

    logger.debug("Parsed %d records from %s", len(records), file_path)
    return records


# ---------------------------------------------------------------------------
# Scatter matrix
# ---------------------------------------------------------------------------


def build_scatter_matrix(
    records: Sequence[Dict[str, Any]],
    hs_bins: Optional[Sequence[float]] = None,
    tp_bins: Optional[Sequence[float]] = None,
    normalize: bool = False,
) -> np.ndarray:
    """
    Build a 2-D Hs/Tp wave scatter matrix from record dicts.

    Records missing ``"hs"`` or ``"tp"`` keys (or with ``None`` values)
    are silently skipped.  Out-of-range values are also skipped.

    Args:
        records: Sequence of dicts with ``"hs"`` and ``"tp"`` floats.
        hs_bins: Bin edges for Hs (m). Defaults to 0–10 m in 1 m steps.
        tp_bins: Bin edges for Tp (s). Defaults to 0–20 s in 2 s steps.
        normalize: If True, divide counts by total so entries sum to 1.0.

    Returns:
        numpy.ndarray of shape ``(len(hs_bins)-1, len(tp_bins)-1)``.
    """
    hs_edges = np.asarray(hs_bins if hs_bins is not None else _DEFAULT_HS_BINS)
    tp_edges = np.asarray(tp_bins if tp_bins is not None else _DEFAULT_TP_BINS)

    n_hs = len(hs_edges) - 1
    n_tp = len(tp_edges) - 1
    matrix = np.zeros((n_hs, n_tp), dtype=float)

    for rec in records:
        hs = rec.get("hs")
        tp = rec.get("tp")
        if hs is None or tp is None:
            continue
        try:
            hs = float(hs)
            tp = float(tp)
        except (TypeError, ValueError):
            continue

        i_hs = int(np.searchsorted(hs_edges, hs, side="right")) - 1
        i_tp = int(np.searchsorted(tp_edges, tp, side="right")) - 1

        if 0 <= i_hs < n_hs and 0 <= i_tp < n_tp:
            matrix[i_hs, i_tp] += 1.0

    if normalize:
        total = matrix.sum()
        if total > 0:
            matrix = matrix / total

    return matrix


# ---------------------------------------------------------------------------
# Seasonal filtering
# ---------------------------------------------------------------------------


def filter_by_season(
    df: pd.DataFrame,
    months: List[int],
    time_col: str = "time",
) -> pd.DataFrame:
    """
    Filter a DataFrame to rows whose timestamp falls in the given months.

    Args:
        df: DataFrame containing a datetime column.
        months: Integer month numbers (1=Jan … 12=Dec).
        time_col: Datetime column name. Defaults to ``"time"``.

    Returns:
        Filtered DataFrame copy. Empty if ``months`` is empty.
    """
    if not months:
        return df.iloc[0:0].copy()

    mask = df[time_col].dt.month.isin(months)
    return df.loc[mask].copy()


# ---------------------------------------------------------------------------
# Weibull distribution fit
# ---------------------------------------------------------------------------


def fit_weibull_hs(
    hs_values: Sequence[float],
    n_params: int = 2,
) -> Dict[str, float]:
    """
    Fit a Weibull distribution to significant wave height data.

    Uses ``scipy.stats.weibull_min``.  For a 2-parameter fit the
    location is fixed at zero (``floc=0``).

    Args:
        hs_values: Sequence of positive Hs floats (metres).
        n_params: 2 for 2-parameter (shape, scale);
                  3 for 3-parameter (shape, loc, scale).

    Returns:
        Dict with keys ``"shape"``, ``"scale"`` (and ``"loc"`` for n_params=3).

    Raises:
        ValueError: Empty input, fewer than 3 samples, or invalid n_params.
    """
    if n_params not in (2, 3):
        raise ValueError(f"n_params must be 2 or 3, got {n_params!r}")

    data = [v for v in hs_values if v is not None]
    if len(data) == 0:
        raise ValueError("hs_values must not be empty")
    if len(data) < _MIN_WEIBULL_SAMPLES:
        raise ValueError(
            f"Need at least {_MIN_WEIBULL_SAMPLES} data points "
            f"for Weibull fit, got {len(data)}"
        )

    arr = np.asarray(data, dtype=float)
    # A negative or missing Hs is not a sea state; the fit absorbed it.
    if not np.all(np.isfinite(arr) & (arr >= 0)):
        raise ValueError("hs_values must be finite and nonnegative")
    if n_params == 2:
        shape, _loc, scale = weibull_min.fit(arr, floc=0)
        return {"shape": float(shape), "scale": float(scale)}
    else:
        shape, loc, scale = weibull_min.fit(arr)
        return {"shape": float(shape), "loc": float(loc), "scale": float(scale)}


# ---------------------------------------------------------------------------
# Directional wave rose
# ---------------------------------------------------------------------------


def _build_sector_labels(n_sectors: int) -> List[str]:
    """Build evenly-spaced directional sector labels (e.g. '0-45deg')."""
    width = 360.0 / n_sectors
    return [f"{i * width:.0f}-{(i + 1) * width:.0f}deg" for i in range(n_sectors)]


def wave_rose(
    records: Sequence[Dict[str, Any]],
    n_sectors: int = 8,
    direction_key: str = "mwd",
    hs_key: str = "hs",
) -> Dict[str, Any]:
    """
    Compute a directional wave rose from observation records.

    Groups records into ``n_sectors`` evenly-spaced sectors (0–360 deg)
    and computes mean Hs and occurrence frequency per sector.

    Args:
        records: Dicts with Hs and direction keys.
        n_sectors: Number of directional sectors (default 8).
        direction_key: Direction key name. Defaults to ``"mwd"``.
        hs_key: Wave height key name. Defaults to ``"hs"``.

    Returns:
        Dict with keys ``"sectors"``, ``"mean_hs"``, ``"frequency"``,
        ``"count"``, and ``"n_sectors"``.
    """
    width = 360.0 / n_sectors
    sector_labels = _build_sector_labels(n_sectors)
    sector_hs: Dict[str, List[float]] = {s: [] for s in sector_labels}

    valid_total = 0
    for rec in records:
        direction = rec.get(direction_key)
        hs = rec.get(hs_key)
        if direction is None or hs is None:
            continue
        try:
            direction = float(direction) % 360.0
            hs = float(hs)
        except (TypeError, ValueError):
            continue

        sector_idx = int(direction / width) % n_sectors
        sector_hs[sector_labels[sector_idx]].append(hs)
        valid_total += 1

    mean_hs: Dict[str, float] = {}
    frequency: Dict[str, float] = {}
    count: Dict[str, int] = {}

    for label in sector_labels:
        vals = sector_hs[label]
        count[label] = len(vals)
        mean_hs[label] = float(np.mean(vals)) if vals else 0.0
        frequency[label] = len(vals) / valid_total if valid_total > 0 else 0.0

    return {
        "sectors": sector_labels,
        "mean_hs": mean_hs,
        "frequency": frequency,
        "count": count,
        "n_sectors": n_sectors,
    }


__all__ = [
    "build_scatter_matrix",
    "filter_by_season",
    "fit_weibull_hs",
    "parse_stdmet_file",
    "parse_stdmet_line",
    "stdmet_columns",
    "wave_rose",
]


# ---------------------------------------------------------------------------
# MCP tool metocean_weibull_hs (issue 2383)
# ---------------------------------------------------------------------------

WEIBULL_HS_TOOL = "metocean_weibull_hs"
WEIBULL_HS_VERSION = "1.0.0"
_HS_MIN_SAMPLES = 30
_HS_MAX_SAMPLES = 200_000
_MAX_PROBABILITIES = 100
WEIBULL_HS_INPUT_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["hs_m", "n_params"],
    "properties": {
        "hs_m": {
            "type": "array",
            "minItems": _HS_MIN_SAMPLES,
            "maxItems": _HS_MAX_SAMPLES,
            "items": {"type": "number", "exclusiveMinimum": 0},
            "description": (
                "Significant wave height samples in metres (m), each > 0; "
                "30 to 200,000 values."
            ),
        },
        "n_params": {
            "type": "integer",
            "enum": [2, 3],
            "description": (
                "2: shape and scale (m), location fixed at 0 m; "
                "3: shape, scale (m) and location (m) all fitted."
            ),
        },
        "exceedance_probabilities": {
            "type": "array",
            "maxItems": _MAX_PROBABILITIES,
            "items": {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 1},
            "description": (
                "Optional probabilities of exceedance, dimensionless fractions "
                "strictly between 0 and 1; Hs (m) is returned at each."
            ),
        },
    },
}
WEIBULL_HS_NOTES = (
    "Maximum-likelihood fit with scipy.stats.weibull_min.fit "
    "(floc=0 for two parameters).",
    "Hs at exceedance probability p: location + scale * (-ln p) ** (1 / shape), "
    "the inverse survival function of the fitted distribution.",
    "Probabilities are per sample: with 3-hourly samples, p = 1e-3 is exceeded "
    "on average once in 1,000 sea states. This is not a return-period analysis.",
)


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and bool(np.isfinite(value))
    )


def _weibull_schema_problem(payload: Dict[str, Any]) -> Optional[tuple]:
    """Check WEIBULL_HS_INPUT_SCHEMA without a runtime jsonschema dependency.

    Also refuses non-finite numbers, which JSON cannot carry. Tests confirm the
    result agrees with a Draft 2020-12 validator.
    """
    props = WEIBULL_HS_INPUT_SCHEMA["properties"]
    for name in sorted(map(str, payload)):
        if name not in props:
            return name, f"unknown field {name!r}; accepted: {', '.join(props)}"
    for name in WEIBULL_HS_INPUT_SCHEMA["required"]:
        if name not in payload:
            return name, f"{name} is required"
    hs = payload["hs_m"]
    if not isinstance(hs, list):
        return "hs_m", "hs_m must be a list of numbers in metres"
    if not _HS_MIN_SAMPLES <= len(hs) <= _HS_MAX_SAMPLES:
        return "hs_m", (
            f"hs_m needs {_HS_MIN_SAMPLES} to {_HS_MAX_SAMPLES:,} values, "
            f"got {len(hs)}"
        )
    for i, value in enumerate(hs):
        if not _is_number(value) or value <= 0:
            return f"hs_m[{i}]", f"Hs must be a finite number > 0 m, got {value!r}"
    n_params = payload["n_params"]
    if isinstance(n_params, bool) or n_params not in (2, 3):
        return "n_params", f"n_params must be 2 or 3, got {n_params!r}"
    if "exceedance_probabilities" in payload:
        probs = payload["exceedance_probabilities"]
        if not isinstance(probs, list):
            return "exceedance_probabilities", "must be a list of numbers"
        if len(probs) > _MAX_PROBABILITIES:
            return "exceedance_probabilities", (
                f"at most {_MAX_PROBABILITIES} probabilities, got {len(probs)}"
            )
        for i, value in enumerate(probs):
            if not _is_number(value) or not 0 < value < 1:
                return f"exceedance_probabilities[{i}]", (
                    f"probability must be strictly between 0 and 1, got {value!r}"
                )
    return None


def _weibull_refusal(field: str, message: str) -> Dict[str, Any]:
    return {
        "tool": WEIBULL_HS_TOOL,
        "version": WEIBULL_HS_VERSION,
        "error": {"field": field, "message": message},
    }


def weibull_hs_at_exceedance(fit: Dict[str, float], probability: float) -> float:
    """Hs (m) exceeded with ``probability`` under a ``fit_weibull_hs`` result."""
    loc = fit.get("loc", 0.0)
    return float(loc + fit["scale"] * (-np.log(probability)) ** (1.0 / fit["shape"]))


def mcp_tool(payload: Dict[str, Any]) -> Dict[str, Any]:
    """JSON in, JSON out wrapper for :func:`fit_weibull_hs` (``metocean_weibull_hs``).

    Input that fails ``WEIBULL_HS_INPUT_SCHEMA`` is refused with the field
    name (``hs_m[i]`` for one sample), never clipped or dropped.
    """
    import scipy

    if not isinstance(payload, dict):
        return _weibull_refusal("payload", "payload must be a JSON object")
    problem = _weibull_schema_problem(payload)
    if problem:
        return _weibull_refusal(*problem)
    n_params = int(payload["n_params"])
    fit = fit_weibull_hs([float(v) for v in payload["hs_m"]], n_params=n_params)
    probabilities = payload.get("exceedance_probabilities", [])
    return {
        "tool": WEIBULL_HS_TOOL,
        "version": WEIBULL_HS_VERSION,
        "n_samples": len(payload["hs_m"]),
        "n_params": n_params,
        "shape": fit["shape"],
        "scale_m": fit["scale"],
        "location_m": fit.get("loc", 0.0),
        "hs_at_exceedance": [
            {"probability": p, "hs_m": weibull_hs_at_exceedance(fit, p)}
            for p in probabilities
        ],
        "notes": list(WEIBULL_HS_NOTES),
        "source": {
            "data": "Caller-supplied samples; no data bundled.",
            "method": "scipy.stats.weibull_min maximum-likelihood fit",
            "address": "https://docs.scipy.org/doc/scipy/reference/generated/"
            "scipy.stats.weibull_min.html",
            "library": f"SciPy {scipy.__version__} (BSD-3-Clause)",
            "licence": "Code MIT (worldenergydata); results carry no third-party data.",
        },
    }
