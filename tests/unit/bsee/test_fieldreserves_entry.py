"""Offline entry-point checks with synthetic ZIPs and provenance."""

import csv
import importlib.util
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.unit.bsee.fieldreserves_helpers import FIXTURES, archive, history_archive
from worldenergydata.bsee.fieldreserves_fetch import (
    BASE,
    DISCLAIMER,
    emit_manifest,
    record,
)

ROOT = Path(__file__).parents[3]
spec = importlib.util.spec_from_file_location(
    "fieldreserves_entry", ROOT / "scripts/bsee/fetch_fieldreserves_family.py"
)
assert spec is not None and spec.loader is not None
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("live network forbidden")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", denied)


def cache(root: Path) -> None:
    records = []
    for name, body in [
        ("2024 Hist.zip", history_archive()),
        (
            "mastproddelimit.zip",
            archive(
                "mastproddelimit.txt", (FIXTURES / "synthetic_master.csv").read_bytes()
            ),
        ),
        (
            "appendbdelimit.zip",
            archive(
                "appendbdelimit.txt",
                b'"G00001","ZZ001","ZZ","001","ZZ 001"\n',
            ),
        ),
    ]:
        (root / name).write_bytes(body)
        records.append(
            record(
                BASE + "/FieldReserves/Files/" + name.replace(" ", "%20"),
                body,
                "2026-10-11T00:00:00Z",
            )
        )
    (root / "manifest.json").write_text(emit_manifest(records, terms=DISCLAIMER))


def test_cached_entry_emits_schema_and_complete_rows(tmp_path: Path) -> None:
    cache(tmp_path)
    # Input rows: three synthetic history, two master, one Appendix B mapping.
    assert entry.curate_cache(tmp_path) == {
        "history": 3,
        "production_master": 2,
        "appendix": 1,
    }
    data = json.loads((tmp_path / "schema.json").read_text())
    assert data["history"]["FIELD_NAME_CODE"] == "string"
    assert data["monthly"]["status"] == "fetch_only"
    assert data["appendix"]["BLOCK_NUMBER"] == "string"
    assert data["units"]["appendix"] == "Identifiers only; no physical quantities"
    assert "water: bbl" in data["units"]["production_master"]
    assert data["production_master"]["WATER_BBL"] == "Float64"
    assert (tmp_path / "curated_history.csv").read_text().count("\n") == 4
    assert (
        "G00001,ZZ001,ZZ,001,ZZ 001," in (tmp_path / "curated_appendix.csv").read_text()
    )


def test_cached_entry_rejects_tampered_original(tmp_path: Path) -> None:
    cache(tmp_path)
    (tmp_path / "2024 Hist.zip").write_bytes(b"tampered synthetic")
    with pytest.raises(ValueError, match="digest/size"):
        entry.curate_cache(tmp_path)


def test_cached_entry_rejects_wrong_origin(tmp_path: Path) -> None:
    cache(tmp_path)
    path = tmp_path / "manifest.json"
    path.write_text(path.read_text().replace(BASE, "https://other.gov"))
    with pytest.raises(ValueError, match="provenance"):
        entry.curate_cache(tmp_path)


def test_later_source_failure_leaves_no_partial_curated_output(tmp_path: Path) -> None:
    cache(tmp_path)
    (tmp_path / "mastproddelimit.zip").write_bytes(b"tampered synthetic")
    with pytest.raises(ValueError, match="digest/size"):
        entry.curate_cache(tmp_path)
    assert not list(tmp_path.glob("curated_*.csv"))


def test_existing_schema_preserved_before_any_writes(tmp_path: Path) -> None:
    cache(tmp_path)
    (tmp_path / "schema.json").write_text("preserved synthetic schema")
    with pytest.raises(FileExistsError):
        entry.curate_cache(tmp_path)
    assert (tmp_path / "schema.json").read_text() == "preserved synthetic schema"
    assert not list(tmp_path.glob("curated_*.csv"))


def test_appendix_digest_failure_leaves_no_curated_output(tmp_path: Path) -> None:
    cache(tmp_path)
    (tmp_path / "appendbdelimit.zip").write_bytes(b"tampered synthetic")
    with pytest.raises(ValueError, match="digest/size"):
        entry.curate_cache(tmp_path)
    assert not list(tmp_path.glob("curated_*.csv"))
    assert not (tmp_path / "schema.json").exists()


def test_existing_appendix_output_is_preserved(tmp_path: Path) -> None:
    cache(tmp_path)
    target = tmp_path / "curated_appendix.csv"
    target.write_text("preserved synthetic output")
    with pytest.raises(FileExistsError):
        entry.curate_cache(tmp_path)
    assert target.read_text() == "preserved synthetic output"
    assert not (tmp_path / "curated_history.csv").exists()


