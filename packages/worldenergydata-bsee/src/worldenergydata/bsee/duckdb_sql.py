"""Run the shipped ``bsee/sql`` queries on DuckDB, with no database server (#2597).

The ``bsee/sql/*.sql`` files were written for Postgres: they read tables in a
``bsee`` schema and take their one argument through a ``'{}'`` or ``'{0}'`` placeholder
filled with ``str.format``. This adapter runs the same file text on an
in-memory DuckDB connection:

* each pandas frame passed in becomes a view ``bsee.<name>``;
* each placeholder becomes a bound ``?`` parameter, so a field name
  is never spliced into SQL text.

DuckDB (MIT, https://github.com/duckdb/duckdb) is the optional extra
``worldenergydata-bsee[sql]``. Each ported query has a pandas twin here and a
parity test, so the SQL and pandas paths cannot drift apart unnoticed.
"""

from __future__ import annotations

from importlib import resources
from typing import Mapping, Optional, Sequence

import pandas as pd

SQL_PACKAGE = "worldenergydata.bsee.sql"
PLACEHOLDER = "'{}'"


def duckdb_available() -> bool:
    try:
        import duckdb  # noqa: F401
    except ImportError:
        return False
    return True


def read_sql(name: str) -> str:
    """Return the text of ``bsee/sql/<name>.sql`` (``name`` without suffix)."""
    filename = name if name.endswith(".sql") else f"{name}.sql"
    return resources.files(SQL_PACKAGE).joinpath(filename).read_text(encoding="utf-8")


def to_duckdb_sql(text: str) -> str:
    """Turn a shipped Postgres query into DuckDB text with ``?`` parameters."""
    return text.strip().rstrip(";").replace(PLACEHOLDER, "?").replace("'{0}'", "?")


def run_bsee_sql(
    name: str,
    tables: Mapping[str, pd.DataFrame],
    params: Optional[Sequence[object]] = None,
) -> pd.DataFrame:
    """Run ``bsee/sql/<name>.sql`` on DuckDB over the given frames.

    ``tables`` maps the unqualified table name the query reads (for example
    ``output_production_summary``) to a pandas frame. ``params`` fill the
    bound parameters in order.
    """
    try:
        import duckdb
    except ImportError as exc:  # pragma: no cover - exercised when absent
        raise ImportError(
            "duckdb is not installed; install worldenergydata-bsee[sql]"
        ) from exc

    sql = to_duckdb_sql(read_sql(name))
    params = list(params or [])
    if sql.count("?") != len(params):
        raise ValueError(
            f"{name}: query takes {sql.count('?')} parameter(s), got {len(params)}"
        )
    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS bsee")
        for table, frame in tables.items():
            if not table.isidentifier():
                raise ValueError(f"table name {table!r} is not an identifier")
            con.register(f"_frame_{table}", frame)
            con.execute(f"CREATE VIEW bsee.{table} AS SELECT * FROM _frame_{table}")
        return con.execute(sql, params).df()
    finally:
        con.close()


def block_production_by_month(
    production_summary: pd.DataFrame, field_nickname: str
) -> pd.DataFrame:
    """DuckDB run of ``bsee.block_production_by_month.sql``.

    ``production_summary`` is the frame the BSEE production analysis builds
    (``production_summary_df``: ``PRODUCTION_DATETIME``, ``Field NickName``,
    ``Production Rate, BOPD``, ``CUMULATIVE_MONTLY_PRODUCTION_MMbbl``).
    """
    out = run_bsee_sql(
        "bsee.block_production_by_month",
        {"output_production_summary": production_summary},
        [field_nickname],
    )
    for column in ("Production Rate, BOPD", "CUMULATIVE_MONTLY_PRODUCTION_MMbbl"):
        out[column] = out[column].astype(float)
    return out


def block_production_by_month_pandas(
    production_summary: pd.DataFrame, field_nickname: str
) -> pd.DataFrame:
    """pandas twin of ``bsee.block_production_by_month.sql`` for parity checks."""
    rows = production_summary[
        (production_summary["Field NickName"] == field_nickname)
        & (production_summary["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] > 0)
    ]
    return pd.DataFrame(
        {
            "PRODUCTION_DATETIME": rows["PRODUCTION_DATETIME"].to_numpy(),
            "Production Rate, BOPD": rows["Production Rate, BOPD"]
            .astype(float)
            .round(2)
            .to_numpy(),
            "CUMULATIVE_MONTLY_PRODUCTION_MMbbl": rows[
                "CUMULATIVE_MONTLY_PRODUCTION_MMbbl"
            ]
            .astype(float)
            .round(3)
            .to_numpy(),
        }
    )
