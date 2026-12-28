"""OGOR-A well records shared by the standalone refresh and CLI.

Keep imports limited to the standalone refresh script's dependencies.
"""

from __future__ import annotations

import io
from numbers import Real
from pathlib import Path

import numpy as np
import pandas as pd

from worldenergydata.bsee.analysis.annual_duration_summary import _not_number
from worldenergydata.bsee.data.utils.api_well_normalizer import (
    normalize_api_well_number,
)

# Positional OGOR-A column schema (19 columns), matching
# ``lower_tertiary.v30_reproducer.load_ogor_production``.
OGOR_COLUMN_NAMES = [
    "LEASE_NUMBER",
    "COMPLETION_NAME",
    "PRODUCTION_DATE",  # YYYYMM integer
    "DAYS_ON_PROD",
    "PRODUCT_CODE",
    "MON_O_PROD_VOL",
    "MON_G_PROD_VOL",
    "MON_WTR_PROD_VOL",
    "API_WELL_NUMBER",
    "WELL_STAT_CD",
    "AREA_CODE_BLOCK_NUM",
    "OPERATOR_NUM",
    "SORT_NAME",
    "BOEM_FIELD",  # field code used for all-fields grouping
    "INJECTION_VOLUME",
    "PROD_INTERVAL_CD",
    "FIRST_PROD_DATE",
    "UNIT_AGT_NUMBER",
    "UNIT_ALOC_SUFFIX",
]


def read_ogor_history(path: Path) -> pd.DataFrame:
    """Read a trusted local OGOR-A pickle for historical analyses.

    Rebuilt files carry the schema or positional labels. Only legacy files
    saved with header inference need their first record restored. Leave the
    original quoted and blank fields to the historical parsers.
    """
    if not isinstance(path, Path):
        raise TypeError("Expected a local OGOR-A binary path")
    frame = pd.read_pickle(path)
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("Expected an OGOR-A DataFrame")
    if (
        len(frame.columns) == len(OGOR_COLUMN_NAMES)
        and not frame.columns.equals(pd.RangeIndex(len(OGOR_COLUMN_NAMES)))
        and not frame.columns.isin(OGOR_COLUMN_NAMES).any()
    ):
        first = pd.DataFrame([list(frame.columns)], columns=OGOR_COLUMN_NAMES)
        frame.columns = OGOR_COLUMN_NAMES
        return pd.concat([first, frame], ignore_index=True)
    return read_ogor_records(frame)


def read_ogor_records(source: bytes | Path | pd.DataFrame) -> pd.DataFrame:
    """Read member bytes, a trusted local pickle path or its loaded DataFrame.

    Require nonempty 19-field records with API12 and YYYYMM keys. Only an
    explicit schema row is a header. Days and volumes must be finite real
    numbers or numeric text. Other fields are text or integral legacy codes.
    Only the optional first-production date and unit fields accept legacy
    NaN as a blank. Never infer numbers from identifier text.
    """
    if isinstance(source, bytes):
        # The Python reader distinguishes short records (None) from explicit
        # empty trailing fields, which are common for unit allocations.
        try:
            text = source.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = source.decode("latin-1")
        frame = pd.read_csv(
            io.StringIO(text),
            header=None,
            dtype=str,
            engine="python",
            keep_default_na=False,
            skipinitialspace=True,
        )
        if frame.shape[1] != len(OGOR_COLUMN_NAMES) or frame.iloc[:, -1].isna().any():
            raise ValueError("Expected 19 fields in each OGOR-A record")
        if frame.iloc[0].str.strip().tolist() == OGOR_COLUMN_NAMES:
            frame = frame.iloc[1:].reset_index(drop=True)
    elif isinstance(source, Path):
        frame = pd.read_pickle(source)
    elif isinstance(source, pd.DataFrame):
        frame = source
    else:
        raise TypeError("Expected OGOR-A member bytes, a binary path or a table")

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("No readable OGOR-A records")
    if frame.columns.equals(pd.RangeIndex(len(OGOR_COLUMN_NAMES))):
        frame = frame.set_axis(OGOR_COLUMN_NAMES, axis=1)
    elif frame.columns.is_unique and set(frame.columns) == set(OGOR_COLUMN_NAMES):
        frame = frame.reindex(columns=OGOR_COLUMN_NAMES)
    else:
        raise ValueError(
            "Unexpected OGOR-A columns. Rebuild the binary from the archive."
        )

    measures = (
        "DAYS_ON_PROD",
        "MON_O_PROD_VOL",
        "MON_G_PROD_VOL",
        "MON_WTR_PROD_VOL",
        "INJECTION_VOLUME",
    )
    # Compare the same record in the same representation across cache vintages.
    # The old ZIP reader inferred numbers and NaN even in identifier columns.
    if not isinstance(source, bytes):
        numeric = ("API_WELL_NUMBER", "PRODUCTION_DATE", *measures)
        optional = ("FIRST_PROD_DATE", "UNIT_AGT_NUMBER", "UNIT_ALOC_SUFFIX")
        for column in OGOR_COLUMN_NAMES:
            raw = frame[column]
            if pd.api.types.infer_dtype(raw.to_numpy(), skipna=False) == "string":
                continue
            if raw.dtype.kind not in "iuf" and any(
                _not_number(value) or not isinstance(value, (str, Real))
                for value in raw
            ):
                raise ValueError(f"Invalid OGOR-A {column}")
            if column in numeric:
                continue
            codes = []
            for value in raw:
                if isinstance(value, str):
                    codes.append(value)
                elif column in optional and pd.isna(value):
                    codes.append("")
                elif pd.notna(value) and np.isfinite(value) and value == int(value):
                    codes.append(str(int(value)))
                else:
                    raise ValueError(f"Invalid OGOR-A {column}")
            frame[column] = codes

    api = normalize_api_well_number(frame["API_WELL_NUMBER"])
    month = frame["PRODUCTION_DATE"].astype(str).str.strip().str.removesuffix(".0")
    if not api.str.fullmatch(r"[0-9]{12}", na=False).all():
        raise ValueError("Invalid OGOR-A API_WELL_NUMBER")
    if not month.str.fullmatch(r"[0-9]{4}(0[1-9]|1[0-2])", na=False).all():
        raise ValueError("Invalid OGOR-A PRODUCTION_DATE")
    frame["API_WELL_NUMBER"] = api
    frame["PRODUCTION_DATE"] = month.astype(int)
    for column in measures:
        values = pd.to_numeric(frame[column], errors="coerce")
        if values.isna().any() or not np.isfinite(values).all():
            raise ValueError(f"Invalid OGOR-A {column}")
        frame[column] = values
    return frame
