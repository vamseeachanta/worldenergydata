"""Build screen inputs from BSEE OGOR-A well production already loaded by the repo.

OGOR-A reports monthly volumes per completion with its API well number,
operator of record and BOEM field code, so production is attributable to a
well without lease allocation. Column order is the repository's
``OGOR_COLUMN_NAMES`` (BSEE OGOR-A delimited layout); frames from
``load_ogor_bin`` and headerless BSEE ``ogora*delimit`` extracts both fit.

Method and limits: docs/data-sources/onshore/small-operator-screen.md,
section "BSEE OGOR-A input".
"""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

import pandas as pd

from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
)

OGOR_SOURCE = "BSEE OGOR-A monthly production by completion (public)"


def read_ogor_csv(paths: list[Path] | Path) -> pd.DataFrame:
    """Read headerless OGOR-A delimited extracts as text, keeping leading zeros."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    frames = [
        pd.read_csv(
            path,
            header=None,
            names=OGOR_COLUMN_NAMES,
            dtype=str,
            keep_default_na=False,
        )
        for path in paths
    ]
    return pd.concat(frames, ignore_index=True)


def _clean(value: object) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value).replace('"', "").strip()


def _volume(value: object) -> float | None:
    text = _clean(value)
    if not text:
        return None
    volume = float(text)
    if not math.isfinite(volume) or volume < 0:
        raise ValueError("OGOR oil volume must be finite and nonnegative")
    return volume


def _month(value: object) -> str:
    text = _clean(value)
    if len(text) != 6 or not text.isdigit():
        raise ValueError(f"OGOR production date must be YYYYMM: {text!r}")
    return f"{text[:4]}-{text[4:]}"


def screen_data_from_ogor(
    frame: pd.DataFrame,
    as_of: str,
    products: tuple[str, ...] = ("O",),
    source: str = OGOR_SOURCE,
) -> dict:
    """Return ``{"registry", "wells"}`` for :func:`run_screen` from OGOR-A rows.

    * ``well_key`` is the API well number; completions are summed per month.
    * Wells are kept when any row at or before ``as_of`` carries a product code
      in ``products``; that well's other rows (e.g. shut-in zeros) are kept so
      idle months stay observable.
    * Operator of record is the one on the well's latest row at or before
      ``as_of``. Registry counts are wells in the supplied extract, not a
      company's full portfolio.
    * ``first_production_year`` is the earliest ``FIRST_PROD_DATE`` across the
      well's completions; a blank or post-cutoff date leaves it missing, which
      the screen reports under ``excluded``.
    * OGOR-A carries no depth, so ``depth_ft`` is absent.
    """
    missing = set(OGOR_COLUMN_NAMES) - set(frame.columns)
    if missing:
        raise ValueError(f"OGOR frame lacks columns: {sorted(missing)}")
    cutoff = as_of.replace("-", "")
    seen: set[tuple[str, str, str]] = set()
    volumes: dict[str, dict[str, float | None]] = defaultdict(dict)
    latest: dict[str, tuple[str, str, str]] = {}
    fields: dict[str, set[str]] = defaultdict(set)
    first_dates: dict[str, list[str]] = defaultdict(list)
    product_wells: set[str] = set()
    for row in frame.itertuples(index=False):
        record = row._asdict()
        api = _clean(record["API_WELL_NUMBER"])
        month = _month(record["PRODUCTION_DATE"])
        if not api or month.replace("-", "") > cutoff:
            continue
        completion = _clean(record["COMPLETION_NAME"])
        if (api, completion, month) in seen:
            raise ValueError(f"duplicate OGOR record {api} {completion} {month}")
        seen.add((api, completion, month))
        oil = _volume(record["MON_O_PROD_VOL"])
        previous = volumes[api].get(month, 0.0)
        volumes[api][month] = (
            None if oil is None or previous is None else previous + oil
        )
        operator = _clean(record["OPERATOR_NUM"])
        if api not in latest or month >= latest[api][0]:
            latest[api] = (month, operator, _clean(record["SORT_NAME"]))
        if _clean(record["BOEM_FIELD"]):
            fields[api].add(_clean(record["BOEM_FIELD"]))
        if _clean(record["FIRST_PROD_DATE"]):
            first_dates[api].append(_clean(record["FIRST_PROD_DATE"]))
        if _clean(record["PRODUCT_CODE"]) in products:
            product_wells.add(api)

    wells, registry = [], {}
    for api in sorted(product_wells):
        _, operator, name = latest[api]
        if not operator:
            raise ValueError(f"well {api} has no operator of record")
        year = (
            min(int(text[:4]) for text in first_dates[api])
            if first_dates[api]
            else None
        )
        if year is not None and year > int(as_of[:4]):
            year = None
        # A well reported under two field codes has no single peer group.
        field = f"BSEE:{next(iter(fields[api]))}" if len(fields[api]) == 1 else None
        wells.append(
            {
                "well_key": api,
                "operator_no": operator,
                "field_key": field,
                "first_production_year": year,
                "depth_ft": None,
                "source": source,
                "production_basis": "well",
                "production": [
                    {"month": month, "oil_bbl": volumes[api][month]}
                    for month in sorted(volumes[api])
                ],
            }
        )
        entry = registry.setdefault(
            operator,
            {
                "operator_no": operator,
                "operator_name": name,
                "well_count_total": 0,
                "source": f"{source}; wells in supplied extract",
            },
        )
        entry["well_count_total"] += 1
    return {"registry": [registry[key] for key in sorted(registry)], "wells": wells}