def test_gulf_fields_csv(tmp_path, monkeypatch, capsys):
    cache(tmp_path)
    manifest = tmp_path / "manifest.json"
    metadata = json.loads(manifest.read_text())
    production_stamp = "2026-10-11T00:00:01.123456Z"
    for item in metadata["records"]:
        if item["source_url"].endswith("/mastproddelimit.zip"):
            item["retrieved_utc"] = production_stamp
    manifest.write_text(json.dumps(metadata))
    monkeypatch.setattr(
        sys, "argv", ["fetch", "--cache-root", str(tmp_path), "--gulf-fields"]
    )
    entry.main()
    first, last = csv.DictReader(capsys.readouterr().out.splitlines())
    assert first["field_id"] == "ZZ001"
    assert first["reserves_version"] == "2023"
    assert first["recoverable_mmboe_hindsight"] == "0.00022"
    assert first["first_production_year"] == "2020"
    assert first["reserves_source"].endswith("/2024%20Hist.zip")
    assert first["production_source"].endswith("/mastproddelimit.zip")
    for row in (first, last):
        assert row["reserves_read_utc"] == "2026-10-11T00:00:00Z"
        assert row["production_read_utc"] == production_stamp
    assert last["field_id"] == "ZZ002"
    assert last["recoverable_mmboe_hindsight"] == "0.0001"
    assert last["first_production_year"] == last["water_depth_m"] == last["cost"] == ""
    assert not list(tmp_path.glob("curated*"))


def test_gulf_fields_rejects_malformed_utc_separator(tmp_path):
    cache(tmp_path)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        manifest.read_text().replace("2026-10-11T00:00:00Z", "2026-10-11Z00:00:00Z")
    )
    with pytest.raises(ValueError):
        entry.gulf_fields(tmp_path)


def test_gulf_fields_keep_latest_blank_and_earliest_lease(tmp_path, monkeypatch):
    cache(tmp_path)
    history, master = entry.load_history, entry.load_master

    def revised(*args, **kwargs):
        df = history(*args, **kwargs)
        df["YEAR"] = df["YEAR"].astype(np.int32)
        df.loc[1, "ORIGINAL_BOE"] = pd.NA
        df.loc[2, "ORIGINAL_BOE"] = 0
        return df.iloc[::-1]

    def earlier(*args, **kwargs):
        df = master(*args, **kwargs)
        df.loc[1, "FIRST_PRODUCTION_DATE"] = pd.Timestamp("1999-12-01")
        return df

    monkeypatch.setattr(entry, "load_history", revised)
    monkeypatch.setattr(entry, "load_master", earlier)
    fields = entry.gulf_fields(tmp_path).set_index("field_id")
    assert pd.isna(fields.loc["ZZ001", "recoverable_mmboe_hindsight"])
    assert fields.loc["ZZ001", "first_production_year"] == 1999
    assert fields.loc["ZZ002", "recoverable_mmboe_hindsight"] == 0


@pytest.mark.parametrize("problem", ["duplicate", "blank", "year", "infinite", "code"])
def test_gulf_fields_refuse_broken_history(tmp_path, monkeypatch, problem):
    cache(tmp_path)
    original = entry.load_history

    def broken(*args, **kwargs):
        df = original(*args, **kwargs)
        if problem == "duplicate":
            return pd.concat([df, df.iloc[:1]])
        if problem == "code":
            df.loc[0, "FIELD_NAME_CODE"] = "Z Z001"
        if problem == "blank":
            df["ORIGINAL_BOE"] = np.nan
        if problem == "year":
            df.loc[0, "YEAR"] = pd.NA
        if problem == "infinite":
            df.loc[2, "ORIGINAL_BOE"] = np.inf
        return df

    monkeypatch.setattr(entry, "load_history", broken)
    with pytest.raises(ValueError, match="YEAR|ORIGINAL_BOE|FIELD_NAME_CODE"):
        entry.gulf_fields(tmp_path)


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1),
        np.datetime64("2000"),
        2j,
        "",
    ],
)
def test_gulf_fields_requires_cache_path(bad):
    with pytest.raises(TypeError, match="Path"):
        entry.gulf_fields(bad)


@pytest.mark.parametrize("problem", ["duplicate", "missing", "tampered"])
def test_gulf_fields_refuse_broken_master(tmp_path, monkeypatch, problem):
    cache(tmp_path)
    original = entry.load_master

    def broken(*args, **kwargs):
        df = original(*args, **kwargs)
        if problem == "duplicate":
            return pd.concat([df, df.iloc[-1:]])
        return df.assign(FIRST_PRODUCTION_DATE=pd.NaT)

    monkeypatch.setattr(entry, "load_master", broken)
    if problem == "tampered":
        (tmp_path / "mastproddelimit.zip").write_bytes(b"bad")
    with pytest.raises(ValueError, match="LEASE_NUMBER|FIRST_PRODUCTION_DATE|digest"):
        entry.gulf_fields(tmp_path)
