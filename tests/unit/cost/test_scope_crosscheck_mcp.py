"""MCP wrapper for the scope cost cross-check (#2377)."""

from __future__ import annotations

import csv
import importlib.util
import json
import shutil
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.common.input_snapshot import InputIntegrityError
from worldenergydata.cost import scope_crosscheck as xc
from worldenergydata.cost import scope_crosscheck_mcp as mcp

REPO = Path(__file__).resolve().parents[3]
EXAMPLE = REPO / "examples" / "cost_crosscheck_invented_scope.json"
FIXTURE = REPO / "tests" / "fixtures" / "mcp" / "cost_scope_crosscheck.json"
SCRIPT = REPO / "scripts" / "cost" / "build_cost_crosscheck_snapshot.py"
WRAPPER_KEYS = {"tool", "tool_version", "function", "source"}


@pytest.fixture(scope="module")
def example():
    return json.loads(EXAMPLE.read_text())


@pytest.fixture(scope="module")
def demo(example):
    return mcp.mcp_tool(example, root=REPO)


def test_example_matches_cross_check_and_cli(example, demo):
    direct = json.loads(json.dumps(xc.cross_check(example, root=REPO), sort_keys=True))
    assert {k: v for k, v in demo.items() if k not in WRAPPER_KEYS} == direct

    typer = pytest.importorskip("typer")
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.cost_crosscheck import cost_crosscheck

    app = typer.Typer()
    app.command()(cost_crosscheck)
    cli = CliRunner().invoke(app, [str(EXAMPLE), "--root", str(REPO)])
    assert cli.exit_code == 0, cli.output
    assert {k: v for k, v in demo.items() if k not in WRAPPER_KEYS} == json.loads(
        cli.output
    )


def test_result_carries_version_and_sources(demo):
    assert demo["tool"] == "cost_scope_crosscheck"
    assert demo["tool_version"] == mcp.TOOL_VERSION
    assert demo["function"] == {
        "name": "worldenergydata.cost.scope_crosscheck.cross_check",
        "schema_version": xc.SCHEMA_VERSION,
    }
    tables = {t["table"]: t for t in demo["source"]["tables"]}
    assert set(tables) == {
        "unit_rates",
        "sanctioned_register",
        "field_opex",
        "cost_indices",
    }
    for table in tables.values():
        assert "licence" in table and table["licence_note"]
        assert table["source_addresses"]
        for item in table["files"]:
            assert item["path"].startswith("data/modules/cost/")
            assert (
                item["sha256"]
                == demo["datasets"][table["table"]]["files"][item["path"]]
            )
    # Retrieval dates come from ACCESSED_DATE; rows without one are counted, not dated.
    assert tables["sanctioned_register"]["retrieval_dates"]
    opex = tables["field_opex"]
    assert opex["retrieval_dates"] == []
    assert opex["rows_without_retrieval_date"] == opex["rows_cited"] > 0
    assert "not recorded" in opex["retrieval_date_note"]
    series = tables["cost_indices"]["series_used"]
    assert {s["component"] for s in series} == set(mcp.PUBLIC_INDEX_COMPONENTS)
    assert all(s["retrieval_date"] for s in series)


def test_escalation_is_public_ppi_only(demo, monkeypatch):
    text = json.dumps(demo["elements"])
    assert "ucci" not in text.lower()
    assert "public_only=True" in demo["money_basis"]["method"]

    real = xc.cross_check

    def with_ucci(scope, root="."):
        result = real(scope, root=root)
        result["elements"][0]["quote"]["escalation"][
            "index_used"
        ] = "index_ucci[2013:2020]"
        return result

    monkeypatch.setattr(xc, "cross_check", with_ucci)
    with pytest.raises(RuntimeError, match="index_ucci"):
        mcp.mcp_tool(json.loads(EXAMPLE.read_text()), root=REPO)


