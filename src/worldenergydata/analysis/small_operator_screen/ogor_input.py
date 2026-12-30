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

import re
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd
from pandas.api.types import is_float, is_integer

from worldenergydata.bsee.data.production_duplicates import (
    OGOR_RECORD_KEY,
    check_production_duplicates,
)
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
)
from worldenergydata.common.validation import validate_api_number

from .screen import _month as month_index
from .screen import _number, _text

OGOR_SOURCE = "BSEE OGOR-A monthly production by completion (public)"
# BSEE OGOR-A field values, Product Code (checked 2026-12-28).
# https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorAFields
PRODUCT_CODES = frozenset({"G", "O", "S", "T", "U"})

# pandas read_csv defaults, case-folded, plus the pandas missing date marker.
# Apply only to field identity. Other OGOR columns retain their own validation.
MISSING_FIELDS = frozenset(
    (
        "",
        "na",
        "n/a",
        "<na>",
        "null",
        "none",
        "nan",
        "-nan",
        "nat",
        "#na",
        "#n/a",
        "#n/a n/a",
        "1.#ind",
        "-1.#ind",
        "1.#qnan",
        "-1.#qnan",
    )
)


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
    """Trim OGOR text or stringify integer and floating point scalars.

    None, NaN, pandas NA and NaT remain missing as blank text.
    """
    if value is None or value is pd.NA or value is pd.NaT:
        return ""
    if isinstance(value, str):
        text = value.strip()
        if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
            return text[1:-1].strip()
        return text
    # pandas excludes booleans and timedeltas, including NumPy integer-like
    # durations. Never turn arbitrary objects into identifiers or measurements.
    if is_integer(value) or is_float(value):
        return "" if pd.isna(value) else str(value)
    raise ValueError("expected an OGOR text or numeric cell")


def _volume(value: object) -> float | None:
    """Read finite nonnegative numbers or decimal text. Missing cells give None."""
    text = _clean(value)
    if not text:
        return None
    if isinstance(value, str) and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        raise ValueError("OGOR volume must be a nonnegative decimal")
    return _number(float(text), "OGOR volume")


def _month(value: object) -> str:
    text = _clean(value)
    if not re.fullmatch(r"[0-9]{6}", text):
        raise ValueError(f"OGOR production date must be YYYYMM: {text!r}")
    return f"{text[:4]}-{text[4:]}"


