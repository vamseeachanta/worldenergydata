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
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

from worldenergydata.bsee.data.production_duplicates import (
    OGOR_RECORD_KEY,
    check_production_duplicates,
)
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
)

from .screen import _month as month_index

OGOR_SOURCE = "BSEE OGOR-A monthly production by completion (public)"


def read_ogor_csv(paths: list[Path] | Path) -> pd.DataFrame:
    """Read headerless OGOR-A delimited extracts as text, keeping leading zeros.

    An exact copy of a record across or within the files is dropped and counted
    in ``attrs["duplicate_rows_dropped"]``; the same OGOR-A record key with
    different values raises ``DuplicateProductionError`` (PRO-140).
    """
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
    return check_production_duplicates(
        pd.concat(frames, ignore_index=True), OGOR_RECORD_KEY, source="OGOR-A extract"
    )


def _clean(value: object) -> str:
    if pd.isna(value):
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
    if not re.fullmatch(r"[0-9]{6}", text):
        raise ValueError(f"OGOR production date must be YYYYMM: {text!r}")
    return f"{text[:4]}-{text[4:]}"


def _first_production(value: object) -> date | None:
    text = _clean(value)
    if not text:
        return None
    try:
        if not re.fullmatch(r"[0-9]{8}", text):
            raise ValueError
        return date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError as exc:
        raise ValueError(
            f"invalid FIRST_PROD_DATE (expected YYYYMMDD): {text!r}"
        ) from exc


def screen_data_from_ogor(
    frame: pd.DataFrame,
    as_of: str,
    products: tuple[str, ...] = ("O",),
    source: str = OGOR_SOURCE,
    *,
    well_first_production_dates: dict[str, str] | None = None,
) -> dict:
    """Return ``{"registry", "wells"}`` for :func:`run_screen` from OGOR-A rows.

    * ``well_key`` is the API well number; completions are summed per month.
    * Wells are kept when any row at or before ``as_of`` carries a product code
      in ``products``; that well's other rows (e.g. shut-in zeros) are kept so
      idle months stay observable.
    * Operator of record is the single operator in the latest month through
      ``as_of``. Registry counts are wells in the supplied extract, not a
      company's full portfolio.
    * Well vintage requires an independently verified YYYYMMDD by API in
      well_first_production_dates. The extract alone cannot establish it.
      Missing and post-cutoff dates leave the well out of the peer pool.
    * OGOR-A carries no depth, so ``depth_ft`` is absent.
    """
    missing = set(OGOR_COLUMN_NAMES) - set(frame.columns)
    if missing:
        raise ValueError(f"OGOR frame lacks columns: {sorted(missing)}")
    # PRO-140: one completion can report several producing intervals in a
    # month, so (API, completion, month) is not a record key.  Exact copies
    # are dropped; the same OGOR-A record key with different values raises.
    frame = check_production_duplicates(
        frame, OGOR_RECORD_KEY, source="OGOR-A screen input"
    )
    cutoff = month_index(as_of)
    well_dates = (
        {} if well_first_production_dates is None else well_first_production_dates
    )
    if not isinstance(well_dates, dict):
        raise ValueError("well_first_production_dates must map API numbers to dates")
    volumes: dict[str, dict[str, float | None]] = defaultdict(dict)
    latest: dict[str, tuple[str, dict[str, str]]] = {}
    fields: dict[str, set[str]] = defaultdict(set)
    product_wells: set[str] = set()
    for row in frame.itertuples(index=False):
        record = row._asdict()
        api = _clean(record["API_WELL_NUMBER"])
        month = _month(record["PRODUCTION_DATE"])
        if month_index(month) > cutoff:
            continue
        if not api:
            raise ValueError("OGOR production requires API_WELL_NUMBER")
        # Validate the reported date without assigning it to the well.
        _first_production(record["FIRST_PROD_DATE"])
        oil = _volume(record["MON_O_PROD_VOL"])
        previous = volumes[api].get(month, 0.0)
        volumes[api][month] = (
            None if oil is None or previous is None else previous + oil
        )
        operator = _clean(record["OPERATOR_NUM"])
        if api not in latest or month > latest[api][0]:
            latest[api] = (month, {})
        if month == latest[api][0]:
            latest[api][1][operator] = _clean(record["SORT_NAME"])
        field = _clean(record["BOEM_FIELD"])
        if field:
            fields[api].add(field)
        if _clean(record["PRODUCT_CODE"]) in products:
            product_wells.add(api)

    wells, registry = [], {}
    for api in sorted(product_wells):
        month, operators = latest[api]
        if len(operators) != 1:
            raise ValueError(f"well {api} has conflicting operators in {month}")
        operator, name = next(iter(operators.items()))
        if not re.fullmatch(r"[0-9]{5}", operator) or operator == "00000":
            raise ValueError(f"well {api} has invalid OPERATOR_NUM: {operator!r}")
        first = _first_production(well_dates.get(api))
        year = first.year if first and first.isoformat()[:7] <= as_of else None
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
