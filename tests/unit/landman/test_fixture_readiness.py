"""The packaged county example is separate from live provider availability."""

import json
from importlib.resources import files
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from scripts.audit.data_freshness_scorecard import build_scorecard
from worldenergydata.cli.commands.landman import app

ROOT = Path(__file__).resolve().parents[3]


def test_landman_fixture_is_packaged_and_never_scored_as_live():
    manifest = yaml.safe_load((ROOT / "module-manifest.yaml").read_text())
    entry = next(m for m in manifest["modules"] if m["id"] == "landman")
    config = yaml.safe_load((ROOT / "config/landman.yml").read_text())
    assert config["fixture_catalog"] == entry["fixture_catalog"]
    fixture = ROOT / entry["fixture_catalog"]
    resource = files("worldenergydata.landman").joinpath(
        "fixtures/county_records_v1.json"
    )
    assert resource.read_bytes() == fixture.read_bytes()
    example = json.loads(fixture.read_bytes())
    assert example["mode"] == "fixture-only"
    assert [r["record_id"] for r in example["records"]] == [
        "SYN-TX-MIDLAND-001",
        "SYN-TX-REEVES-001",
    ]
    index = (ROOT / "MODULE_INDEX.md").read_text(encoding="utf-8").splitlines()
    assert "synthetic" in next(row for row in index if row.startswith("| `landman` |"))
    saved = json.loads((ROOT / "data/freshness-scorecard.json").read_text())
    row = saved["modules"]["landman"]
    assert row == build_scorecard(ROOT)["modules"]["landman"]
    assert row["fixture_readiness"] == "packaged"
    assert row["catalog_status"] == "not_applicable"
    assert row["freshness_status"] == "missing"
    assert row["dataset_count"] == row["record_count"] == 0
    assert row["last_refresh"] is row["scheduler_last_success_ts"] is None


def test_cli_distinguishes_packaged_fixture_from_record_search(tmp_path):
    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0
    output = " ".join(result.output.split())
    assert "Synthetic fixture" in output
    assert "packaged" in output
    assert "2 records" in output
    assert "Not implemented" in output


def test_missing_county_fixture_does_not_claim_readiness(tmp_path, monkeypatch):
    from worldenergydata.landman import fixtures

    monkeypatch.setattr(fixtures, "files", lambda package: tmp_path)
    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0
    output = " ".join(result.output.split())
    assert "Synthetic fixture" in output and "packaged" not in output
    assert "not established" in output


def test_cli_does_not_count_a_link_to_an_external_fixture(tmp_path, monkeypatch):
    from worldenergydata.landman import fixtures

    packaged = tmp_path / "fixtures"
    packaged.mkdir()
    outside = tmp_path / "external.json"
    outside.write_text('{"mode": "fixture-only", "records": [{}]}')
    try:
        (packaged / "county_records_v1.json").symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"Cannot create test symlink: {exc}")
    monkeypatch.setattr(fixtures, "files", lambda package: packaged)
    assert fixtures.county_fixture_count() is None

    # The status command must not show the linked record as packaged.
    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0
    output = " ".join(result.output.split())
    assert "Synthetic fixture" in output
    assert "packaged" not in output and "1 record" not in output
    assert "not established" in output


def test_cli_does_not_count_a_fixture_through_a_junction(tmp_path, monkeypatch):
    # Windows junction to a folder outside the package (#928). is_symlink()
    # is False for a junction, so simulate Path.is_junction (Python 3.12+).
    from worldenergydata.landman import fixtures

    packaged = tmp_path / "fixtures"
    packaged.mkdir()
    (packaged / "county_records_v1.json").write_text(
        '{"mode": "fixture-only", "records": [{}]}'
    )
    monkeypatch.setattr(
        Path, "is_junction", lambda self: self == packaged, raising=False
    )
    monkeypatch.setattr(fixtures, "files", lambda package: packaged)
    assert fixtures.county_fixture_count() is None

    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0
    output = " ".join(result.output.split())
    assert "Synthetic fixture" in output
    assert "packaged" not in output and "1 record" not in output
    assert "not established" in output


@pytest.mark.parametrize("linked", ["landman", "worldenergydata"])
def test_status_rejects_external_package_directory(tmp_path, monkeypatch, linked):
    from worldenergydata.landman import fixtures

    package = tmp_path / "src/worldenergydata/landman/fixtures"
    directory = next(parent for parent in package.parents if parent.name == linked)
    directory.parent.mkdir(parents=True)
    external = tmp_path / "external"
    external.mkdir()
    try:
        directory.symlink_to(external, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Cannot create test symlink: {exc}")
    package.mkdir(parents=True)
    (package / "county_records_v1.json").write_text(
        '{"mode": "fixture-only", "records": [{}]}'
    )
    monkeypatch.setattr(fixtures, "files", lambda package_name: package)
    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0
    assert "packaged" not in result.output
    assert fixtures.county_fixture_count() is None
