"""Contracts for the MCP-ready ``eia_weekly_series`` tool (issue 2384)."""

import importlib.util
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.eia import weekly_mcp
from worldenergydata.eia.weekly_mcp import (
    MCP_INPUT_SCHEMA,
    SERIES,
    SIDECAR_NAME,
    TOOL_VERSION,
    McpInputError,
    load_snapshot,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT = ROOT / "data/modules/eia_weekly"
FIXTURE = ROOT / "tests/fixtures/mcp/eia_weekly_series.json"
SCRIPT = ROOT / "scripts/mcp/build_eia_weekly_snapshot.py"


def load_script():
    spec = importlib.util.spec_from_file_location("build_eia_weekly", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- Synthetic bulk files, same shape as tests/unit/eia/test_bulk.py ---------


def _series(series_id, data, units):
    return {
        "series_id": series_id,
        "name": f"{series_id} name",
        "units": units,
        "f": "W",
        "data": data,
    }


def _category(key, parent, name, children=()):
    return {
        "category_id": key,
        "parent_category_id": parent,
        "name": name,
        "childseries": list(children),
    }


PET = [
    _series(
        "PET.STOCKS.W",
        [["20261211", 422481], ["20261204", 424555], ["20261127", "W"]],
        "Thousand Barrels",
    ),
    _series("PET.OTHER.W", [["20261211", 1]], "Thousand Barrels"),
    _category(1, 0, "Summary"),
    _category(2, 1, "Weekly Supply Estimates"),
    _category(3, 2, "U.S.", ["PET.STOCKS.W", "PET.OTHER.W"]),
]
NG = [
    _series(
        "NG.L48.W", [["20261211", 3579], ["20261204", 3746]], "Billion Cubic Feet"
    ),
    _category(1, 0, "Weekly Working Gas in Underground Storage", ["NG.L48.W"]),
]
MANIFEST = {
    "dataset": {
        "PET": {"last_updated": "2026-12-16T20:04:45-05:00"},
        "NG": {"last_updated": "2026-12-17T16:11:49-05:00"},
    }
}
TEST_SERIES = {"petroleum_weekly": ("STOCKS",), "gas_storage_weekly": ("L48",)}


def _zip(path, name, entries):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, "\n".join(json.dumps(e) for e in entries))


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    _zip(raw / "PET.zip", "PET.txt", PET)
    _zip(raw / "NG.zip", "NG.txt", NG)
    (raw / "manifest.txt").write_text(json.dumps(MANIFEST))
    script = load_script()
    feed_of = {s: f for f, ids in TEST_SERIES.items() for s in ids}
    monkeypatch.setattr(script, "SERIES", TEST_SERIES)
    monkeypatch.setattr(weekly_mcp, "SERIES", TEST_SERIES)
    monkeypatch.setattr(weekly_mcp, "FEED_OF", feed_of)
    out = tmp_path / "snapshot"
    script.build_snapshot(raw, out, "2026-12-19T06:24:44+00:00")
    return out


def _call(directory, **overrides):
    payload = {
        "feed": "petroleum_weekly",
        "series": "STOCKS",
        "start_date": "2026-11-27",
        "end_date": "2026-12-11",
    }
    payload.update(overrides)
    return mcp_tool(payload, data_dir=directory, today=date(2026, 12, 26))


def test_series_rows_oldest_first_with_unit_and_release_date(synthetic):
    result = _call(synthetic)
    assert result["rows"] == [
        {"week_ending": "2026-11-27", "value": None},
        {"week_ending": "2026-12-04", "value": 424555.0},
        {"week_ending": "2026-12-11", "value": 422481.0},
    ]
    assert result["unit"] == "Thousand Barrels"
    assert result["release_date"] == "2026-12-16T20:04:45-05:00"
    assert result["snapshot_age_days"] == 7
    assert result["source"]["retrieval_date"] == "2026-12-19"
    assert result["source"]["address"].endswith("/PET.zip")
    assert result["tool_version"] == TOOL_VERSION
    assert any("null" in note for note in result["notes"][2:])


def test_gas_storage_feed(synthetic):
    result = _call(
        synthetic,
        feed="gas_storage_weekly",
        series="L48",
        start_date="2026-12-04",
        end_date="2026-12-04",
    )
    assert result["rows"] == [{"week_ending": "2026-12-04", "value": 3746.0}]
    assert result["unit"] == "Billion Cubic Feet"
    assert result["release_date"] == "2026-12-17T16:11:49-05:00"


def test_series_outside_the_documented_list_is_refused(synthetic):
    # OTHER is in the bulk category but not on the documented list.
    with pytest.raises(McpInputError) as info:
        _call(synthetic, series="OTHER")
    assert info.value.field == "series"
    with pytest.raises(McpInputError) as info:
        _call(synthetic, series="L48")  # gas series under the petroleum feed
    assert info.value.field == "series"


@pytest.mark.parametrize(
    "field,value",
    [("start_date", "2026-11-20"), ("end_date", "2026-12-18")],
)
def test_range_outside_the_snapshot_is_refused_with_coverage(synthetic, field, value):
    with pytest.raises(McpInputError) as info:
        _call(synthetic, **{field: value})
    assert info.value.field == field
    assert "2026-11-27 to 2026-12-11" in str(info.value)


@pytest.mark.parametrize(
    "overrides,field",
    [
        ({"feed": "coal_weekly"}, "feed"),
        ({"start_date": "2026-13-01"}, "start_date"),
        ({"start_date": "27/11/2026"}, "start_date"),
        ({"end_date": 20261211}, "end_date"),
        ({"end_date": "2026-11-27", "start_date": "2026-12-04"}, "end_date"),
        ({"extra": 1}, "extra"),
    ],
)
def test_bad_input_is_refused_with_the_field_name(synthetic, overrides, field):
    with pytest.raises(McpInputError) as info:
        _call(synthetic, **overrides)
    assert info.value.field == field


def test_missing_field_is_refused(synthetic):
    with pytest.raises(McpInputError) as info:
        mcp_tool({"feed": "petroleum_weekly"}, data_dir=synthetic)
    assert info.value.field == "series"


def test_altered_snapshot_is_refused(synthetic):
    path = synthetic / "eia_petroleum_weekly.csv"
    path.write_text(path.read_text().replace("424555", "424556"))
    with pytest.raises(ValueError, match="SHA-256"):
        _call(synthetic)


def test_builder_refuses_a_bulk_file_without_a_documented_series(
    synthetic, tmp_path, monkeypatch
):
    script = load_script()
    monkeypatch.setattr(
        script, "SERIES", {**TEST_SERIES, "petroleum_weekly": ("STOCKS", "GONE")}
    )
    with pytest.raises(ValueError, match="GONE"):
        script.build_snapshot(tmp_path / "raw", tmp_path / "x", "2026-12-19T00:00:00")


# --- The bundled snapshot and the parity fixture -----------------------------


def test_bundled_snapshot_holds_every_documented_series():
    sidecar = json.loads((SNAPSHOT / SIDECAR_NAME).read_text(encoding="utf-8"))
    held = {(item["feed"], item["series"]) for item in sidecar["series"]}
    assert held == {(feed, s) for feed, ids in SERIES.items() for s in ids}
    for feed in SERIES:
        _, rows = load_snapshot(SNAPSHOT, feed)
        assert len(rows) == sidecar["feeds"][feed]["rows"]
        assert sidecar["feeds"][feed]["url"].startswith("https://www.eia.gov/")
    units = {item["units"] for item in sidecar["series"]}
    assert units == {"Thousand Barrels", "Thousand Barrels per Day", "Billion Cubic Feet"}


def test_schema_has_units_and_validates_fixture_inputs():
    descriptions = [p["description"] for p in MCP_INPUT_SCHEMA["properties"].values()]
    assert all("(" in text and ")" in text for text in descriptions)
    assert "billion cubic feet" in MCP_INPUT_SCHEMA["description"]
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(MCP_INPUT_SCHEMA)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for case in fixture["cases"]:
        jsonschema.validate(case["input"], MCP_INPUT_SCHEMA)


def test_fixture_matches_the_tool_on_the_bundled_snapshot():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    today = date.fromisoformat(fixture["today"])
    for case in fixture["cases"]:
        result = mcp_tool(dict(case["input"]), today=today)
        assert result == case["expected_output"]
        weeks = [row["week_ending"] for row in result["rows"]]
        assert weeks == sorted(weeks) and len(weeks) == result["row_count"] > 0
    for case in fixture["refused"]:
        with pytest.raises(McpInputError) as info:
            mcp_tool(dict(case["input"]), today=today)
        assert info.value.field == case["field"]
        assert str(info.value) == case["message"]