def test_public_index_first_year_matches_held_table():
    with open(REPO / xc.INDICES, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    first = max(
        min(int(r["YEAR"]) for r in rows if r["COMPONENT"] == component)
        for component in mcp.PUBLIC_INDEX_COMPONENTS
    )
    assert first == mcp.PUBLIC_INDEX_FIRST_YEAR


def test_host_tonnes_without_enough_sources_says_no_reference_range(tmp_path):
    # Copy the reference data, keeping floater rows from one source page only.
    shutil.copytree(
        REPO / "data/modules/cost/staging", tmp_path / "data/modules/cost/staging"
    )
    curated = tmp_path / xc.CURATED
    curated.mkdir(parents=True)
    for name in (
        "field_opex_observations.csv",
        "cost_component_timeseries.csv",
        "reference_series.manifest.json",
    ):
        shutil.copyfile(REPO / xc.CURATED / name, curated / name)
    with open(
        REPO / xc.CURATED / "unit_rates.csv", newline="", encoding="utf-8"
    ) as handle:
        reader = csv.DictReader(handle)
        rows = [r for r in reader if r["RATE_ID"] != "flt-martin-linge-topsides-2012"]
        fields = reader.fieldnames
    with open(curated / "unit_rates.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    result = mcp.mcp_tool({"quantities": {"host_tonnes": 20000}}, root=tmp_path)
    (host,) = result["elements"]
    assert host["element"] == "host_tonnes"
    assert host["status"] == xc.NO_RANGE
    assert host["reason"]
    assert host.get("range") is None and host.get("scaled_range") is None
    assert result["summary"]["no_reference_range"] == ["host_tonnes"]


def test_host_tonnes_on_main_lists_its_source_rows():
    result = mcp.mcp_tool({"quantities": {"host_tonnes": 20000}}, root=REPO)
    (host,) = result["elements"]
    if host["status"] == xc.RANGE:
        assert len({r["source_url"] for r in host["source_rows"]}) >= xc.MIN_SOURCES
    else:
        assert host["reason"]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"water_depth_m": 20000}, "water_depth_m"),
        ({"quantities": {"wells": -1}}, "quantities.wells"),
        ({"quantities": {"wells": 2.5}}, "quantities.wells"),
        ({"quantities": {"surf_km": 30000}}, "quantities.surf_km"),
        ({"quantities": {"pipelines": 1}}, "quantities.pipelines"),
        (
            {"quotes": {"trees": {"value": 80, "currency": "USD", "money_year": 1990}}},
            "quotes.trees.money_year",
        ),
        (
            {"quotes": {"trees": {"value": 80, "currency": "USD", "money_year": 2030}}},
            "quotes.trees.money_year",
        ),
        (
            {
                "quotes": {
                    "opex_per_boe": {
                        "value": 5000,
                        "currency": "USD",
                        "money_year": 2026,
                        "cost_scope": "production",
                    }
                }
            },
            "quotes.opex_per_boe.value",
        ),
        ({"fid_year": "2026"}, "fid_year"),
        ({"colour": "red"}, "colour"),
    ],
)
def test_out_of_range_input_is_refused_with_the_field(example, change, field):
    payload = json.loads(json.dumps(example))
    for key, value in change.items():
        if isinstance(value, dict) and isinstance(payload.get(key), dict):
            payload[key] = {**payload[key], **value}
        else:
            payload[key] = value
    with pytest.raises(mcp.ScopeInputError) as caught:
        mcp.mcp_tool(payload, root=REPO)
    assert caught.value.field == field
    assert str(caught.value).startswith(field)


def _as_numpy(value, kind):
    # Every number in the scope becomes a NumPy scalar; text and booleans stay.
    if isinstance(value, dict):
        return {k: _as_numpy(v, kind) for k, v in value.items()}
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return kind(value) if isinstance(value, int) else np.float64(value)


@pytest.mark.parametrize("kind", [np.int64, np.int32])
def test_numpy_numbers_give_the_plain_result(example, demo, kind):
    # Issue 2654: quantities.wells as numpy.int64 was refused as not a number.
    payload = _as_numpy(example, kind)
    assert type(payload["quantities"]["wells"]) is kind
    assert mcp.mcp_tool(payload, root=REPO) == demo
    assert type(payload["quantities"]["wells"]) is kind  # caller's dict untouched


