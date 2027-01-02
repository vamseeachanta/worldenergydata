#!/usr/bin/env python3
"""Fetch annual BOEM archives to a caller-required cache and curate supported members.

Run with --cached to verify and curate a previous fetch without network access.
Use --gulf-fields --cache-root DIR to print a field development CSV from the
verified cache without downloading or writing files. This mode joins the BOEM
reserve history to the production master by field code. It includes fields
without matched production, so a row alone does not establish development.
Monthly Access decoding remains unimplemented and is reported as fetch-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from worldenergydata.bsee.fieldreserves_fetch import BASE, FILES, VINTAGE, fetch_family
from worldenergydata.bsee.fieldreserves_loader import (
    load_appendix,
    load_history,
    load_master,
)
from worldenergydata.validation.rules import _timestamp


def _cached_frame(
    root: Path, metadata: dict, name: str, reader: Callable[..., pd.DataFrame]
) -> pd.DataFrame:
    body = (root / name).read_bytes()
    expected_url = BASE + "/FieldReserves/Files/" + name.replace(" ", "%20")
    records = [r for r in metadata["records"] if r["source_url"] == expected_url]
    if len(records) != 1:
        raise ValueError(f"Missing or duplicate provenance: {name}")
    record = records[0]
    if (
        hashlib.sha256(body).hexdigest() != record["sha256"]
        or len(body) != record["size_bytes"]
    ):
        raise ValueError(f"Cached source digest/size mismatch: {name}")
    return reader(body, retrieved_utc=record["retrieved_utc"])


def curate_cache(root: Path) -> dict:
    metadata = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for name in (
        "curated_history.csv",
        "curated_production_master.csv",
        "curated_appendix.csv",
        "schema.json",
    ):
        target = root / name
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Preserving existing output: {name}")
    frames = {
        "history": _cached_frame(root, metadata, FILES[1], load_history),
        "production_master": _cached_frame(root, metadata, FILES[2], load_master),
        "appendix": _cached_frame(root, metadata, FILES[3], load_appendix),
    }
    counts, schema = {}, {}
    for kind, df in frames.items():
        target = root / f"curated_{kind}.csv"
        df.to_csv(target, index=False, lineterminator="\n")
        counts[kind] = len(df)
        schema[kind] = {c: str(d) for c, d in df.dtypes.items()}
    schema["monthly"] = {"status": "fetch_only", "reason": "Access decoder unavailable"}
    schema["units"] = {
        "history": (
            "Oil/BOE: bbl; gas: Mcf (stated on the workbook's Sheet1); "
            "source values retained without conversion"
        ),
        "production_master": (
            "Oil/condensate: STB; gas: MCF; water: bbl (matches BSEE OGOR-A lease water)"
        ),
        "appendix": "Identifiers only; no physical quantities",
    }
    (root / "schema.json").write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return counts


def gulf_fields(root: Path) -> pd.DataFrame:
    """Read a FieldReserves cache directory (pathlib.Path), one row per history code.

    Use the latest reported original BOE (hindsight, in millions) even when
    blank. First production is the earliest reported month across leases,
    expressed as a year. Both archives must record UTC timestamps through
    seconds. Keep their original text, including the fetcher's trailing Z.
    Neither archive gives water depth, host kind or development cost.
    """
    if not isinstance(root, Path):
        raise TypeError("cache root must be a Path")
    metadata = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    history = _cached_frame(root, metadata, FILES[1], load_history)
    master = _cached_frame(root, metadata, FILES[2], load_master)
    code = "FIELD_NAME_CODE"
    for frame, key in ((history, "YEAR"), (master, "LEASE_NUMBER")):
        valid = frame[code].str.fullmatch(r"[A-Za-z]{2} ?[0-9]{3,4}[A-Za-z]?", na=False)
        if frame.empty or not valid.all():
            raise ValueError("missing or malformed FIELD_NAME_CODE")
        frame[code] = frame[code].str.upper().str.replace(" ", "", regex=False)
        if frame[key].isna().any() or frame.duplicated([code, key]).any():
            raise ValueError(f"missing or duplicate field and {key}")
        stamp = _timestamp(frame["RETRIEVED_UTC"].iloc[0])
        if stamp.utcoffset() != timedelta(0):
            raise ValueError("retrieval timestamp must be UTC")
    if not history["YEAR"].between(1, VINTAGE).all():
        raise ValueError("YEAR outside reserve vintage")
    boe = history["ORIGINAL_BOE"].dropna()
    if boe.empty or not np.isfinite(boe).all() or (boe < 0).any():
        raise ValueError("missing or invalid ORIGINAL_BOE")
    if master["FIRST_PRODUCTION_DATE"].isna().all():
        raise ValueError("missing FIRST_PRODUCTION_DATE")

    latest = history.sort_values([code, "YEAR"]).drop_duplicates(code, keep="last")
    starts = master.groupby(code)["FIRST_PRODUCTION_DATE"].min().dt.year
    return pd.DataFrame(
        {
            "field_id": latest[code],
            "reserves_version": latest["YEAR"],
            "recoverable_mmboe_hindsight": latest["ORIGINAL_BOE"] / 1_000_000,
            "first_production_year": latest[code].map(starts).astype("Int64"),
            "water_depth_m": pd.NA,
            "host_kind": pd.NA,
            "cost": pd.NA,
            "reserves_source": latest["SOURCE_URL"],
            "reserves_read_utc": latest["RETRIEVED_UTC"],
            "production_source": master["SOURCE_URL"].iloc[0],
            "production_read_utc": master["RETRIEVED_UTC"].iloc[0],
        }
    ).reset_index(drop=True)


def main() -> None:
    """Accept a cache directory and at most one offline mode on the CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-root", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cached", action="store_true")
    mode.add_argument("--gulf-fields", action="store_true")
    args = parser.parse_args()
    if args.gulf_fields:
        print(gulf_fields(args.cache_root).to_csv(index=False), end="")
        return
    if not args.cached:
        fetch_family(args.cache_root)
    counts = curate_cache(args.cache_root)
    print(json.dumps({"rows": counts, "monthly_status": "fetch_only"}, sort_keys=True))


if __name__ == "__main__":
    main()
