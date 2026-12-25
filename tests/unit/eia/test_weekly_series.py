"""eia_weekly_series: lookup, MCP wrapper, snapshot builder and committed data (issue 2384)."""

import hashlib
import importlib.util
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.common.input_snapshot import InputIntegrityError
from worldenergydata.eia import bulk
from worldenergydata.eia import weekly_series as ws

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "tests/fixtures/mcp/eia_weekly_series.json"
COMMITTED = ROOT / "data/modules/eia/weekly"
CRUDE = {"feed": "petroleum_weekly", "series": "WCESTUS1"}


def _parity():
    return json.loads(CASES.read_text(encoding="utf-8"))


def _snapshot(fixture):
    values = {
        feed: {
            series: {date.fromisoformat(week): value for week, value in weeks.items()}
            for series, weeks in by_series.items()
        }
        for feed, by_series in fixture["snapshot"]["values"].items()
    }
    return ws.Snapshot(values, fixture["snapshot"]["sidecar"])


@pytest.fixture(scope="module")
def snapshot():
    return _snapshot(_parity())


def _call(snapshot, start="2026-11-20", end="2026-12-11", **changes):
    payload = {**CRUDE, "start_date": start, "end_date": end, **changes}
    return ws.mcp_tool(payload, snapshot=snapshot, today=date(2026, 12, 19))


def test_rows_are_oldest_first_with_unit_release_and_age(snapshot):
    result = _call(snapshot)
    assert result["rows"] == [
        {"week_ending": "2026-11-20", "value": 100},
        {"week_ending": "2026-12-04", "value": 120.5},
        {"week_ending": "2026-12-11", "value": 130},
    ]
    assert result["weeks_without_value"] == ["2026-11-27"]
    assert result["unit"] == "Thousand Barrels"
    assert result["snapshot_age_days"] == 2
    assert result["source"]["release_date"] == "2026-12-16T20:04:45-05:00"


def test_range_need_not_start_or_end_on_a_week_ending_day(snapshot):
    result = _call(snapshot, "2026-11-28", "2026-12-10")
    assert [r["week_ending"] for r in result["rows"]] == ["2026-12-04"]


@pytest.mark.parametrize(
    "changes,field",
    [
        ({"feed": "petroleum_monthly"}, "feed"),
        ({"series": "NOPE"}, "series"),
        ({"series": "NW2_EPG0_SWO_R48_BCF"}, "series"),
        ({"start_date": "2026-11-19"}, "start_date"),
        ({"end_date": "2026-12-12"}, "end_date"),
        ({"start_date": "2026-12-11", "end_date": "2026-12-04"}, "end_date"),
        ({"start_date": "2026-12-05", "end_date": "2026-12-06"}, "end_date"),
        ({"start_date": "20261120"}, "start_date"),
        ({"start_date": "2026-11-31"}, "start_date"),
        ({"end_date": 20261211}, "end_date"),
        ({"units": "bbl"}, "units"),
    ],
)
def test_bad_input_is_refused_by_field(snapshot, changes, field):
    result = _call(snapshot, **changes)
    assert result["error"]["field"] == field
    assert "rows" not in result


def test_range_outside_the_snapshot_names_the_covered_range(snapshot):
    error = _call(snapshot, end="2027-01-08")["error"]
    assert error["covered"] == {
        "first_week_ending": "2026-11-20",
        "last_week_ending": "2026-12-11",
    }


def test_missing_field_and_non_object_payload_are_refused(snapshot):
    assert ws.mcp_tool(CRUDE, snapshot=snapshot)["error"]["field"] == "start_date"
    assert ws.mcp_tool([], snapshot=snapshot)["error"]["field"] == "payload"


def test_schema_accepts_the_parity_inputs_and_states_each_unit():
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(ws.INPUT_SCHEMA)
    for case in _parity()["cases"]:
        known = case["input"]["series"] != "NOPE"
        assert validator.is_valid(case["input"]) == known, case["name"]
    text = ws.INPUT_SCHEMA["properties"]["series"]["description"]
    for feed in ws.SERIES.values():
        for series, (_, unit) in feed.items():
            assert f"{series}: " in text and f"[{unit}]" in text


def test_parity_cases_match_the_tool(snapshot):
    fixture = _parity()
    today = date.fromisoformat(fixture["today"])
    for case in fixture["cases"]:
        result = ws.mcp_tool(case["input"], snapshot=snapshot, today=today)
        assert json.loads(json.dumps(result)) == case["expected"], case["name"]


# --- Snapshot builder: each test changes the source file's shape -------------


def _entries(feed, weeks=("20261204", "20261211")):
    dataset, category = bulk.BULK_FEEDS[feed]
    ids = [f"{dataset}.{series}.W" for series in ws.SERIES[feed]]
    entries = [
        {
            "series_id": series_id,
            "name": name,
            "units": unit,
            "f": "W",
            "last_updated": "2026-12-16T20:04:45-05:00",
            "data": [[week, 7] for week in reversed(weeks)],
        }
        for series_id, (name, unit) in zip(ids, ws.SERIES[feed].values())
    ]
    tree = {
        "category_id": 1,
        "parent_category_id": 0,
        "name": category,
        "childseries": ids,
    }
    return [*entries, tree]


