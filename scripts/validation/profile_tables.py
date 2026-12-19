"""Profile every committed table: rows, blanks, repeats and outliers.

Usage:
    python scripts/validation/profile_tables.py --output profile.csv

Reads the CSV and Parquet files that git tracks under data/ and the packages'
data folders. Writes one line per file. It reports; it does not judge or change
anything.

Columns of the output:
    rows, columns      size of the table
    blank_pct          share of cells with no value, in percent
    empty_columns      columns with no value at all
    repeated_rows      rows identical to an earlier row
    outlier_cells      numbers more than 3 interquartile ranges outside the
                       middle half of their column (columns whose middle half is
                       a single value are skipped)
    problem            why a file could not be read, else blank
"""

from __future__ import annotations

import argparse
import csv
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = (".csv", ".csv.gz", ".parquet")
FIELDS = (
    "path",
    "rows",
    "columns",
    "blank_pct",
    "empty_columns",
    "repeated_rows",
    "outlier_cells",
    "problem",
)
LFS_PREFIX = b"version https://git-lfs"


def tracked_tables(root: Path) -> list[str]:
    """Tables git tracks under data/ and packages/*/src, tests excluded."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "data", "packages", "src"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    return sorted(p for p in listed if p.endswith(SUFFIXES) and "/tests/" not in p)


def count_outliers(table: pd.DataFrame) -> int:
    """Count numeric cells beyond 3 interquartile ranges of the quartiles."""
    total = 0
    for name in table.select_dtypes("number"):
        values = table[name].dropna()
        low, high = values.quantile(0.25), values.quantile(0.75)
        spread = high - low
        if spread > 0:
            outside = (values < low - 3 * spread) | (values > high + 3 * spread)
            total += int(outside.sum())
    return total


def profile(path: Path) -> dict[str, object]:
    """Profile one table. A file that cannot be read gets a ``problem``."""
    with path.open("rb") as handle:
        if handle.read(len(LFS_PREFIX)) == LFS_PREFIX:
            return {"problem": "Git LFS pointer, not data"}
    try:
        if path.suffix == ".parquet":
            table = pd.read_parquet(path)
        else:
            table = pd.read_csv(path, low_memory=False)
    except (ValueError, OSError) as exc:
        return {"problem": f"{type(exc).__name__}: {exc}"[:160]}
    blank = table.isna()
    return {
        "rows": len(table),
        "columns": table.shape[1],
        "blank_pct": (
            round(float(blank.to_numpy().mean()) * 100, 1) if len(table) else ""
        ),
        "empty_columns": int(blank.all().sum()) if len(table) else "",
        "repeated_rows": int(table.astype(str).duplicated().sum()),
        "outlier_cells": count_outliers(table),
        "problem": "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="CSV to write")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    args = parser.parse_args(argv)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS, restval="", lineterminator="\n")
        writer.writeheader()
        for name in tracked_tables(args.root):
            writer.writerow({"path": name, **profile(args.root / name)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
