import json
from pathlib import Path

import pytest

from tests.unit.federal_acreage.fixture_paths import EXAMPLE_DIR, FIXTURE
from worldenergydata.federal_acreage.evidence import evaluate
from worldenergydata.federal_acreage.federal_acreage import FederalAcreage
from worldenergydata.federal_acreage.provider import FixtureRecordProvider
from worldenergydata.federal_acreage.report import write_outputs


def test_fixture_and_version(tmp_path):
    provider = FixtureRecordProvider(FIXTURE)
    records, sources = provider.records_for_tract(provider.tract)
    assert len(records) == 6
    assert sources[0].kind == "fixture"
    payload = json.loads(FIXTURE.read_text())
    payload["schema_version"] = "wrong"
    path = tmp_path / "wrong.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        FixtureRecordProvider(path)


def test_live_provider_seam(tmp_path):
    fixture = FixtureRecordProvider(FIXTURE)

    class LiveProvider:
        def records_for_tract(self, tract):
            records, sources = fixture.records_for_tract(tract)
            sources = [s.model_copy(update={"kind": "live"}) for s in sources]
            return records, sources

    result = evaluate(fixture.tract, *LiveProvider().records_for_tract(fixture.tract))
    outputs = write_outputs(result, tmp_path, "live_test")
    assert "FIXTURE-DATA" not in outputs["report_html"].read_text()
    assert result.acreage.leased_acres.value == 200


def test_router(tmp_path):
    cfg = dict(
        data=dict(source="fixture", file="fixture_records.json"),
        Analysis=dict(
            analysis_root_folder=str(EXAMPLE_DIR),
            result_folder=str(tmp_path),
        ),
        meta=dict(label="pilot"),
    )
    result = FederalAcreage().router(cfg)
    assert result["federal_acreage"]["status"] == "completed"
    cfg["data"]["source"] = "live"
    with pytest.raises(ValueError):
        FederalAcreage().router(cfg)


def test_router_rejects_invalid_offset_before_screening(tmp_path):
    """An invalid offset must never certify a single active 40-acre lease."""
    data = json.loads(FIXTURE.read_text())
    lease = data["records"][-1]
    lease["effective_date"] = "2026-01-01"
    data["records"] = [lease]
    data["tract"].update(aliquots=lease["aliquots"], gross_area_acres=40)
    data["sources"][0]["retrieved_at"] = "2026-01-01T00:00:00+00:60"
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps(data))
    cfg = dict(
        data=dict(source="fixture", file=fixture.name),
        Analysis=dict(analysis_root_folder=tmp_path, result_folder=tmp_path),
    )
    with pytest.raises(ValueError, match="retrieved_at"):
        FederalAcreage().router(cfg)
    assert list(tmp_path.iterdir()) == [fixture]


def test_router_rejects_expired_status_on_first_effective_day(tmp_path):
    """Two disjoint cells cover 80 acres, but b cannot be expired on January 1."""
    data = json.loads(FIXTURE.read_text())
    data["tract"].update(aliquots=["NE-NE", "NW-NE"], gross_area_acres=80)
    source = data["sources"][0]
    data["sources"] = [
        dict(source, source_id="a", retrieved_at="2026-01-01T00:00:00Z"),
        dict(source, source_id="b", retrieved_at="2026-07-01T00:00:00Z"),
    ]
    active, expired = data["records"][:2]
    active.update(record_serial="a", source_id="a", aliquots=["NE-NE"])
    expired.update(
        record_serial="b",
        source_id="b",
        aliquots=["NW-NE"],
        effective_date="2026-01-01",
        expiration_date=None,
    )
    for record in (active, expired):
        record["area"]["value"] = 40
    data["records"] = [active, expired]
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps(data))
    cfg = dict(
        data=dict(source="fixture", file=fixture.name),
        Analysis=dict(analysis_root_folder=tmp_path, result_folder=tmp_path),
    )
    outputs = FederalAcreage().router(cfg)["federal_acreage"]["outputs"]
    result = json.loads(Path(outputs["result_json"]).read_text(encoding="utf-8"))
    assert result["screening_status"] == "evidence_partial"
    assert result["acreage"]["federal_record_coverage_acres"]["value"] == 80
    for key in ("leased_acres", "expired_or_nonleased_acres"):
        assert result["acreage"][key]["status"] == "ambiguous"
        assert result["acreage"][key]["value"] is None
    assert [(e["kind"], e["record_serials"]) for e in result["exceptions"]] == [
        ("stale_status", ["b"])
    ]


def test_fixture_uses_repository_licence():
    provider = FixtureRecordProvider(FIXTURE)
    _, sources = provider.records_for_tract(provider.tract)
    assert sources[0].license_note == (
        "Synthetic authored fixture distributed under the repository licence (MIT); "
        "no live MLRS records or title evidence."
    )


@pytest.mark.parametrize("name", ["pilot_result.json", "pilot_report.html"])
def test_router_protects_fixture_before_writing(tmp_path, name):
    fixture = tmp_path / name
    fixture.write_bytes(FIXTURE.read_bytes())
    cfg = dict(
        data=dict(source="fixture", file=name),
        Analysis=dict(analysis_root_folder=tmp_path, result_folder=tmp_path),
        meta=dict(label="pilot"),
    )
    with pytest.raises(ValueError, match="fixture"):
        FederalAcreage().router(cfg)
    assert fixture.read_bytes() == FIXTURE.read_bytes()
    assert list(tmp_path.iterdir()) == [fixture]


def test_mutated_tract_cannot_move_fixture_grid():
    provider = FixtureRecordProvider(FIXTURE)
    tract = provider.tract
    tract.section = 13
    with pytest.raises(ValueError, match="section grid"):
        provider.records_for_tract(tract)


@pytest.mark.parametrize(
    "bad",
    [True, 0, float("nan"), b"pilot_result.json", ["pilot_result.json"]],
    ids=["bool", "int", "nan", "bytes", "list"],
)
def test_write_outputs_refuses_non_path_fixture_before_writing(tmp_path, bad):
    import numpy as np

    provider = FixtureRecordProvider(FIXTURE)
    result = evaluate(provider.tract, *provider.records_for_tract(provider.tract))
    for value in (bad, np.int32(3), np.timedelta64(1, "D")):
        with pytest.raises(TypeError, match="Fixture"):
            write_outputs(result, tmp_path / "out", "pilot", fixture=value)
    assert not (tmp_path / "out").exists()


def test_write_outputs_accepts_text_fixture_path(tmp_path):
    provider = FixtureRecordProvider(FIXTURE)
    result = evaluate(provider.tract, *provider.records_for_tract(provider.tract))
    fixture = tmp_path / "pilot_result.json"
    fixture.write_bytes(FIXTURE.read_bytes())
    with pytest.raises(ValueError, match="fixture"):
        write_outputs(result, tmp_path, "pilot", fixture=str(fixture))
    assert list(tmp_path.iterdir()) == [fixture]
    outputs = write_outputs(result, tmp_path, "other", fixture=str(fixture))
    assert all(path.exists() for path in outputs.values())
    assert fixture.read_bytes() == FIXTURE.read_bytes()
