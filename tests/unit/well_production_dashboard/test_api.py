"""Well and field lookups with incomplete production records."""

from types import SimpleNamespace

import flask
import pandas as pd
import pytest

from worldenergydata.well_production_dashboard import api


@pytest.fixture
def client(monkeypatch):
    # The test extra includes Flask but not the optional CORS extension.
    monkeypatch.setattr(api, "Flask", flask.Flask)
    monkeypatch.setattr(api, "jsonify", flask.jsonify)
    dashboard = SimpleNamespace(
        well_data=pd.DataFrame([{"well_id": "A", "oil_rate": 10}])
    )
    return api.DashboardAPI(dashboard).app.test_client(), dashboard


@pytest.mark.parametrize(
    "column,missing", [("oil_rate", float("nan")), ("date", pd.NaT)]
)
def test_missing_well_values_are_json_null(client, column, missing):
    http, dashboard = client
    dashboard.well_data[column] = missing
    response = http.get("/api/wells/A")
    assert response.status_code == 200
    record = response.get_json()["data"][0]
    assert record["well_id"] == "A"
    assert record[column] is None


def test_missing_field_column_returns_not_found(client):
    http, _ = client
    assert http.get("/api/fields").get_json() == {"fields": []}
    assert http.get("/api/fields/Morrow").status_code == 404
