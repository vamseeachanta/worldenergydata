"""Yearly revenue, orders and backlog of well service and subsea companies.

Figures stay in the currency and on the basis each company reports.
``rank_companies`` refuses to compare figures that do not cover the same thing::

    from worldenergydata.offshore_value_chain import company_financials as cf
    cf.rank_companies(cf.load_financials(), "REVENUE_M", 2025,
                      basis="total_company", currency="USD")
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

TABLE = (
    Path(__file__).resolve().parents[3]
    / "data/modules/offshore_value_chain/curated/company_financials.csv"
)
METRICS = ("REVENUE_M", "ORDERS_M", "BACKLOG_M")
BASES = ("total_company", "segment", "product_line")


def load_financials(path: Path = TABLE) -> pd.DataFrame:
    """One row per company, year and reported segment, in millions."""
    return pd.read_csv(path, encoding="utf-8")


def rank_companies(
    frame: pd.DataFrame,
    metric: str,
    year: int,
    basis: Optional[str] = None,
    currency: Optional[str] = None,
) -> pd.DataFrame:
    """Companies ordered by ``metric`` in ``year``, largest first.

    Raises ``ValueError`` when the rows mix bases, currencies or kinds of
    backlog, or when one company has several rows. Companies without a figure
    are left out.
    """
    if metric not in METRICS:
        raise ValueError(f"Unknown metric: {metric}")
    rows = frame[(frame["YEAR"] == year) & frame[metric].notna()]
    if basis is not None:
        rows = rows[rows["BASIS"] == basis]
    if currency is not None:
        rows = rows[rows["CURRENCY"] == currency]
    same = ["BASIS", "CURRENCY"]
    if metric == "BACKLOG_M":
        same.append("BACKLOG_MEASURE")
    for column in same:
        if rows[column].isna().any():
            raise ValueError(f"Cannot rank with missing {column}")
        kinds = sorted(rows[column].unique())
        if len(kinds) > 1:
            raise ValueError(f"Cannot rank across {column}: {', '.join(kinds)}")
    if rows["COMPANY"].duplicated().any():
        raise ValueError("A company has more than one row; choose one segment each")
    columns = ["COMPANY", "REPORTED_SEGMENT", metric, *same]
    rows = rows.assign(**{metric: pd.to_numeric(rows[metric], errors="raise")})
    return rows.sort_values(metric, ascending=False)[columns].reset_index(drop=True)
