# ABOUTME: TDD for the HSE query API on the TypedQuery base (wed#363 / workspace-hub#3286).
# ABOUTME: incidents/penalties/statistics/epa_tri query surfaces + wed.hse_api lazy wiring.

"""Tests for ``worldenergydata.hse.api`` (synthetic demo only on explicit opt-in)."""

from __future__ import annotations

import pandas as pd
import pytest

from worldenergydata.common.query_api import TypedQuery


def test_hse_queries_are_typed_query_subclasses():
    from worldenergydata.hse.api import (
        EpaTriQuery,
        IncidentsQuery,
        PenaltiesQuery,
        StatisticsQuery,
    )

    for cls in (IncidentsQuery, PenaltiesQuery, StatisticsQuery, EpaTriQuery):
        assert issubclass(cls, TypedQuery)


def test_hse_incidents_query_returns_typed_df():
    from worldenergydata.hse.api import IncidentsQuery

    df = IncidentsQuery(synthetic=True).query(operator="Shell")
    assert isinstance(df, pd.DataFrame)
    for col in ("bsee_incident_id", "operator", "incident_type", "severity"):
        assert col in df.columns
    assert (df["operator"] == "Shell").all()
    assert len(df) == 2  # two synthetic Shell rows


def test_hse_incidents_year_and_severity_filters():
    from worldenergydata.hse.api import IncidentsQuery

    iq = IncidentsQuery(synthetic=True)
    df = iq.query(year=2022, severity="fatality")
    assert len(df) == 1
    assert df.iloc[0]["bsee_incident_id"] == "INC-2022-002"


def test_hse_penalties_min_amount():
    from worldenergydata.hse.api import PenaltiesQuery

    df = PenaltiesQuery(synthetic=True).query(min_amount=10000)
    assert isinstance(df, pd.DataFrame)
    assert (df["penalty_amount"] >= 10000).all()
    assert len(df) == 2  # 15000 + 50000 (5000 excluded)


def test_hse_statistics_query_grouping():
    from worldenergydata.hse.api import StatisticsQuery

    grouped = StatisticsQuery(synthetic=True).query(year=2022, grouping="operator")
    assert isinstance(grouped, pd.DataFrame)
    assert "operator" in grouped.columns
    assert "total_incidents" in grouped.columns
    assert set(grouped["operator"]) == {"Shell", "BP"}


def test_hse_epa_tri_query():
    from worldenergydata.hse.api import EpaTriQuery

    with pytest.raises(NotImplementedError, match="NOT_EVALUATED"):
        EpaTriQuery(synthetic=True).query(naics="324110", chemical_carcinogen=True)
    df = EpaTriQuery(synthetic=True).query(naics="324110")
    assert isinstance(df, pd.DataFrame)
    assert (df["naics_code"] == "324110").all()
    assert len(df) == 1


def test_hse_api_lazy_attr():
    """wed.hse_api.incidents resolves via __getattr__ (AttributeError pre-change)."""
    import worldenergydata as wed

    api = wed.hse_api
    assert hasattr(api, "incidents")
    assert hasattr(api, "penalties")
    assert hasattr(api, "statistics")
    assert hasattr(api, "epa_tri")
    assert callable(api.incidents.query)


@pytest.mark.parametrize(
    "name",
    ["IncidentsQuery", "PenaltiesQuery", "StatisticsQuery", "EpaTriQuery", "OshaQuery"],
)
def test_unconfigured_query_raises_instead_of_synthetic(name):
    """Default (no session, no backend, no opt-in) fails loudly."""
    from worldenergydata.common.exceptions import DataSourceNotConfiguredError
    from worldenergydata.hse import api

    query = getattr(api, name)()
    with pytest.raises(DataSourceNotConfiguredError) as excinfo:
        query.query()
    message = str(excinfo.value)
    assert "HSEApi(HSEQueryConfig(database_url=...))" in message
    assert f"{name}(synthetic=True)" in message


def test_module_singletons_raise_by_default():
    from worldenergydata.common.exceptions import DataSourceNotConfiguredError
    from worldenergydata.hse import api

    for surface in (
        api.incidents,
        api.penalties,
        api.statistics,
        api.epa_tri,
        api.osha,
    ):
        with pytest.raises(DataSourceNotConfiguredError):
            surface.query()


def test_unconfigured_aquery_raises_not_configured():
    import asyncio

    from worldenergydata.common.exceptions import DataSourceNotConfiguredError
    from worldenergydata.hse.api import IncidentsQuery

    with pytest.raises(DataSourceNotConfiguredError):
        asyncio.run(IncidentsQuery().aquery())


def test_synthetic_opt_in_is_labelled():
    from worldenergydata.hse.api import IncidentsQuery, PenaltiesQuery

    for cls in (IncidentsQuery, PenaltiesQuery):
        query = cls(synthetic=True)
        try:
            assert query.query().attrs["data_kind"] == "synthetic"
        finally:
            query.close()


def test_explicit_synthetic_session_is_labelled():
    from worldenergydata.hse.api import IncidentsQuery, build_synthetic_session

    session = build_synthetic_session()
    try:
        assert IncidentsQuery(session).query().attrs["data_kind"] == "synthetic"
    finally:
        session.close()


def test_synthetic_cannot_combine_with_session():
    from worldenergydata.hse.api import IncidentsQuery, build_synthetic_session

    session = build_synthetic_session()
    try:
        with pytest.raises(ValueError, match="synthetic=True"):
            IncidentsQuery(session, synthetic=True)
    finally:
        session.close()


def test_hse_query_envelope():
    from worldenergydata.hse.api import IncidentsQuery

    env = IncidentsQuery(synthetic=True).query_envelope(operator="Shell")
    assert env.workflow_id == "hse.incidents"
    assert env.status == "ok"
    assert env.result["records"] == 2
    assert env.determinism["result_hash"] is not None
    assert env.provenance["code_version"]["package_version"] is not None