@pytest.mark.parametrize(
    "value",
    [
        np.bool_(True),
        np.float64("nan"),
        np.timedelta64(4, "ns"),
        np.timedelta64("NaT", "ns"),
        pytest.param(Fraction(10**400), id="fraction-1e400"),
        pytest.param(10**400, id="int-1e400"),
        np.datetime64("2020"),
        np.complex128(4),
        np.ma.masked,
        None,
        "4",
    ],
)
def test_unusual_numbers_are_refused_with_the_field(value):
    with pytest.raises(mcp.ScopeInputError) as caught:
        mcp.mcp_tool({"quantities": {"wells": value}}, root=REPO)
    assert caught.value.field == "quantities.wells"


def test_cross_field_rule_names_the_field():
    with pytest.raises(mcp.ScopeInputError) as caught:
        mcp.mcp_tool(
            {"quotes": {"trees": {"value": 1, "currency": "USD", "money_year": 2026}}},
            root=REPO,
        )
    assert caught.value.field == "quotes.trees"
    with pytest.raises(mcp.ScopeInputError, match="at least one"):
        mcp.mcp_tool({"quantities": {}}, root=REPO)


def test_output_is_deterministic(example, demo):
    again = mcp.mcp_tool(example, root=REPO)
    assert again == demo
    assert json.dumps(again, sort_keys=True) == json.dumps(demo, sort_keys=True)
    assert list(demo) == sorted(demo)


def test_fixture_matches_the_function():
    fixture = json.loads(FIXTURE.read_text())
    assert fixture["tool"] == mcp.TOOL_NAME
    assert fixture["input"] == json.loads(EXAMPLE.read_text())
    assert (
        mcp.mcp_tool(fixture["input"], root=REPO) == fixture["expected_output"]
    ), "regenerate with scripts/cost/build_cost_crosscheck_snapshot.py --fixture"


def _leaves(schema, path=""):
    if schema.get("type") == "object":
        for key, child in schema.get("properties", {}).items():
            yield from _leaves(child, f"{path}.{key}" if path else key)
    else:
        yield path, schema


def test_every_schema_field_states_its_unit():
    units = (
        "(m)",
        "(year)",
        "(count)",
        "(km)",
        "(t,",
        "USD million",
        "USD/boe",
        "no unit",
    )
    for path, leaf in _leaves(mcp.MCP_INPUT_SCHEMA):
        assert any(unit in leaf["description"] for unit in units), path


def test_schema_fields_match_the_documented_input_schema():
    documented = json.loads(
        (REPO / "docs/modules/cost/scope_crosscheck_input.schema.json").read_text()
    )
    mine = mcp.MCP_INPUT_SCHEMA["properties"]
    assert set(mine) == set(documented["properties"])
    for key in ("quantities", "quotes"):
        assert set(mine[key]["properties"]) == set(
            documented["properties"][key]["properties"]
        )


def test_snapshot_sidecar_is_deterministic(tmp_path):
    first = mcp.build_snapshot(tmp_path / "a", REPO)
    second = mcp.build_snapshot(tmp_path / "b", REPO)
    assert first == second
    assert (tmp_path / "a/snapshot.json").read_bytes() == (
        tmp_path / "b/snapshot.json"
    ).read_bytes()
    for item in first["files"]:
        written = tmp_path / "a" / item["path"]
        assert mcp._sha(written) == item["sha256"]
        assert "retrieval_dates" in item and "rows_without_retrieval_date" in item
    index = next(f for f in first["files"] if f["table"] == "cost_indices")
    text = (tmp_path / "a" / index["path"]).read_text()
    assert "index_ucci" not in text and "index_uoci" not in text
    assert {s["component"] for s in index["series"]} == set(mcp.PUBLIC_INDEX_COMPONENTS)