def _first_production(value: object) -> date | None:
    """Read YYYYMMDD text or an integral number. Blanks and nulls give None."""
    # A blank lease date makes pandas infer floats for the whole column.
    if is_float(value) and value.is_integer():
        value = int(value)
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
    well_first_production_dates: dict[str, object] | None = None,
) -> dict:
    """Return ``{"registry", "wells"}`` for :func:`run_screen` from OGOR-A rows.

    * Supply an OGOR-A DataFrame, a YYYY-MM cutoff, a nonempty tuple of
      OGOR product codes and a nonblank printable source. Months (YYYYMM) and
      dates (YYYYMMDD) accept digit strings and integers. Dates also accept
      integral floats. Volumes are nonnegative finite numbers or decimal
      text. Blank or null dates and volumes supply no production evidence.
    * ``well_key`` is the 12-digit API well number (text or integer).
      Completions are summed per month.
    * BOEM field codes are text or integers. After trimming, codes must be
      printable, at most eight characters and free of double quotes.
      Nulls, blanks and serialized missing markers supply no field evidence.
      Exactly one distinct code is needed per well.
    * Wells are kept when any row at or before ``as_of`` carries a product code
      in ``products``; that well's other rows (e.g. shut-in zeros) are kept so
      idle months stay observable.
    * Operator of record is the single operator in the latest month through
      ``as_of``. Accept five-digit text or integral numbers from 1 to 99999.
      Registry counts cover only the wells in the supplied extract.
    * Optional ``well_first_production_dates`` maps 12-digit API strings
      to independent YYYYMMDD well dates. The extract alone cannot date a well.
      Missing dates and dates after the cutoff or the earliest positive
      oil or gas month for that API leave the well out of the peer pool.
    * OGOR-A carries no depth, so ``depth_ft`` is absent.
    """
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("OGOR input must be a DataFrame")
    cutoff = month_index(_text(as_of, "cutoff month"))
    if not _text(source, "OGOR source").isprintable():
        raise ValueError("OGOR source must be printable text")
    if not isinstance(products, tuple) or not products:
        raise ValueError("products must be a nonempty tuple of OGOR product codes")
    for product in products:
        if _text(product, "product") not in PRODUCT_CODES:
            raise ValueError(f"invalid OGOR product code: {product!r}")
    missing = set(OGOR_COLUMN_NAMES) - set(frame.columns)
    if missing:
        raise ValueError(f"OGOR frame lacks columns: {sorted(missing)}")
    # PRO-140: one completion can report several producing intervals in a
    # month, so (API, completion, month) is not a record key.  Exact copies
    # are dropped; the same OGOR-A record key with different values raises.
    try:
        frame = check_production_duplicates(
            frame, OGOR_RECORD_KEY, source="OGOR-A screen input"
        )
    except TypeError as exc:
        raise ValueError("OGOR rows must contain unmasked scalar cells") from exc
    well_dates = (
        {} if well_first_production_dates is None else well_first_production_dates
    )
    if not isinstance(well_dates, dict):
        raise ValueError("well_first_production_dates must map API numbers to dates")
    verified = {}
    for api, value in well_dates.items():
        if (
            not re.fullmatch(r"[0-9]+", _text(api, "API_WELL_NUMBER"))
            or not validate_api_number(api, required_length=12)[0]
        ):
            raise ValueError(f"invalid API_WELL_NUMBER in well dates: {api!r}")
        verified[api] = _first_production(value)
    first_positive: dict[str, str] = {}
    volumes: dict[str, dict[str, float | None]] = defaultdict(dict)
    latest: dict[str, tuple[str, dict[str, str]]] = {}
    fields: dict[str, set[str]] = defaultdict(set)
    product_wells: set[str] = set()
    for row in frame.itertuples(index=False):
        record = row._asdict()
        month = _month(record["PRODUCTION_DATE"])
        if month_index(month) > cutoff:
            continue
        api = _clean(record["API_WELL_NUMBER"])
        if (
            not re.fullmatch(r"[0-9]+", api)
            or not validate_api_number(api, required_length=12)[0]
        ):
            raise ValueError(
                f"OGOR production requires a valid API_WELL_NUMBER: {api!r}"
            )
        # Validate the reported date without assigning it to the well.
        _first_production(record["FIRST_PROD_DATE"])
        oil = _volume(record["MON_O_PROD_VOL"])
        gas = _volume(record["MON_G_PROD_VOL"])
        # One producing completion bounds vintage even when another missing
        # completion makes the well's monthly total unknown.
        if (oil is not None and oil > 0) or (gas is not None and gas > 0):
            first_positive[api] = min(month, first_positive.get(api, month))
        previous = volumes[api].get(month, 0.0)
        volumes[api][month] = (
            None if oil is None or previous is None else previous + oil
        )
        # The binary loader can lose leading zeros. Restore them only for
        # numeric cells, before comparing operators across completions.
        raw = record["OPERATOR_NUM"]
        if is_integer(raw) or (is_float(raw) and raw.is_integer()):
            operator = f"{int(raw):05d}"
        else:
            operator = _clean(raw)
        if api not in latest or month > latest[api][0]:
            latest[api] = (month, {})
        if month == latest[api][0]:
            latest[api][1][operator] = _clean(record["SORT_NAME"])
        raw_field = record["BOEM_FIELD"]
        field = _clean(raw_field)
        if field.casefold() not in MISSING_FIELDS:
            if not is_integer(raw_field):
                _text(raw_field, "BOEM_FIELD")
            if len(field) > 8 or not field.isprintable() or '"' in field:
                raise ValueError(f"invalid OGOR BOEM_FIELD: {field!r}")
            fields[api].add(field)
        product = _clean(record["PRODUCT_CODE"])
        if product not in PRODUCT_CODES:
            raise ValueError(f"invalid OGOR PRODUCT_CODE: {product!r}")
        if product in products:
            product_wells.add(api)

    wells, registry = [], {}
    for api in sorted(product_wells):
        month, operators = latest[api]
        if len(operators) != 1:
            raise ValueError(f"well {api} has conflicting operators in {month}")
        operator, name = next(iter(operators.items()))
        if not re.fullmatch(r"[0-9]{5}", operator) or operator == "00000":
            raise ValueError(f"well {api} has invalid OPERATOR_NUM: {operator!r}")
        first = verified.get(api)
        latest_start = first_positive.get(api, as_of)
        year = first.year if first and first.isoformat()[:7] <= latest_start else None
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
