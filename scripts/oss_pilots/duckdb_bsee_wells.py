"""DuckDB pilot: re-run two BSEE well pipelines in SQL and compare with ours.

Pilot for the energy-data OSS landscape review
(docs/oss-landscape/energy-data.md). DuckDB is NOT a dependency of this
repo; install it ad hoc to run the pilot:

    uv run --with duckdb python scripts/oss_pilots/duckdb_bsee_wells.py

Input: the tracked public BSEE borehole file
data/modules/bsee/current/wells/well_data.csv (BSEE Data Center, Borehole
dataset, public domain US Government data).

Pipelines compared:

1. ``compute_abandon_context`` (src/worldenergydata/field_development/
   phase_norms.py) computes the multiregional PA/TA share across all
   boreholes with a status code. The Lower Tertiary abandon norms page
   labels its earlier result as Gulf-only. Ours streams the CSV with
   ``csv.DictReader``.
2. Borehole counts by status code (``BOREHOLE_STAT_CD``), the pandas
   ``value_counts`` pattern used across the BSEE well modules.

The script only reads; it changes no published number.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
WELL_CSV = (
    REPO_ROOT / "data" / "modules" / "bsee" / "current" / "wells" / "well_data.csv"
)
PA_CODES = ("PA", "TA")  # config/phase_norms.yml -> abandon.pa_codes


def duckdb_abandon_context(con, csv_path: Path, pa_codes=PA_CODES) -> dict:
    """DuckDB equivalent of phase_norms.compute_abandon_context (counts only)."""
    codes = ", ".join(f"'{c}'" for c in pa_codes)
    total, pa = con.execute(
        f"""
        SELECT count(*) AS n,
               count(*) FILTER (WHERE code IN ({codes})) AS pa_n
        FROM (
            SELECT trim(coalesce(BOREHOLE_STAT_CD, '')) AS code
            FROM read_csv(?, header = true, all_varchar = true)
        )
        WHERE code <> ''
        """,
        [str(csv_path)],
    ).fetchone()
    share = round(pa / total * 100.0, 1) if total else None
    return {"share_pct": share, "n": int(total), "pa_n": int(pa)}


def duckdb_status_counts(con, csv_path: Path) -> dict[str, int]:
    rows = con.execute(
        """
        SELECT trim(BOREHOLE_STAT_CD) AS code, count(*) AS n
        FROM read_csv(?, header = true, all_varchar = true)
        WHERE trim(coalesce(BOREHOLE_STAT_CD, '')) <> ''
        GROUP BY 1
        """,
        [str(csv_path)],
    ).fetchall()
    return {code: int(n) for code, n in rows}


def pandas_status_counts(csv_path: Path) -> dict[str, int]:
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    codes = df["BOREHOLE_STAT_CD"].str.strip()
    return {k: int(v) for k, v in codes[codes != ""].value_counts().items()}


def _best_of(fn, repeat: int):
    best, result = float("inf"), None
    for _ in range(repeat):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return result, best


def run(csv_path: Path = WELL_CSV, repeat: int = 3) -> dict:
    import duckdb

    from worldenergydata.field_development.phase_norms import compute_abandon_context

    con = duckdb.connect()
    cfg = {"abandon": {"pa_codes": list(PA_CODES)}}

    ours_ab, t_ours_ab = _best_of(
        lambda: compute_abandon_context(csv_path, cfg), repeat
    )
    duck_ab, t_duck_ab = _best_of(lambda: duckdb_abandon_context(con, csv_path), repeat)
    ours_sc, t_ours_sc = _best_of(lambda: pandas_status_counts(csv_path), repeat)
    duck_sc, t_duck_sc = _best_of(lambda: duckdb_status_counts(con, csv_path), repeat)

    return {
        "duckdb_version": duckdb.__version__,
        "input": (
            str(csv_path.relative_to(REPO_ROOT))
            if csv_path.is_relative_to(REPO_ROOT)
            else csv_path.name
        ),
        "abandon_context": {
            "ours": {k: ours_ab[k] for k in ("share_pct", "n", "pa_n")},
            "duckdb": duck_ab,
            "seconds_ours": round(t_ours_ab, 3),
            "seconds_duckdb": round(t_duck_ab, 3),
            "match": {k: ours_ab[k] for k in ("share_pct", "n", "pa_n")} == duck_ab,
        },
        "status_counts": {
            "ours_total": sum(ours_sc.values()),
            "duckdb_total": sum(duck_sc.values()),
            "n_codes": len(ours_sc),
            "seconds_ours": round(t_ours_sc, 3),
            "seconds_duckdb": round(t_duck_sc, 3),
            "match": ours_sc == duck_sc,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", type=Path, default=WELL_CSV)
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()
    if args.repeat < 1:
        ap.error("--repeat must be at least 1")
    print(json.dumps(run(args.csv, args.repeat), indent=2))


if __name__ == "__main__":
    main()