def test_snapshot_script_writes_bundle(tmp_path):
    spec = importlib.util.spec_from_file_location("snapshot_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main([str(tmp_path / "out"), "--root", str(REPO)])
    sidecar = json.loads((tmp_path / "out/snapshot.json").read_text())
    assert sidecar["tool"] == mcp.TOOL_NAME
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == sorted(
        [f["path"] for f in sidecar["files"]] + ["snapshot.json"]
    )


def test_source_block_holds_when_the_checkout_sits_under_a_data_folder(
    tmp_path, example, demo
):
    # scope_crosscheck labels start at the first "data" path part, so a checkout
    # under ".../data/<repo>" must not make the source block reread a wrong path.
    root = tmp_path / "data" / "checkout"
    shutil.copytree(REPO / "data/modules/cost", root / "data/modules/cost")
    result = mcp.mcp_tool(example, root=root)
    assert result["source"] == demo["source"]
    assert result["elements"] == demo["elements"]


# ----------------------------------------------- snapshot input integrity (#1048)

SNAPSHOT_INPUTS = [
    *(p for paths in mcp._SNAPSHOT_CSVS.values() for p in paths),
    xc.INDICES,
    mcp.MANIFEST,
]


def _snapshot_root(tmp_path, *, manifest=True):
    root = tmp_path / "root"
    for rel in SNAPSHOT_INPUTS:
        if rel == mcp.MANIFEST and not manifest:
            continue
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, root / rel)
    return root


def _change_during_render(monkeypatch, path):
    calls = []
    dates = mcp._dates

    def mutate(rows):
        if not calls:
            with open(path, "ab") as handle:
                handle.write(b"\n")
        calls.append(1)
        return dates(rows)

    monkeypatch.setattr(mcp, "_dates", mutate)


@pytest.mark.parametrize(
    "rel", [xc.CURATED / "unit_rates.csv", xc.INDICES, mcp.MANIFEST]
)
def test_snapshot_input_changed_mid_build_fails_and_keeps_outputs(
    tmp_path, monkeypatch, rel
):
    root = _snapshot_root(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "snapshot.json").write_bytes(b"previous\n")
    _change_during_render(monkeypatch, root / rel)
    with pytest.raises(InputIntegrityError) as error:
        mcp.build_snapshot(out, root)
    assert error.value.reason == "changed"
    assert sorted(p.name for p in out.iterdir()) == ["snapshot.json"]
    assert (out / "snapshot.json").read_bytes() == b"previous\n"


def test_snapshot_missing_input_fails_before_any_write(tmp_path):
    root = _snapshot_root(tmp_path)
    (root / mcp._SNAPSHOT_CSVS["sanctioned_register"][-1]).unlink()
    out = tmp_path / "out"
    with pytest.raises(InputIntegrityError) as error:
        mcp.build_snapshot(out, root)
    assert error.value.reason == "unreadable"
    assert not out.exists() or not any(out.iterdir())


def test_snapshot_digests_are_those_of_the_source_bytes(tmp_path):
    root = _snapshot_root(tmp_path)
    sidecar = mcp.build_snapshot(tmp_path / "out", root)
    by_path = {f["path"]: f for f in sidecar["files"]}
    for paths in mcp._SNAPSHOT_CSVS.values():
        for rel in paths:
            assert by_path[rel.name]["sha256"] == mcp._sha(root / rel)
            assert (tmp_path / "out" / rel.name).read_bytes() == (
                root / rel
            ).read_bytes()
    index = by_path[mcp.PUBLIC_INDEX_CSV]
    assert index["source_sha256"] == mcp._sha(root / xc.INDICES)
    assert index["sha256"] == mcp._sha(tmp_path / "out" / mcp.PUBLIC_INDEX_CSV)


def test_snapshot_without_reference_manifest_lists_no_series(tmp_path):
    root = _snapshot_root(tmp_path, manifest=False)
    sidecar = mcp.build_snapshot(tmp_path / "out", root)
    index = next(f for f in sidecar["files"] if f["table"] == "cost_indices")
    assert index["series"] == []


@pytest.mark.parametrize("bad", [True, None, 1.5, 3])
def test_snapshot_refuses_a_non_path_out_dir_or_root(tmp_path, bad):
    with pytest.raises(TypeError):
        mcp.build_snapshot(bad, REPO)
    if bad is not None:
        with pytest.raises(TypeError):
            mcp.build_snapshot(tmp_path / "out", bad)


# ------------------------------- reference-series manifest shape (#2737 follow-up)

_GOOD_MANIFEST = json.loads((REPO / mcp.MANIFEST).read_text(encoding="utf-8"))


def _manifest_with(**changes):
    manifest = json.loads(json.dumps(_GOOD_MANIFEST))
    manifest.update(changes)
    return json.dumps(manifest).encode("utf-8")


def _series_with(**changes):
    series = json.loads(json.dumps(_GOOD_MANIFEST["series"]))
    series[0].update(changes)
    return _manifest_with(series=series)