def _raw_dir(folder, change=lambda entries: None):
    for feed, (dataset, _) in bulk.BULK_FEEDS.items():
        entries = _entries(feed)
        if dataset == "PET":
            change(entries)
        with zipfile.ZipFile(folder / f"{dataset}.zip", "w") as archive:
            archive.writestr(f"{dataset}.txt", "\n".join(map(json.dumps, entries)))
    return folder


@pytest.fixture(scope="module")
def builder():
    path = ROOT / "scripts/eia/build_weekly_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_weekly_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RETRIEVED = {"PET": "2026-12-17T01:00:00+00:00", "NG": "2026-12-17T02:00:00+00:00"}


def test_built_snapshot_loads_and_a_changed_file_is_refused(builder, tmp_path):
    out = tmp_path / "out"
    sidecar = builder.build(_raw_dir(tmp_path), out, RETRIEVED)
    assert sidecar["feeds"]["petroleum_weekly"]["rows"] == 2
    held = ws.load_snapshot(out)
    assert held.values["petroleum_weekly"]["WCESTUS1"][date(2026, 12, 11)] == 7
    table = out / "petroleum_weekly.csv"
    table.write_text(table.read_text().replace(",7,", ",8,", 1))
    with pytest.raises(ValueError, match="digest differs"):
        ws.load_snapshot(out)


def _drop(entries):
    entries.pop(0)


def _rename(entries):
    entries[0]["name"] = "U.S. Stocks, Weekly"


def _change_unit(entries):
    entries[0]["units"] = "Million Barrels"


def _end_early(entries):
    entries[0]["data"] = entries[0]["data"][1:]


def _move_day(entries):
    entries[0]["data"][1][0] = "20261203"


def _repeat(entries):
    entries[0]["data"].append(["20261204", 9])


@pytest.mark.parametrize(
    "change,message",
    [
        (_drop, "not in the EIA file"),
        (_rename, "is now"),
        (_change_unit, "is now"),
        (_end_early, "no value for 2026-12-11"),
        (_move_day, "off the weekly cycle"),
        (_repeat, "repeats a week"),
    ],
)
def test_changed_source_stops_the_build_and_writes_nothing(
    builder, tmp_path, change, message
):
    out = tmp_path / "out"
    with pytest.raises(ValueError, match=message):
        builder.build(_raw_dir(tmp_path, change), out, RETRIEVED)
    assert not out.exists()


def test_source_changed_mid_build_fails_and_keeps_the_old_snapshot(
    builder, tmp_path, monkeypatch
):
    """Issue #1048: a source rewritten after it is parsed must stop the build."""
    raw = _raw_dir(tmp_path)
    out = tmp_path / "out"
    builder.build(raw, out, RETRIEVED)
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    real = builder.snapshot_table

    def table_then_rewrite(records, feed):
        if feed == "petroleum_weekly":
            # A valid later release: the old code parsed one file and recorded
            # the digest and release time of another.
            entries = _entries(feed)
            entries[0]["last_updated"] = "2026-12-23T20:04:45-05:00"
            with zipfile.ZipFile(raw / "PET.zip", "w") as archive:
                archive.writestr("PET.txt", "\n".join(map(json.dumps, entries)))
        return real(records, feed)

    monkeypatch.setattr(builder, "snapshot_table", table_then_rewrite)
    with pytest.raises(InputIntegrityError) as caught:
        builder.build(raw, out, RETRIEVED)
    assert (caught.value.reason, caught.value.identity) == ("changed", "PET")
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before


def test_missing_source_file_stops_the_build_and_writes_nothing(builder, tmp_path):
    raw = _raw_dir(tmp_path)
    (raw / "NG.zip").unlink()
    out = tmp_path / "out"
    with pytest.raises(InputIntegrityError) as caught:
        builder.build(raw, out, RETRIEVED)
    assert caught.value.reason == "unreadable"
    assert not out.exists()


# --- Committed data ----------------------------------------------------------


def test_committed_snapshot_is_complete_and_sourced():
    held = ws.load_snapshot(COMMITTED)  # checks digests, rows and columns
    for feed, entry in held.sidecar["feeds"].items():
        assert entry["source_url"].startswith(bulk.BULK_BASE_URL)
        assert len(entry["source_sha256"]) == 64
        assert entry["released_at"] and entry["retrieved_at_utc"]
        assert entry["values"] == sum(len(v) for v in held.values[feed].values())
        raw = (COMMITTED / entry["csv"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == entry["csv_sha256"]


def test_committed_regions_add_up_to_the_lower_48_states():
    """EIA rounds each region to 1 Bcf, so five regions differ by at most 3 Bcf."""
    gas = ws.load_snapshot(COMMITTED).values["gas_storage_weekly"]
    regions = [gas[f"NW2_EPG0_SWO_R{n}_BCF"] for n in (31, 32, 33, 34, 35)]
    for week, total in gas["NW2_EPG0_SWO_R48_BCF"].items():
        assert abs(sum(r[week] for r in regions) - total) <= 3, week


def test_committed_crude_stocks_match_the_published_week():
    """WCESTUS1, week ending 11 Dec 2026: 422,481 thousand barrels (PET.zip)."""
    payload = {**CRUDE, "start_date": "2026-12-04", "end_date": "2026-12-11"}
    result = ws.mcp_tool(payload, snapshot=ws.load_snapshot(COMMITTED))
    assert result["rows"][-1] == {"week_ending": "2026-12-11", "value": 422481}
