"""Probe evidence to run-manifest source records (issue 451); synthetic data only."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from worldenergydata.common.catalog import DatasetEntry
from worldenergydata.common.run_manifest import (
    CatalogRef,
    OutputRef,
    RunManifest,
    SourceDatasetRef,
)
from worldenergydata.common.source_readiness import manifest_dataset_ref, probe_source

AS_OF = datetime(2026, 10, 19, tzinfo=timezone.utc)
PROVENANCE = {
    "dataset_version": "2026-10",
    "source_authority": "BSEE",
    "source_url": "https://www.data.bsee.gov/",
    "license": "public-domain",
    "source_class": "public-federal-bsee",
    "retrieved_at": "2026-10-18T00:00:00Z",
    "content_sha256": "b" * 64,
    "derivation_path": ("bsee-production-raw",),
}


def evidence(tmp_path, content="API_WELL_NUMBER,OIL\nw,1\n", **overrides):
    if content is not None:
        (tmp_path / "production.csv").write_text(content, encoding="utf-8")
    options = {
        "source": "bsee",
        "as_of": AS_OF,
        "data_as_of": AS_OF - timedelta(days=2),
        "max_age": timedelta(days=3),
        "required_columns": ("API_WELL_NUMBER",),
        "entity_columns": {"well": ("API_WELL_NUMBER",)},
        "sampled": False,
        "local_only": False,
    }
    options.update(overrides)
    entry = DatasetEntry("production", "production.csv", "csv", "production", 0)
    return probe_source(entry, tmp_path, **options)


def test_usable_evidence_becomes_real_reference(tmp_path):
    ref = manifest_dataset_ref(evidence(tmp_path), **PROVENANCE)
    assert isinstance(ref, SourceDatasetRef)
    assert (ref.dataset_id, ref.state, ref.domain) == ("production", "real", "bsee")
    # Oct 19 minus 2 days = Oct 17; 3 days = 259200 s.
    assert ref.data_as_of == "2026-10-17"
    assert ref.freshness_criteria == "age <= 259200 s at 2026-10-19T00:00:00+00:00"
    assert ref.unavailable_reason is None


@pytest.mark.parametrize(
    "content,options,state,reason",
    [
        ("API_WELL_NUMBER,OIL\n", {}, "empty", "empty"),
        ("version https://git-lfs.github.com/spec/v1\n", {}, "lfs_stub", "lfs_stub"),
        (None, {"data_as_of": AS_OF - timedelta(days=4)}, "stale", "stale"),
        (None, {"local_only": True}, "external_only", "external_root"),
        (None, {"sampled": True}, "real", "sampled"),
        (None, {"blocked_by": ("#365",)}, "real", "pending_ingest"),
        (None, {"data_as_of": None}, "real", "not_evaluated"),
    ],
)
def test_blockers_carry_into_reference(tmp_path, content, options, state, reason):
    if content is None:
        content = "API_WELL_NUMBER,OIL\nw,1\n"
    ref = manifest_dataset_ref(evidence(tmp_path, content, **options), **PROVENANCE)
    assert ref.state == state
    assert reason in ref.unavailable_reason


def test_missing_provenance_is_a_stated_reason(tmp_path):
    ref = manifest_dataset_ref(
        evidence(tmp_path), **{**PROVENANCE, "source_url": None}
    )
    assert ref.unavailable_reason == "provenance_not_supplied"


@pytest.mark.parametrize(
    "content", [None, 'API_WELL_NUMBER,OIL\n"unterminated', "A,A\nx,x\n"]
)
def test_outcomes_without_manifest_state_are_refused(tmp_path, content):
    found = evidence(tmp_path, content=content)
    assert found["availability"] in {"missing", "invalid"}
    with pytest.raises(ValueError, match="no manifest state"):
        manifest_dataset_ref(found, **PROVENANCE)


@pytest.mark.parametrize(
    "change",
    [
        {"usable": True, "reasons": ["stale"]},
        {"usable": "yes"},
        {"reasons": "stale"},
        {"availability": None},
        {"local_only": np.bool_(False)},
        {"max_age_seconds": float("nan")},
        {"max_age_seconds": np.int32(5)},
        {"data_as_of": "2026-10-17"},
        {"as_of": None},
    ],
)
def test_malformed_evidence_is_refused(tmp_path, change):
    with pytest.raises(ValueError):
        manifest_dataset_ref({**evidence(tmp_path), **change}, **PROVENANCE)


def test_evidence_must_be_complete_mapping(tmp_path):
    found = evidence(tmp_path)
    del found["reasons"]
    with pytest.raises(ValueError):
        manifest_dataset_ref(found, **PROVENANCE)
    with pytest.raises(ValueError):
        manifest_dataset_ref(None, **PROVENANCE)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_url", True),
        ("source_url", float("nan")),
        ("content_sha256", np.int32(1)),
        ("retrieved_at", datetime(2026, 10, 18, tzinfo=timezone.utc)),
        ("retrieved_at", timedelta(days=1)),
        ("license", 1j),
        ("derivation_path", ["raw"]),
        ("source_url", "http://www.data.bsee.gov/"),
    ],
)
def test_provenance_uses_manifest_validation(tmp_path, field, value):
    with pytest.raises(ValueError):
        manifest_dataset_ref(evidence(tmp_path), **{**PROVENANCE, field: value})


@pytest.mark.parametrize(
    "options,readiness",
    [({}, "declared-eligible"), ({"max_age": timedelta(days=1)}, "blocked")],
)
def test_reference_feeds_run_manifest_readiness(tmp_path, options, readiness):
    ref = manifest_dataset_ref(evidence(tmp_path, **options), **PROVENANCE)
    manifest = RunManifest(
        schema_version=1,
        run_id="example-run",
        attempt_id="attempt-1",
        created_at="2026-10-19T00:00:00Z",
        code_ref="example-code",
        scope="bsee-well-operations",
        catalog_ref=CatalogRef(
            "data-catalog", "1", "2026-10-18T00:00:00Z", "a" * 64, None
        ),
        probe_set=("source-readiness",),
        datasets=(ref,),
        outputs=(OutputRef("out/summary.json", "c" * 64, None),),
        limitations=("synthetic",),
        rerun_of_attempt_id=None,
        supersedes_run_id=None,
    )
    assert RunManifest.from_yaml(manifest.to_yaml()) == manifest
    assert manifest.readiness() == readiness