BAD_MANIFESTS = {
    "null": b"null",
    "array": b"[]",
    "empty-object": b"{}",
    "number": b"3",
    "nan": b"NaN",
    "zero-bytes": b"",
    "not-utf8": b"\xff{}",
    "no-series": _manifest_with(series=None),
    "series-not-list": _manifest_with(series={"index_cpi": {}}),
    "series-item-null": _manifest_with(series=[None]),
    "wrong-schema": _manifest_with(schema="cost_reference_series_manifest.v0"),
    "no-date": _manifest_with(retrieved_date=None),
    "date-nan": _manifest_with(retrieved_date=float("nan")),
    "date-bool": _manifest_with(retrieved_date=True),
    "date-malformed": _manifest_with(retrieved_date="2026-02-31"),
    "date-text": _manifest_with(retrieved_date="18 Dec 2026"),
    "component-missing": _series_with(component=None),
    "component-bool": _series_with(component=True),
    "component-number": _series_with(component=3),
    "component-blank": _series_with(component="  "),
    "url-nan": _series_with(source_url=float("nan")),
    "id-missing": _series_with(series_id=None),
}


@pytest.mark.parametrize("raw", BAD_MANIFESTS.values(), ids=BAD_MANIFESTS.keys())
def test_snapshot_refuses_a_malformed_reference_manifest(tmp_path, raw):
    root = _snapshot_root(tmp_path)
    (root / mcp.MANIFEST).write_bytes(raw)
    out = tmp_path / "out"
    with pytest.raises(mcp.ScopeInputError) as error:
        mcp.build_snapshot(out, root)
    assert error.value.field.startswith("reference_series.manifest")
    assert not out.exists() or not any(out.iterdir())


@pytest.mark.parametrize("raw", [b"null", b"[]", b"{}"], ids=["null", "array", "{}"])
def test_tool_refuses_a_malformed_reference_manifest(tmp_path, example, raw):
    root = tmp_path / "root"
    shutil.copytree(REPO / "data/modules/cost", root / "data/modules/cost")
    (root / mcp.MANIFEST).write_bytes(raw)
    with pytest.raises(mcp.ScopeInputError) as error:
        mcp.mcp_tool(example, root=root)
    assert error.value.field.startswith("reference_series.manifest")


def test_held_manifest_still_lists_its_series(tmp_path):
    sidecar = mcp.build_snapshot(tmp_path / "out", _snapshot_root(tmp_path))
    index = next(f for f in sidecar["files"] if f["table"] == "cost_indices")
    held = sorted(
        s["component"]
        for s in _GOOD_MANIFEST["series"]
        if s["component"] in mcp.PUBLIC_INDEX_COMPONENTS
    )
    assert [s["component"] for s in index["series"]] == held
    assert {s["retrieval_date"] for s in index["series"]} == {"2026-12-18"}


def _odd_values():
    np = pytest.importorskip("numpy")
    return [
        np.True_,
        np.int64(3),
        np.timedelta64(1, "D"),
        np.ma.masked,
        float("nan"),
        1 + 2j,
        __import__("datetime").datetime(2026, 1, 1),
        __import__("datetime").timedelta(days=1),
        b"out",
    ]


@pytest.mark.parametrize("index", range(9))
def test_snapshot_refuses_odd_out_dir_or_root(tmp_path, monkeypatch, index):
    monkeypatch.chdir(tmp_path)  # a wrongly accepted value must not write here
    bad = _odd_values()[index]
    with pytest.raises(TypeError):
        mcp.build_snapshot(bad, REPO)
    with pytest.raises(TypeError):
        mcp.build_snapshot(tmp_path / "out", bad)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("text", ["", "   ", "out\0dir"], ids=["empty", "blank", "nul"])
def test_snapshot_refuses_malformed_path_text(tmp_path, monkeypatch, text):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(mcp.ScopeInputError) as error:
        mcp.build_snapshot(text, REPO)
    assert error.value.field == "out_dir"
    with pytest.raises(mcp.ScopeInputError) as error:
        mcp.build_snapshot(tmp_path / "out", text)
    assert error.value.field == "root"
    assert list(tmp_path.iterdir()) == []
