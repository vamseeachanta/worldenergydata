# ABOUTME: TDD for the wed#927 BSEE HF pilot — snapshot admission, path-independent
# ABOUTME: identity, >=3 variations + exact replay, data_as_of exclusion, reference golden.
"""Runner-side tests for the BSEE public run-ledger pilot (worldenergydata#927).

Built against the REAL assetutilities.workflow_api signatures (verified on main):
identity.derive_run_identity, inputs.make_input/admit, output_contract, publication.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from assetutilities.workflow_api import identity, inputs

from worldenergydata.workflow_api import bsee_pilot as P

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN = (
    REPO_ROOT / "tests" / "workflow_api" / "goldens" / "bsee_production_summary.json"
)


# --- AC1: resource-intel snapshot provenance --------------------------------


def test_snapshot_descriptor_records_provenance(pilot_config):
    v = pilot_config["variants"][0]
    d = P.build_snapshot_descriptor(pilot_config, v["snapshot"], v["api12"])
    # URL / retrieval ts / sha256 snapshot_identity / rights / query+selection / schema
    assert d["public_locator"]["uri"]
    assert d["public_locator"].get("version")  # versioned (pinned)
    assert d["retrieved_at"].endswith("Z")
    assert len(d["snapshot_identity"]) == 64
    assert d["redistribution_rights"]
    assert d["selection"]["area"] and d["selection"]["api12"]
    assert "OIL_PRODUCTION" in d["schema"]
    # the pinned vintage is a SOURCE vintage, not a run timestamp
    assert d["vintage"] == d["data_as_of"]


# --- AC1/AC4: pinned admission passes; run-timestamp-only vintage rejected ---


def test_snapshot_pinned_admission_passes(pilot_config):
    v = pilot_config["variants"][0]
    d = P.build_snapshot_descriptor(pilot_config, v["snapshot"], v["api12"])
    rec = P.build_input_record(d, pilot_config)
    # admits without raising (Gate A) and mints an input_record_id
    assert inputs.admission_reason(rec) is None
    assert inputs.admit(rec) is rec
    assert len(inputs.input_record_id(rec)) == 64


def test_runtime_data_as_of_is_not_source_vintage(pilot_config):
    """A record with only a run-timestamp vintage (no pinned snapshot identity /
    unversioned locator) FAILS Gate A -- the missing snapshot is the rule."""
    unpinned = inputs.make_input(
        kind="dataset_snapshot",
        role="bsee_production_extract",
        schema_version="bsee-ogor-a-1",
        required_for_replay=True,
        content_digest=None,
        replay_location="content_addressed_dataset_object",
        redistribution_rights="owned",
        residency="public",
        source_authority="worldenergydata-synthetic-fixture",
        # unversioned locator + no snapshot_identity => "mutable_unpinned"
        public_locator={"uri": "synthetic://x"},
        data_as_of="2026-07-11T00:00:00Z",  # a run-timestamp-shaped vintage only
        snapshot_identity=None,
    )
    assert inputs.admission_reason(unpinned) == "mutable_unpinned"
    with pytest.raises(inputs.AdmissionError):
        inputs.admit(unpinned)


# --- AC2: >=3 meaningful variations + exactly 1 exact replay ----------------


def test_at_least_three_variations_plus_one_replay(pilot_summary):
    run_ids = pilot_summary["run_ids"]
    assert set(run_ids) == {"V1", "V2", "V3"}
    assert len(set(run_ids.values())) == 3  # distinct, not accidentally equal
    # exactly one exact replay (of the configured replay variant)
    assert pilot_summary["replay"]["same_run_id"] is True
    m = pilot_summary["metrics"]
    assert m["V1"]["total_oil_bbl"] == 90000.0  # README-anchored
    assert m["V2"]["total_oil_bbl"] < m["V1"]["total_oil_bbl"]  # strict subset
    assert m["V3"]["producing_well_count"] == 3  # distinct MC-778 block


# --- AC3: exact replay -> same run_id + output equality ----------------------


def test_exact_replay_same_run_id_and_equality(pilot_config):
    v = next(
        v for v in pilot_config["variants"] if v["id"] == pilot_config["replay_variant"]
    )
    a = P.build_projection_for_variant(pilot_config, v)
    b = P.build_projection_for_variant(pilot_config, v)
    assert a["run_id"] == b["run_id"]
    # equality over the timestamp-free curated set (no mismatch -> no raise)
    assert identity.assert_output_equality(
        a["output_equality"]["digest"], b["output_equality"]["digest"]
    )


def test_data_as_of_structurally_excluded_from_equality(pilot_config):
    """data_as_of lives in provenance (excluded from result_hash(payload)); two
    runs at different wall-clock times already pass exact-replay equality with no
    shared-runner change."""
    from worldenergydata.workflow_api import run_workflow

    e1 = run_workflow("bsee-production-summary")
    # data_as_of lives in PROVENANCE, never in the result payload that result_hash covers
    assert "data_as_of" in e1.provenance
    assert "data_as_of" not in json.dumps(e1.result)
    # so two runs are equal by result_hash regardless of the wall-clock stamp
    e2 = run_workflow("bsee-production-summary")
    assert (
        e1.determinism["result_hash"] == e2.determinism["result_hash"]
    )  # equality holds


# --- AC3/AC9: an equality mismatch blocks publication ------------------------


def test_equality_mismatch_blocks_publication(pilot_config):
    from assetutilities.workflow_api.publication import promotion as promotion_mod

    v = pilot_config["variants"][0]
    entry = P.build_projection_for_variant(pilot_config, v)
    from assetutilities.workflow_api.publication.hf_port import InMemoryHfPort
    from assetutilities.workflow_api.publication.ledger import Ledger

    m = promotion_mod.PromotionMachine(
        entry["projection"],
        hf_port=InMemoryHfPort(),
        ledger=Ledger(),
        egress=P.make_egress(),
    )
    m.validate()
    with pytest.raises(identity.OutputMismatchError):
        m.replay(observed_output_equality="0" * 64)  # perturbed -> mismatch
    assert m.state != "accepted"


# --- AC4: inputs complete/canonical/hashed/schema-valid/replayable ----------


def test_inputs_complete_canonical_hashed_schema_valid_replayable(pilot_config):
    v = pilot_config["variants"][0]
    d = P.build_snapshot_descriptor(pilot_config, v["snapshot"], v["api12"])
    rec = P.build_input_record(d, pilot_config)
    assert rec["schema_version"]  # schema-valid
    assert rec["content_digest"] and len(rec["content_digest"]) == 64  # hashed
    assert rec["replay_location"] in inputs.ALLOWED_REPLAY_LOCATIONS  # replayable
    assert rec["snapshot_identity"] == d["snapshot_identity"]  # pinned/canonical
    assert inputs.admission_reason(rec) is None  # complete


# --- AC2/AC5: reference determinism golden -----------------------------------


def test_bsee_reference_golden(pilot_config):
    golden = json.loads(GOLDEN.read_text())
    for v in pilot_config["variants"]:
        payload, _ = P.execute_variant(
            v["workflow"], v["api12"], v["group_label"], v["snapshot"], pilot_config
        )
        from assetutilities.workflow_api.envelope import result_hash

        g = golden[v["id"]]
        assert result_hash(payload) == g["result_hash"], v["id"]
        got = {o["basename"]: o["sha256"] for o in payload["outputs"]}
        assert got == g["outputs"], v["id"]


_HEADER = (
    b"LEASE_NUMBER,API_WELL_NUMBER,COMPLETION_NAME,PROD_DATE,DAYS_ON_PROD,"
    b"OIL_PRODUCTION,GAS_PRODUCTION,WATER_PRODUCTION,PROD_INTERVAL_CD,"
    b"UNIT_AGT_NUMBER,UNIT_ALOC_SUFFIX,PRODUCT_CODE\n"
)


def _snapshot(days=10, oil=3000, gas=0, water=0):
    return (
        _HEADER
        + (f"G1,608124000100,A1,202402,{days},{oil},{gas},{water},S01,,,O\n").encode()
    )


def test_integer_api12_selects_the_same_production_as_text():
    assert P.compute_metrics(_snapshot(), [608124000100]) == {
        "total_oil_bbl": 3000,
        "cumulative_oil_mmbbl": 0.003,
        "producing_well_count": 1,
        "peak_oil_rate_bopd": 300,
    }


@pytest.mark.parametrize("api", ["60812400010", "60812400010X", 608124000100.0])
def test_invalid_api12_is_rejected(api):
    with pytest.raises(ValueError, match="API12"):
        P.compute_metrics(_snapshot(), [api])


@pytest.mark.parametrize(
    "value",
    [
        # A year with this spelling would otherwise select the well by accident.
        np.datetime64("608124000100", "Y"),
        datetime(2024, 2, 1),
        timedelta(days=1),
        np.timedelta64(608124000100, "s"),
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        608124000100 + 0j,
        np.int32(123),
        "608124000100 ",
    ],
)
def test_metrics_require_csv_bytes_and_a_selection_list(value):
    with pytest.raises(ValueError, match="API12"):
        P.compute_metrics(_snapshot(), [value])
    with pytest.raises(ValueError, match="API12"):
        P.compute_metrics(_snapshot(), value)
    with pytest.raises(ValueError, match="bytes"):
        P.compute_metrics(value, [np.int64(608124000100)])


@pytest.mark.parametrize(
    "data, error",
    [
        (_snapshot().replace(b"OIL_PRODUCTION", b"OTHER"), "OIL_PRODUCTION"),
        (_snapshot().replace(b"DAYS_ON_PROD", b"OTHER"), "DAYS_ON_PROD"),
        (_snapshot().replace(b",O\n", b',"O\n'), "CSV"),
        (_snapshot().replace(b",O\n", b",O,extra\n"), "CSV"),
    ],
)
def test_malformed_snapshot_is_rejected(data, error):
    with pytest.raises(ValueError, match=error):
        P.compute_metrics(data, [np.int64(608124000100)])


@pytest.mark.parametrize("days", [40, 30, 0, -1, "NaN", "inf"])
def test_oil_requires_valid_producing_days(days):
    with pytest.raises(ValueError, match="DAYS_ON_PROD"):
        P.compute_metrics(_snapshot(days=days), ["608124000100"])


def test_leap_day_can_be_a_producing_day():
    result = P.compute_metrics(_snapshot(days=29), ["608124000100"])
    assert result["peak_oil_rate_bopd"] == pytest.approx(3000 / 29)


@pytest.mark.parametrize(
    "days,gas,water,count", [(0, 0, 0, 0), (2, 10, 0, 1), (2, 0, 5, 1)]
)
def test_producers_require_positive_volume(days, gas, water, count):
    data = _snapshot(days=days, oil=0, gas=gas, water=water)
    assert P.compute_metrics(data, ["608124000100"])["producing_well_count"] == count


@pytest.mark.parametrize(
    "oil,gas,water",
    [(0, "", 5), (0, "NaN", 5), (0, " nan ", 5), (0, 10, ""), (3000, "", "NaN")],
)
def test_known_positive_volume_counts_despite_missing_fields(oil, gas, water):
    data = _snapshot(days=2, oil=oil, gas=gas, water=water)
    assert P.compute_metrics(data, ["608124000100"])["producing_well_count"] == 1


@pytest.mark.parametrize(
    "gas,water", [("", 0), ("NaN", 0), (0, ""), (" ", "nan"), ("", "")]
)
def test_missing_volume_without_known_production_is_indeterminate(gas, water):
    data = _snapshot(days=0, oil=0, gas=gas, water=water)
    with pytest.raises(ValueError, match="indeterminate"):
        P.compute_metrics(data, ["608124000100"])


@pytest.mark.parametrize("gas,water", [(5, ""), ("NaN", 5)])
def test_missing_volume_is_resolved_only_by_the_same_well(gas, water):
    january = _snapshot(days=0, oil=0, gas="NaN").replace(b"202402", b"202401")
    february = _snapshot(oil=0, gas=gas, water=water).removeprefix(_HEADER)
    data = january + february
    well = np.int64(608124000100)
    assert P.compute_metrics(data, [well])["producing_well_count"] == 1

    other = january.removeprefix(_HEADER).replace(b"608124000100", b"608124000200")
    with pytest.raises(ValueError, match="indeterminate for 608124000200"):
        P.compute_metrics(data + other, [well, "608124000200"])


@pytest.mark.parametrize(
    "absent",
    [["GAS_PRODUCTION"], ["WATER_PRODUCTION"], ["GAS_PRODUCTION", "WATER_PRODUCTION"]],
)
def test_wr718_positive_oil_with_absent_volume_columns(tmp_path, absent):
    config = P.load_config()
    variant = config["variants"][0]
    snap = config["snapshots"][variant["snapshot"]]
    frame = pd.read_csv(REPO_ROOT / snap["fixture"], dtype=str, keep_default_na=False)
    archive = tmp_path / "sample_production.csv"
    frame.drop(columns=absent).to_csv(archive, index=False)
    snap["fixture"] = str(archive)
    entry = P.build_projection_for_variant(config, variant)
    summary = json.loads(entry["out_bytes"]["prod_summ_bsee_production_summary.json"])
    total = sum(row["O_CUMMULATIVE_PROD_MMBBL"] for row in summary["records"])
    assert total == pytest.approx(0.09)
    assert entry["metrics"] == {
        "total_oil_bbl": 90000,
        "producing_well_count": 2,
        "cumulative_oil_mmbbl": 0.09,
        "peak_oil_rate_bopd": 1000,
    }


@pytest.mark.parametrize("absent", [b"GAS_PRODUCTION", b"WATER_PRODUCTION"])
def test_absent_volume_needs_other_known_production(absent):
    data = _snapshot(oil=0, gas=5, water=5).replace(absent + b",", b"")
    data = data.replace(b",5,5,", b",5,")
    assert P.compute_metrics(data, ["608124000100"])["producing_well_count"] == 1
    for remaining in (b"0", b"NaN"):
        with pytest.raises(ValueError, match="indeterminate"):
            P.compute_metrics(
                data.replace(b",5,", b"," + remaining + b","), ["608124000100"]
            )


@pytest.mark.parametrize(
    "column",
    [
        "GAS_PRODUCTION",
        "WATER_PRODUCTION",
        "OIL_PRODUCTION",
        "DAYS_ON_PROD",
        "API_WELL_NUMBER",
        "PROD_DATE",
    ],
)
def test_duplicate_metric_header_is_rejected_before_rows(pilot_config, column):
    variant = pilot_config["variants"][0]
    snap = pilot_config["snapshots"][variant["snapshot"]]
    frame = pd.read_csv(REPO_ROOT / snap["fixture"], dtype=str, keep_default_na=False)
    # The second well produces only the duplicated volume. Last-column wins
    # would silently turn two producers into one.
    if column.endswith("_PRODUCTION"):
        other = [c for c in frame if c.endswith("_PRODUCTION") and c != column]
        frame.loc[frame.API_WELL_NUMBER == "177154051200", other] = "0"
    frame.insert(len(frame.columns), column, "0", allow_duplicates=True)
    with pytest.raises(ValueError, match=f"duplicate.*{column}"):
        P.compute_metrics(frame.to_csv(index=False).encode(), variant["api12"])


@pytest.mark.parametrize("oil", ["", "NaN", " "])
def test_missing_oil_is_rejected(oil):
    with pytest.raises(ValueError, match="OIL_PRODUCTION"):
        P.compute_metrics(_snapshot(oil=oil), ["608124000100"])


@pytest.mark.parametrize("bad", ["inf", "-inf", "-5", "1_000", "True", "0x10", "5 t"])
@pytest.mark.parametrize("column", ["oil", "gas", "water"])
def test_malformed_or_negative_volume_is_rejected(column, bad):
    kwargs = {"oil": 3000, "gas": 0, "water": 0, column: bad}
    with pytest.raises(ValueError, match="_PRODUCTION"):
        P.compute_metrics(_snapshot(**kwargs), ["608124000100"])


@pytest.mark.parametrize("data", [b"", _HEADER, _snapshot()])
def test_missing_observations_do_not_become_valid_zeros(data):
    with pytest.raises(ValueError, match="no .*rows"):
        P.compute_metrics(data, ["608124000200"])


def test_engine_uses_snapshot_directory(tmp_path, monkeypatch):
    config = P.load_config()
    variant = config["variants"][0]
    snap = config["snapshots"][variant["snapshot"]]
    data = P.read_fixture_bytes(snap["fixture"])
    example = tmp_path / snap["fixture"]
    example.parent.mkdir(parents=True)
    example.write_bytes(data)
    snap["fixture"] = "archive/sample_production.csv"
    archive = tmp_path / snap["fixture"]
    archive.parent.mkdir()
    archive.write_bytes(data.replace(b",31000,", b",32000,"))
    monkeypatch.setattr(P, "repo_root", lambda: tmp_path)
    entry = P.build_projection_for_variant(config, variant)
    assert entry["metrics"]["total_oil_bbl"] == 91000
    summary = json.loads(entry["out_bytes"]["prod_summ_bsee_production_summary.json"])
    total = sum(row["O_CUMMULATIVE_PROD_MMBBL"] for row in summary["records"])
    assert total == pytest.approx(0.091)
