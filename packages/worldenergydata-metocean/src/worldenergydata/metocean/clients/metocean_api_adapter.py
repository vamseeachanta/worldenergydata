"""Optional metocean-api adapter, limited to NORA3 and NorKyst800 (#1315).

metocean-api (MET Norway, LGPL-2.1-or-later, Python >= 3.11) is an optional
extra: ``pip install 'worldenergydata-metocean[metocean-api]'``. Importing
this module never imports the backend; it is loaded only on a cache miss.

Both datasets are regional model hindcasts, not station observations:
NORA3 (``NORA3_wave_sub``) covers the North, Norwegian and Barents Seas;
NorKyst800 (``NORKYST800``) covers the Norwegian coast.
"""

from __future__ import annotations

import hashlib
import json
import math
import numbers
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from worldenergydata.common.validation.validators import validate_date_format

from ..utils.validators import (
    validate_coordinates,
    validate_datetime_range,
    validate_parameters,
)

DATASETS = {"NORA3": "NORA3_wave_sub", "NorKyst800": "NORKYST800"}
DAY_FORMAT = "%Y-%m-%d"
INSTALL_HINT = "pip install 'worldenergydata-metocean[metocean-api]'"


def _real(value, name: str) -> float:
    # np.timedelta64 subclasses np.signedinteger, so numbers.Real accepts it.
    refused = (bool, np.bool_, np.timedelta64, np.datetime64)
    if isinstance(value, refused) or not isinstance(value, numbers.Real):
        raise TypeError(f"{name} must be a real number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return float(value)


def _day(value, name: str) -> datetime:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a YYYY-MM-DD string, got {value!r}")
    ok, error = validate_date_format(value, DAY_FORMAT)
    if not ok:
        raise ValueError(f"{name}: {error}")
    return datetime.strptime(value, DAY_FORMAT)


def _missing_days(index, start: str, end: str) -> list[str]:
    """Requested days (UTC) with no row in ``index``."""
    stamps = pd.DatetimeIndex(pd.to_datetime(index, errors="coerce"))
    if stamps.tz is not None:
        stamps = stamps.tz_convert("UTC").tz_localize(None)
    served = set(stamps.dropna().normalize())
    wanted = pd.date_range(start, end, freq="D")
    return [d.strftime(DAY_FORMAT) for d in wanted if d not in served]


def fetch_hindcast(
    dataset: str,
    *,
    lat,
    lon,
    start: str,
    end: str,
    variables: list[str],
    cache_dir,
) -> pd.DataFrame:
    """Return one hindcast time series at the grid point nearest (lat, lon).

    Accepted inputs: ``dataset`` is ``"NORA3"`` or ``"NorKyst800"``;
    ``lat``/``lon`` are finite real numbers (NumPy integers and floats
    included) in degrees within [-90, 90] / [-180, 180]; ``start``/``end``
    are ``YYYY-MM-DD`` strings (whole UTC days, both inclusive; the NORA3
    backend product parses only this form) with ``start <= end``;
    ``variables`` is a non-empty list of non-empty upstream variable names
    (case kept); ``cache_dir`` is a path. Booleans, NaN, None, masked
    values, complex numbers, datetime/timedelta objects (``np.datetime64``
    and ``np.timedelta64`` included) and malformed text are refused before
    any I/O. A backend result with no row on a requested day (NorKyst800
    skips a day it fails to open) raises ``ValueError`` and is not cached.

    The result is cached as CSV in ``cache_dir`` under a hash of the request;
    a complete cache hit needs no backend. Missing days trigger a refetch.
    NorKyst800 returns every depth level as
    ``<variable>_<depth>m`` columns; metocean-api 1.1.14 ignores a depth
    selection for this product, so the adapter offers none. The backend
    runs with ``cache_dir`` as the working directory, because it writes
    temporary files to ``./cache``.
    Raises ``ImportError`` naming the extra when the backend is missing.
    """
    if not isinstance(dataset, str) or dataset not in DATASETS:
        raise ValueError(f"dataset must be one of {sorted(DATASETS)}, got {dataset!r}")
    lat, lon = validate_coordinates(_real(lat, "lat"), _real(lon, "lon"))
    validate_datetime_range(_day(start, "start"), _day(end, "end"))
    if (
        not isinstance(variables, list)
        or not variables
        or not all(isinstance(v, str) and v.strip() for v in variables)
    ):
        raise ValueError("variables must be a non-empty list of names")
    validate_parameters(variables)
    if cache_dir is None:
        raise TypeError("cache_dir is required")
    cache = Path(cache_dir).resolve()

    request = {
        "product": DATASETS[dataset],
        "lat": lat,
        "lon": lon,
        "start_time": start,
        "end_time": end,
        "variable": list(variables),
    }
    key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    path = cache / f"{dataset}-{key[:16]}.csv"
    if path.exists():
        cached = pd.read_csv(path, index_col=0, parse_dates=True)
        if not _missing_days(cached.index, start, end):
            return cached

    try:
        from metocean_api.ts import TimeSeries
    except ImportError as exc:
        raise ImportError(f"metocean-api is not installed: {INSTALL_HINT}") from exc

    cache.mkdir(parents=True, exist_ok=True)
    series = TimeSeries(**request)
    previous = os.getcwd()
    os.chdir(cache)
    try:
        series.import_data(save_csv=False, save_nc=False, use_cache=False)
    finally:
        os.chdir(previous)
    data = series.data
    if data is None or data.empty:
        raise ValueError(f"metocean-api returned no data for {dataset}")
    # NorKyst800 skips a day whose file fails to open; never cache a gap.
    missing = _missing_days(data.index, start, end)
    if missing:
        raise ValueError(
            f"metocean-api returned no rows for {dataset} on {len(missing)} "
            f"requested day(s), missing: {', '.join(missing)}; nothing was cached"
        )
    partial = path.with_suffix(".partial")
    data.to_csv(partial)
    partial.replace(path)
    return pd.read_csv(path, index_col=0, parse_dates=True)
