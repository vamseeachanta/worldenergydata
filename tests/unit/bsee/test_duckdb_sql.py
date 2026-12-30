"""DuckDB adapter for the shipped bsee/sql queries: parity with pandas (#2597)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.duckdb_sql import (
    block_production_by_month,
    block_production_by_month_pandas,
    duckdb_available,
    read_sql,
    run_bsee_sql,
    to_duckdb_sql,
)

FIXTURE = (
    Path(__file__).resolve().parents[2] / "fixtures" / "bsee" / "production_data.csv"
)

needs_duckdb = pytest.mark.skipif(
    not duckdb_available(), reason="duckdb not installed (worldenergydata-bsee[sql])"
)


def _production_summary() -> pd.DataFrame:
    """Field production summary built from the BSEE production fixture.

    One row per field and month: oil rate in BOPD (month volume over days on
    production) and cumulative oil in MMbbl, as production_api10 builds it.
    """
    raw = pd.read_csv(FIXTURE, parse_dates=["PRODUCTION_DATETIME"])
    monthly = (
        raw.groupby(["FIELD_NAME", "PRODUCTION_DATETIME"], sort=True)
        .agg(oil=("OIL_VOLUME", "sum"), days=("DAYS_ON_PRODUCTION", "max"))
        .reset_index()
    )
    monthly["Production Rate, BOPD"] = monthly["oil"] / monthly["days"]
    monthly["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] = (
        monthly.groupby("FIELD_NAME")["oil"].cumsum() / 1e6
    )
    summary = monthly.rename(columns={"FIELD_NAME": "Field NickName"})[
        [
            "PRODUCTION_DATETIME",
            "Field NickName",
            "Production Rate, BOPD",
            "CUMULATIVE_MONTLY_PRODUCTION_MMbbl",
        ]
    ]
    # A month before first oil, which the query must drop (cumulative 0).
    first = summary.iloc[[0]].copy()
    first["PRODUCTION_DATETIME"] = first["PRODUCTION_DATETIME"] - pd.DateOffset(
        months=1
    )
    first["Production Rate, BOPD"] = 0.0
    first["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] = 0.0
    return pd.concat([first, summary], ignore_index=True)


def test_shipped_query_converts_to_one_bound_parameter():
    text = read_sql("bsee.block_production_by_month")
    assert "'{}'" in text
    sql = to_duckdb_sql(text)
    assert "'{}'" not in sql and sql.count("?") == 1 and not sql.endswith(";")


@needs_duckdb
@pytest.mark.parametrize("field", ["ANCHOR", "JACK", "JULIA", "ST MALO"])
def test_block_production_by_month_matches_pandas(field):
    summary = _production_summary()
    ours = block_production_by_month_pandas(summary, field)
    duck = block_production_by_month(summary, field)

    assert len(duck) == len(ours) > 0
    assert list(duck.columns) == list(ours.columns)
    assert (
        pd.to_datetime(duck["PRODUCTION_DATETIME"]).tolist()
        == pd.to_datetime(ours["PRODUCTION_DATETIME"]).tolist()
    )
    # Postgres-style DECIMAL rounding may differ from float rounding in the
    # last kept digit only.
    np.testing.assert_allclose(
        duck["Production Rate, BOPD"], ours["Production Rate, BOPD"], atol=0.01
    )
    np.testing.assert_allclose(
        duck["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"],
        ours["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"],
        atol=0.001,
    )


@needs_duckdb
def test_zero_cumulative_month_is_dropped():
    summary = _production_summary()
    field = summary.loc[0, "Field NickName"]
    duck = block_production_by_month(summary, field)
    assert (duck["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] > 0).all()
    assert pd.Timestamp(summary.loc[0, "PRODUCTION_DATETIME"]) not in set(
        pd.to_datetime(duck["PRODUCTION_DATETIME"])
    )


@needs_duckdb
def test_field_name_is_bound_not_spliced():
    summary = _production_summary()
    hostile = "ANCHOR' OR '1'='1"
    assert block_production_by_month(summary, hostile).empty


@needs_duckdb
def test_field_summary_binds_positional_placeholder():
    frame = pd.DataFrame(
        {
            "BOEM_FIELDS": ["MC123", "MC456"],
            "drilling_completion_summary": [1, 2],
            "wellhead_distances": [3, 4],
            "production": [5, 6],
        }
    )
    tables = {"output_field_summary": frame}
    result = run_bsee_sql("bsee.field_summary", tables, ["MC123"])
    pd.testing.assert_frame_equal(result, frame.iloc[:1, 1:])
    assert run_bsee_sql("bsee.field_summary", tables, ["MC123' OR '1'='1"]).empty


@needs_duckdb
def test_parameter_count_and_table_name_are_checked():
    summary = _production_summary()
    with pytest.raises(ValueError, match="parameter"):
        run_bsee_sql(
            "bsee.block_production_by_month", {"output_production_summary": summary}
        )
    with pytest.raises(ValueError, match="identifier"):
        run_bsee_sql("bsee.block_production_by_month", {"x; DROP": summary}, ["A"])
