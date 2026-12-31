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
from worldenergydata.bsee.data.production_duplicates import OGOR_RECORD_KEY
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


def _header_codes(labels: list) -> list:
    """Undo read_csv's renaming of repeated header fields in key code columns.

    read_csv labels the second and third fields equal to ``X`` as ``X.1`` and
    ``X.2``. Restore ``X`` only when renaming the restored labels gives back
    exactly the stored ones. Volume labels are left as stored (#875). read_csv
    header labels are text; any other label list is returned unchanged.
    """
    if not all(isinstance(label, str) for label in labels):
        return labels
    original: list = []
    for label in labels:
        base, dot, count = label.rpartition(".")
        if dot and count.isdigit() and not count.startswith("0") and base in original:
            label = base
        original.append(label)
    renamed: list = []
    counts: dict = {}
    for label in original:
        # Same rule as pandas.io.common.dedup_names.
        count = counts.get(label, 0)
        while count > 0:
            counts[label] = count + 1
            label = f"{label}.{count}"
            count = counts.get(label, 0)
        renamed.append(label)
        counts[label] = count + 1
    if renamed != labels:
        return labels
    codes = set(OGOR_RECORD_KEY) - {"PRODUCTION_DATE"}
    return [
        restored if name in codes else stored
        for name, restored, stored in zip(OGOR_COLUMN_NAMES, original, labels)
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
        first = pd.DataFrame(
            [_header_codes(list(frame.columns))], columns=OGOR_COLUMN_NAMES
        )
        frame.columns = OGOR_COLUMN_NAMES
        return pd.concat([first, frame], ignore_index=True)
    return read_ogor_records(frame)


def read_ogor_table(source: bytes | Path | pd.DataFrame) -> pd.DataFrame:
    """Read member bytes, a trusted local pickle path or its loaded DataFrame.

    Require nonempty 19-field records with API12 and YYYYMM keys. Only an
    explicit schema row is a header. Days and volumes must be finite real
    numbers or numeric text. Other fields are text or integral legacy codes.
    Only the optional first-production date and unit fields accept legacy
    NaN as a blank. Keep inferred codes as integers until all overlapping
    rows are together so they remain distinguishable from original text.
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
                    code = int(value)
                    codes.append(code if column in OGOR_RECORD_KEY else str(code))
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


def read_ogor_records(source: bytes | Path | pd.DataFrame) -> pd.DataFrame:
    """Read OGOR-A bytes, a trusted pickle path or a table, returning text codes.

    Use the same input domain as read_ogor_table. A legacy numeric key can
    stand for several text spellings. Never choose one when records overlap.
    """
    frame = read_ogor_table(source)
    if isinstance(source, bytes):
        return frame  # The CSV reader preserves every identifier as text.

    # A numeric completion 4 could have been "004". Compare possible keys
    # only for repeated well-months, never stripping zeros in the output.
    repeated = frame.duplicated(["API_WELL_NUMBER", "PRODUCTION_DATE"], keep=False)
    keys = frame.loc[repeated, list(OGOR_RECORD_KEY)].copy()
    text_masks = {}
    for column in OGOR_RECORD_KEY:
        if column in ("API_WELL_NUMBER", "PRODUCTION_DATE"):
            continue
        if pd.api.types.infer_dtype(frame[column], skipna=False) == "string":
            continue
        frame[column] = frame[column].astype(str)
        if pd.api.types.infer_dtype(keys[column], skipna=False) == "mixed-integer":
            text_masks[column] = keys[column].map(lambda value: isinstance(value, str))
            keys[column] = (
                keys[column]
                .astype(str)
                .str.strip()
                .str.replace(r"^0+(?=[0-9]+$)", "", regex=True)
            )
    if text_masks:
        groups = keys.groupby(list(OGOR_RECORD_KEY), sort=False, dropna=False).ngroup()
        for column, is_text in text_masks.items():
            if is_text.groupby(groups).nunique().gt(1).any():
                raise ValueError(
                    f"Ambiguous OGOR-A {column} in a legacy binary. "
                    "Rebuild overlapping archives together from their ZIPs."
                )
    return frame
