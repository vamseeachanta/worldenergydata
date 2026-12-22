"""Typed FieldReserves history, cumulative production and lease-to-field index.

Monthly production is distributed solely as Access; decoding is explicitly
unsupported rather than silently substituting lease production or fake rows.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from urllib.parse import quote

import pandas as pd

from worldenergydata.bsee.fieldreserves_fetch import BASE, FILES, VINTAGE

# The double space is in the published member name.
HISTORY_MEMBER = (
    f"{VINTAGE} HIST/{VINTAGE}  Reserve History for Fields - GOA OCS Region, "
    f"December 31, {VINTAGE}.xlsx"
)
HISTORY_SHEET = f"{VINTAGE} OFFLDHIST"
MASTER_MEMBER = "mastproddelimit.txt"
APPENDIX_MEMBER = "appendbdelimit.txt"
# BOEM, Field Definitions for FIELDLEASEAPENLEASE, undated, accessed 2026-10-19:
# https://www.data.boem.gov/Main/HtmlPage.aspx?page=appendixB
# Ordered aliases LEASE, FIELD, AREA, BLOCK, AR/BLK; identifiers, not quantities.
APPENDIX_COLUMNS = [
    "LEASE_NUMBER",
    "FIELD_NAME_CODE",
    "AREA_CODE",
    "BLOCK_NUMBER",
    "AREA_BLOCK",
]
MONTHLY_MEMBER = f"{VINTAGE} FldMoPro/{VINTAGE} FldMoProd.accdb"
HISTORY_COLUMNS = {
    "FIELD": "FIELD_NAME_CODE",
    "YEAR": "YEAR",
    "DISCYR": "DISCOVERY_YEAR",
    "Orig Oil Reserves": "ORIGINAL_OIL_RESERVES",
    "Orig Gas Reserves": "ORIGINAL_GAS_RESERVES",
    "Orig BOE Reserves": "ORIGINAL_BOE",
    "CUMOIL": "CUMULATIVE_OIL",
    "CUMGAS": "CUMULATIVE_GAS",
    "CUMBOE": "CUMULATIVE_BOE",
    "Oil Reserves": "REMAINING_OIL_RESERVES",
    "Gas Reserves": "REMAINING_GAS_RESERVES",
    "BOE Reserves": "REMAINING_BOE",
    "FCLASS": "FIELD_CLASS",
}
MASTER_COLUMNS = [
    "FIELD_NAME_CODE",
    "LEASE_NUMBER",
    "OIL_STB",
    "CONDENSATE_STB",
    "CUMULATIVE_OIL_STB",
    "GAS_WELL_GAS_MCF",
    "CASINGHEAD_GAS_MCF",
    "CUMULATIVE_GAS_MCF",
    # BOEM's definition page gives no water unit. The values are barrels: for
    # 1,433 single-field leases the column equals the sum of BSEE lease monthly
    # LEASE_WTR_PROD (OGOR-A water, reported in bbl on form ONRR-4054) as
    # closely as oil matches LEASE_OIL_PROD + LEASE_CONDN_PROD in STB (median
    # ratio 1.000; 1,193 within 0.5 %). Check run 22 Dec 2026, issue #855.
    "WATER_BBL",
    "FIRST_PRODUCTION_DATE",
]


def _member(archive: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        matches = [i for i in z.infolist() if i.filename == name]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one member: {name}")
        if matches[0].file_size > 80 * 1024 * 1024:
            raise ValueError("Uncompressed member exceeds size limit")
        return z.read(name)


def _cite(
    df: pd.DataFrame, archive: bytes, filename: str, member: str, retrieved_utc: str
) -> pd.DataFrame:
    df["SOURCE_URL"] = pd.Series(
        BASE + "/FieldReserves/Files/" + filename, index=df.index, dtype="string"
    )
    df["SOURCE_MEMBER"] = pd.Series(member, index=df.index, dtype="string")
    df["SOURCE_SHA256"] = pd.Series(
        hashlib.sha256(archive).hexdigest(), index=df.index, dtype="string"
    )
    df["RETRIEVED_UTC"] = pd.Series(retrieved_utc, index=df.index, dtype="string")
    return df


def _codes(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for column in columns:
        df[column] = df[column].astype("string").str.strip()
        if df[column].isna().any() or df[column].eq("").any():
            raise ValueError(f"Missing identifier: {column}")
    return df


def load_history(archive: bytes, *, retrieved_utc: str) -> pd.DataFrame:
    raw = _member(archive, HISTORY_MEMBER)
    df = pd.read_excel(io.BytesIO(raw), sheet_name=HISTORY_SHEET, dtype="string")
    missing = set(HISTORY_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"History schema missing columns: {sorted(missing)}")
    df = df[list(HISTORY_COLUMNS)].rename(columns=HISTORY_COLUMNS)
    df = _codes(df, ["FIELD_NAME_CODE", "FIELD_CLASS"])
    for column in set(df.columns) - {"FIELD_NAME_CODE", "FIELD_CLASS"}:
        dtype = "Int64" if column in {"YEAR", "DISCOVERY_YEAR"} else "Float64"
        df[column] = pd.to_numeric(df[column], errors="raise").astype(dtype)
    # The workbook's formatted Sheet1 states oil and BOE in bbl and gas in Mcf;
    # the data sheet read here has the same values. No conversion is made.
    return _cite(df, archive, quote(FILES[1]), HISTORY_MEMBER, retrieved_utc)


def load_master(archive: bytes, *, retrieved_utc: str) -> pd.DataFrame:
    raw = _member(archive, MASTER_MEMBER)
    df = pd.read_csv(
        io.BytesIO(raw), header=None, dtype="string", keep_default_na=False
    )
    if len(df.columns) != 10:
        raise ValueError("Production master requires 10 columns")
    df.columns = MASTER_COLUMNS
    df = _codes(df, ["FIELD_NAME_CODE", "LEASE_NUMBER"])
    df["SOURCE_MARKERS"] = pd.Series("", index=df.index, dtype="string")
    for column in MASTER_COLUMNS[2:9]:
        values = df[column].str.strip()
        marker = values.eq("################")
        df.loc[marker, "SOURCE_MARKERS"] += column + "=################;"
        df[column] = pd.to_numeric(values.mask(marker), errors="raise").astype(
            "Float64"
        )
    df["SOURCE_MARKERS"] = df["SOURCE_MARKERS"].str.rstrip(";")
    df["FIRST_PRODUCTION_DATE"] = pd.to_datetime(
        df["FIRST_PRODUCTION_DATE"].str.strip(), format="%b-%Y", errors="raise"
    )
    return _cite(df, archive, "mastproddelimit.zip", MASTER_MEMBER, retrieved_utc)


def load_monthly(archive: bytes, *, retrieved_utc: str) -> pd.DataFrame:
    _member(archive, MONTHLY_MEMBER)
    raise NotImplementedError("Monthly production requires an Access database decoder")


def load_appendix(archive: bytes, *, retrieved_utc: str) -> pd.DataFrame:
    """Read all Appendix B relationships without inferring a unique lease map."""
    raw = _member(archive, APPENDIX_MEMBER)
    try:
        df = pd.read_csv(
            io.BytesIO(raw),
            header=None,
            dtype="string",
            keep_default_na=False,
            encoding="utf-8",
        )
    except pd.errors.EmptyDataError as exc:
        raise ValueError("no Appendix B rows") from exc
    if len(df.columns) != len(APPENDIX_COLUMNS):
        raise ValueError("Appendix B columns differ from BOEM field definitions")
    df.columns = APPENDIX_COLUMNS
    df = _codes(df, APPENDIX_COLUMNS)
    if df.eq(["LEASE", "FIELD", "AREA", "BLOCK", "AR/BLK"]).all(axis=1).any():
        raise ValueError("Appendix B header row is not a lease-to-field mapping")
    return _cite(df, archive, "appendbdelimit.zip", APPENDIX_MEMBER, retrieved_utc)


# --- Field lookup and MCP tool bsee_field_reserves (issue 2381) --------------

FIELD_RESERVES_TOOL = "bsee_field_reserves"
FIELD_RESERVES_VERSION = "1.0.0"
SNAPSHOT_CSV = "field_reserves_history.csv"
SNAPSHOT_SIDECAR = "field_reserves_history.json"
# Exact unit definitions: 1 MMbbl = 1e6 bbl, 1 Bcf = 1e6 Mcf.
_BBL_PER_MMBBL = 1_000_000
_MCF_PER_BCF = 1_000_000
_MAX_CANDIDATES = 50
FIELD_RESERVES_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["field"],
    "properties": {
        "field": {
            "type": "string",
            "pattern": "^ *[A-Za-z]{2} ?[0-9]{0,4}[A-Za-z]? *$",
            "description": (
                "BOEM field name code, no units, case-insensitive, such as "
                "MC807 or BA001A. BOEM's reserve history names fields only by "
                "this code. "
                "A partial code (such as MC80) lists the matching fields."
            ),
        }
    },
}
FIELD_NOTES = (
    "BOEM estimates as of December 31 of each year, for fields discovered before "
    f"the {VINTAGE} vintage; as_of_year is the latest year listed for the field.",
    "Source units: oil and BOE in bbl, gas in Mcf (from the workbook's formatted "
    "sheet). MMbbl and Bcf values are those divided by 1,000,000.",
    "The reserve history gives no text field name or water depth; field_name is "
    "the BOEM field name code.",
)


def _norm_field(value: str) -> str:
    return "".join(value.split()).upper()


def _num(value) -> float | int | None:
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return int(number) if number.is_integer() else number


def _scaled(value, divisor: int) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value) / divisor


def _history_row(row: dict) -> dict:
    return {
        "year": _num(row["YEAR"]),
        "field_class": row["FIELD_CLASS"],
        "original_oil_bbl": _num(row["ORIGINAL_OIL_RESERVES"]),
        "original_gas_mcf": _num(row["ORIGINAL_GAS_RESERVES"]),
        "original_boe_bbl": _num(row["ORIGINAL_BOE"]),
        "cumulative_oil_bbl": _num(row["CUMULATIVE_OIL"]),
        "cumulative_gas_mcf": _num(row["CUMULATIVE_GAS"]),
        "cumulative_boe_bbl": _num(row["CUMULATIVE_BOE"]),
        "remaining_oil_bbl": _num(row["REMAINING_OIL_RESERVES"]),
        "remaining_gas_mcf": _num(row["REMAINING_GAS_RESERVES"]),
        "remaining_boe_bbl": _num(row["REMAINING_BOE"]),
    }


def field_reserves(field: str, history: pd.DataFrame) -> dict:
    """BOEM reserves of one field, looked up by field name code.

    ``history`` is the frame from :func:`load_history` (or
    :func:`load_field_reserves_snapshot`). An exact code, ignoring case and
    spaces, returns ``{"found": True, ...}`` with the latest estimate and every
    history row in year order. Otherwise returns ``{"found": False,
    "candidates": [...]}``: the codes starting with ``field`` (at most 50,
    with the total count), empty when none match.

    Raises ``ValueError`` when the field has two rows for one year: the latest
    estimate would then be picked arbitrarily from the duplicates.
    """
    code = _norm_field(field)
    if not code:
        raise ValueError("field must not be empty")
    codes = history["FIELD_NAME_CODE"].str.upper()
    rows = history[codes == code]
    if rows.empty:
        matches = sorted(
            set(history.loc[codes.str.startswith(code), "FIELD_NAME_CODE"])
        )
        return {
            "found": False,
            "field": code,
            "candidates": matches[:_MAX_CANDIDATES],
            "candidate_count": len(matches),
        }
    repeated = rows["YEAR"].duplicated(keep=False)
    if repeated.any():
        years = sorted({int(y) for y in rows.loc[repeated, "YEAR"].dropna()})
        raise ValueError(
            f"field {code} has {int(repeated.sum())} rows for repeated "
            f"year(s) {years}; one estimate per year is required"
        )
    records = rows.sort_values("YEAR").to_dict("records")
    discovery = sorted({_num(r["DISCOVERY_YEAR"]) for r in records} - {None})
    latest = records[-1]
    return {
        "found": True,
        "field_code": latest["FIELD_NAME_CODE"],
        "field_name": latest["FIELD_NAME_CODE"],
        "discovery_year": discovery[-1] if len(discovery) == 1 else discovery,
        "field_class": latest["FIELD_CLASS"],
        "as_of_year": _num(latest["YEAR"]),
        "original_oil_mmbbl": _scaled(latest["ORIGINAL_OIL_RESERVES"], _BBL_PER_MMBBL),
        "original_gas_bcf": _scaled(latest["ORIGINAL_GAS_RESERVES"], _MCF_PER_BCF),
        "remaining_oil_mmbbl": _scaled(
            latest["REMAINING_OIL_RESERVES"], _BBL_PER_MMBBL
        ),
        "remaining_gas_bcf": _scaled(latest["REMAINING_GAS_RESERVES"], _MCF_PER_BCF),
        "history": [_history_row(r) for r in records],
    }


SNAPSHOT_COLUMNS = list(HISTORY_COLUMNS.values())


def write_field_reserves_snapshot(history: pd.DataFrame) -> bytes:
    """CSV bytes of the typed history columns, sorted by field and year."""
    frame = history[SNAPSHOT_COLUMNS].sort_values(["FIELD_NAME_CODE", "YEAR"])
    return frame.to_csv(index=False, lineterminator="\n").encode("utf-8")


def load_field_reserves_snapshot(directory) -> tuple[pd.DataFrame, dict]:
    """Read the snapshot CSV and sidecar; check the digest and row count."""
    import json
    from pathlib import Path

    root = Path(directory)
    raw = (root / SNAPSHOT_CSV).read_bytes()
    sidecar = json.loads((root / SNAPSHOT_SIDECAR).read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != sidecar["csv_sha256"]:
        raise ValueError(f"{SNAPSHOT_CSV} digest differs from {SNAPSHOT_SIDECAR}")
    frame = pd.read_csv(io.BytesIO(raw), dtype="string", keep_default_na=False)
    if list(frame.columns) != SNAPSHOT_COLUMNS or len(frame) != sidecar["rows"]:
        raise ValueError(f"{SNAPSHOT_CSV} columns or rows differ from the sidecar")
    for column in set(SNAPSHOT_COLUMNS) - {"FIELD_NAME_CODE", "FIELD_CLASS"}:
        dtype = "Int64" if column in {"YEAR", "DISCOVERY_YEAR"} else "Float64"
        frame[column] = pd.to_numeric(
            frame[column].replace("", pd.NA), errors="raise"
        ).astype(dtype)
    return frame, sidecar["source"]


def _schema_problem(payload: dict) -> tuple[str, str] | None:
    """Check FIELD_RESERVES_INPUT_SCHEMA without a runtime jsonschema dependency."""
    import re

    for name in sorted(map(str, payload)):
        if name != "field":
            return name, f"unknown field {name!r}; accepted: field"
    if "field" not in payload:
        return "field", "field is required"
    value = payload["field"]
    if not isinstance(value, str):
        return "field", "field must be a string"
    pattern = FIELD_RESERVES_INPUT_SCHEMA["properties"]["field"]["pattern"]
    if not re.fullmatch(pattern, value):
        return "field", f"field {value!r} is not a BOEM field name code (e.g. MC807)"
    return None


def _refusal(field: str, message: str, **extra) -> dict:
    return {
        "tool": FIELD_RESERVES_TOOL,
        "version": FIELD_RESERVES_VERSION,
        "error": {"field": field, "message": message, **extra},
    }


def mcp_tool(payload: dict, *, history: pd.DataFrame, source: dict) -> dict:
    """JSON in, JSON out wrapper for :func:`field_reserves` (``bsee_field_reserves``).

    ``history`` and ``source`` come from the bundled snapshot
    (:func:`load_field_reserves_snapshot`); nothing is fetched at call time.
    Bad input is refused with the field name. A code that is not exact is
    refused on ``field`` with the candidate codes, never guessed.
    """
    if not isinstance(payload, dict):
        return _refusal("payload", "payload must be a JSON object")
    problem = _schema_problem(payload)
    if problem:
        return _refusal(*problem)
    result = field_reserves(payload["field"], history)
    if not result.pop("found"):
        count = result["candidate_count"]
        message = (
            f"No field {result['field']} in the BOEM reserve history"
            if count == 0
            else f"{result['field']} is not one field code; {count} fields match"
        )
        return _refusal(
            "field",
            message,
            candidates=result["candidates"],
            candidate_count=count,
        )
    return {
        "tool": FIELD_RESERVES_TOOL,
        "version": FIELD_RESERVES_VERSION,
        "query": {"field": payload["field"]},
        **result,
        "notes": list(FIELD_NOTES),
        "source": source,
    }
