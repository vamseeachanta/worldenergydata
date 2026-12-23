"""Date-schema regression checks for directional-survey preparation."""

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.well_api12 import WellAPI12

ROOT = Path(__file__).resolve().parents[4]


def test_held_borehole_date_schema():
    """The held public borehole row carries source date names."""
    source = pd.read_csv(
        ROOT / "data/modules/bsee/current/wells/well_data.csv", nrows=1
    )
    before = source.copy(deep=True)
    api = WellAPI12()
    api.prepare_well_paths(pd.DataFrame(), {"merged_api12_df": source})
    for display, raw in (
        ("Total Depth Date", "TOTAL_DEPTH_DATE"),
        ("Spud Date", "WELL_SPUD_DATE"),
    ):
        assert api.output_data_api12_df[display].iloc[0] == pd.to_datetime(
            source[raw].iloc[0]
        )
    pd.testing.assert_frame_equal(source, before)
    assert api.output_data_well_path == {}


@pytest.mark.parametrize(
    "dates",
    [
        {"Total Depth Date": "2023-06-15", "Spud Date": "2023-04-10"},
        {"TOTAL_DEPTH_DATE": "2023-06-15", "WELL_SPUD_DATE": "2023-04-10"},
        {},
    ],
)
def test_date_metadata_does_not_change_geometry(dates):
    """Optional metadata has no role in minimum-curvature positions."""
    source = pd.DataFrame([{"API12": 1, "SURF_x_rel": 0, "SURF_y_rel": 0, **dates}])
    survey = pd.DataFrame(
        {
            "API12": [1, 1],
            "SURVEY_POINT_MD": [0, 1000],
            "INCL_ANG_DEG_VAL": [0, 0],
            "INCL_ANG_MIN_VAL": [0, 0],
            "DIR_DEG_VAL": [0, 0],
            "DIR_MINS_VAL": [0, 0],
            "WELL_N_S_CODE": ["N", "N"],
            "WELL_E_W_CODE": ["E", "E"],
        }
    )
    api = WellAPI12()
    api.prepare_well_paths(survey, {"merged_api12_df": source})
    path = api.output_data_well_path[1]
    assert path["x_coor"].tolist() == [0, 0]
    assert path["y_coor"].tolist() == [0, 0]
    assert path["z_coor"].iloc[-1] == pytest.approx(1000)
    if not dates:
        assert api.output_data_api12_df["Total Depth Date"].isna().all()
        assert api.output_data_api12_df["Spud Date"].isna().all()


def test_legacy_date_columns_keep_precedence():
    source = pd.DataFrame(
        [
            {
                "Total Depth Date": "2023-06-15",
                "TOTAL_DEPTH_DATE": "2023-07-20",
                "Spud Date": "2023-04-10",
                "WELL_SPUD_DATE": "2023-05-01",
            }
        ]
    )
    api = WellAPI12()
    api.prepare_well_paths(pd.DataFrame(), {"merged_api12_df": source})
    assert api.output_data_api12_df["Total Depth Date"].iloc[0] == pd.Timestamp(
        "2023-06-15"
    )
    assert api.output_data_api12_df["Spud Date"].iloc[0] == pd.Timestamp("2023-04-10")


def test_public_record_reproducible_and_revision_bound():
    import hashlib
    import json

    from worldenergydata.bsee.analysis.directional_survey_validation import build_record

    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    first = build_record(inputs)
    assert first == build_record(inputs)
    assert first["revision_history"][-1]["revision"] == first["revision"]
    assert first["summary"]["record_count"] == len(first["stations"])
    assert first["summary"]["passes"]["relative_tvd_ft"]
    for name, digest in first["input_digests"].items():
        assert digest == hashlib.sha256((inputs / name).read_bytes()).hexdigest()
    saved = json.loads(
        (
            ROOT / "docs/data-sources/bsee/analysis/survey/one_well_validation.json"
        ).read_text()
    )
    regeneration = (
        "python -m worldenergydata.bsee.analysis.directional_survey_validation "
        "--input-dir data/modules/bsee/directional_survey_validation "
        "--output docs/data-sources/bsee/analysis/survey/one_well_validation.json"
    )
    assert first["method_digests"] == saved["method_digests"], (
        "Pinned method digests differ. Regenerate the saved record:\n" + regeneration
    )
    assert first == saved


def test_survey_well_dates_come_from_the_rebuilt_borehole_row():
    """The record's well dates belong to the surveyed well (#2392).

    The retained public survey ends at the borehole's total depth and surface
    position, so the borehole row is the same well; its dates must be the ones
    the record publishes, with the borehole file named as their source.
    """
    import json

    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    source = json.loads((inputs / "source.json").read_text(encoding="utf-8"))
    wells = ROOT / "data/modules/bsee/current/wells"
    manifest = json.loads((wells / "well_data.manifest.json").read_text())
    catalog = pd.read_csv(wells / "well_data.csv", dtype=str)
    row = catalog.loc[catalog.API_WELL_NUMBER.eq(source["api12"])]
    assert len(row) == 1
    row = row.iloc[0]

    stations = pd.read_csv(inputs / "stations.csv", header=None, dtype=str)
    last = stations.iloc[-1].str.strip()
    assert float(last[3]) == float(row.BH_TOTAL_MD)
    assert float(last[8]) == float(row.WELL_BORE_TVD)
    first = stations.iloc[0].str.strip()
    assert abs(float(first[12]) - float(row.SURF_LATITUDE)) < 1e-5
    assert abs(float(first[11]) - float(row.SURF_LONGITUDE)) < 1e-5

    assert source["well_dates"] == {
        "TOTAL_DEPTH_DATE": row.TOTAL_DEPTH_DATE,
        "WELL_SPUD_DATE": row.WELL_SPUD_DATE,
    }
    dates_source = source["well_dates_source"]
    assert dates_source["url"] == manifest["source_url"]
    assert dates_source["member"] == manifest["source_member"]
    assert dates_source["retrieved_at"] == manifest["retrieved_utc"]
    assert dates_source["source_zip_sha256"] == manifest["source_zip_sha256"]


def test_tampered_public_data_rejected(tmp_path):
    import hashlib
    import json
    import shutil

    from worldenergydata.bsee.analysis.directional_survey_validation import build_record

    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    original = hashlib.sha256((inputs / "stations.csv").read_bytes()).hexdigest()
    copied = tmp_path / "input"
    shutil.copytree(inputs, copied)
    raw = copied / "stations.csv"
    before = raw.read_bytes()
    raw.write_bytes(before + b"\n")
    tampered = hashlib.sha256(raw.read_bytes()).hexdigest()
    assert tampered != original
    with pytest.raises(ValueError, match="Survey input digest mismatch"):
        build_record(copied)
    raw.write_bytes(before)
    restored = hashlib.sha256(raw.read_bytes()).hexdigest()
    assert restored == original
    (tmp_path / "probe-evidence.json").write_text(
        json.dumps({"before": original, "tampered": tampered, "restored": restored})
        + "\n"
    )
    assert (
        original == hashlib.sha256((inputs / "stations.csv").read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("kind", ["criteria", "revision", "chronology"])
def test_invalid_qualification_evidence_rejected(tmp_path, kind):
    import hashlib
    import json
    import shutil

    from worldenergydata.bsee.analysis.directional_survey_validation import build_record

    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    copied = tmp_path / "input"
    shutil.copytree(inputs, copied)
    if kind == "revision":
        path = copied / "revision.json"
        data = json.loads(path.read_text())
        data["revision"] += "-unrecorded"
        message = "Newest history row"
    else:
        path = copied / "execution.json"
        data = json.loads(path.read_text())
        if kind == "criteria":
            data["criteria_sha256"] = "0" * 64
            message = "Criteria digest mismatch"
        else:
            data["first_computation_started_at"] = data["criteria_recorded_at"]
            message = "Criteria must precede"
    before = path.read_bytes()
    before_hash = hashlib.sha256(before).hexdigest()
    path.write_text(json.dumps(data) + "\n")
    tampered = hashlib.sha256(path.read_bytes()).hexdigest()
    assert tampered != before_hash
    with pytest.raises(ValueError, match=message):
        build_record(copied)
    path.write_bytes(before)
    restored = hashlib.sha256(path.read_bytes()).hexdigest()
    assert restored == before_hash
    (tmp_path / "probe-evidence.json").write_text(
        json.dumps({"before": before_hash, "tampered": tampered, "restored": restored})
        + "\n"
    )


def test_changed_method_pin_reports_regeneration(monkeypatch):
    import re

    from worldenergydata.bsee.analysis import directional_survey_validation as module

    original = module.build_record

    def changed_method(input_dir):
        record = original(input_dir)
        record["method_digests"]["well_api12.py"] = "0" * 64
        return record

    monkeypatch.setattr(module, "build_record", changed_method)
    command = (
        "python -m worldenergydata.bsee.analysis.directional_survey_validation "
        "--input-dir data/modules/bsee/directional_survey_validation "
        "--output docs/data-sources/bsee/analysis/survey/one_well_validation.json"
    )
    with pytest.raises(AssertionError, match=re.escape(command)):
        test_public_record_reproducible_and_revision_bound()
    assert command in module.__doc__


def test_digest_inputs_keep_checkout_bytes():
    import os
    import subprocess

    method_dir = "packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/"
    files = [
        "data/modules/bsee/directional_survey_validation/stations.csv",
        "data/modules/bsee/directional_survey_validation/source.json",
        method_dir + "well_api12.py",
        method_dir + "directional_survey_validation.py",
    ]
    env = os.environ.copy()
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        env.pop(name, None)
    result = subprocess.run(
        ["git", "check-attr", "text", "eol", "--", *files],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    attributes = result.stdout.splitlines()
    for path in files[:2]:
        assert f"{path}: text: unset" in attributes
    for path in files[2:]:
        assert f"{path}: eol: lf" in attributes


@pytest.fixture
def extraction_fixture(tmp_path):
    """Artificial archive made from retained rows; no engineering qualification."""
    import hashlib
    import json
    import zipfile

    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    source = json.loads((inputs / "source.json").read_text(encoding="utf-8"))
    # Two wells by number, not by position: the held catalog is rebuilt from BSEE
    # and its row order changes (#2399). The trailing ".0" is the pinned format.
    earlier_api = "608074031400"
    catalog = tmp_path / "catalog.csv"
    catalog.write_text(
        f"API_WELL_NUMBER\n{earlier_api}.0\n{source['api12']}.0\n", encoding="utf-8"
    )
    rows = (inputs / "stations.csv").read_bytes().splitlines(keepends=True)[:2]
    incomplete = rows[0].replace(source["api12"].encode(), earlier_api.encode())
    archive = tmp_path / "survey.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr(
            source["archive_member"],
            (incomplete + incomplete + b"".join(rows)).replace(b"\n", b"\r\n"),
        )
    source.update(
        archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        held_catalog_sha256=hashlib.sha256(catalog.read_bytes()).hexdigest(),
        record_count=2,
        data_sha256=hashlib.sha256(b"".join(rows)).hexdigest(),
    )
    manifest = tmp_path / "source.json"
    manifest.write_text(json.dumps(source) + "\n", encoding="utf-8")
    output = tmp_path / "retained.csv"
    return archive, catalog, manifest, output, b"".join(rows)


def _extractor():
    import runpy

    return runpy.run_path(
        str(ROOT / "scripts/bsee/extract_directional_survey_validation.py")
    )["extract"]


def test_extraction_selects_first_complete_unique_depth_survey(extraction_fixture):
    archive, catalog, manifest, output, expected = extraction_fixture
    extract = _extractor()
    extract(archive, catalog, manifest, output)
    assert output.read_bytes() == expected
    assert b"\r" not in output.read_bytes()
    extract(archive, catalog, manifest, output)
    assert output.read_bytes() == expected


@pytest.mark.parametrize(
    "field", ["archive_sha256", "held_catalog_sha256", "data_sha256"]
)
def test_extraction_rejects_digest_mismatch(extraction_fixture, field):
    import json

    archive, catalog, manifest, output, _ = extraction_fixture
    source = json.loads(manifest.read_text(encoding="utf-8"))
    source[field] = "0" * 64
    manifest.write_text(json.dumps(source) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="digest mismatch"):
        _extractor()(archive, catalog, manifest, output)
    assert not output.exists()


def _copied_inputs(tmp_path):
    import shutil

    copied = tmp_path / "input"
    shutil.copytree(ROOT / "data/modules/bsee/directional_survey_validation", copied)
    return copied


def test_write_record_matches_saved_record(tmp_path):
    """The staged publication writes the same bytes as the saved record (#1048)."""
    output = tmp_path / "record.json"
    inputs = ROOT / "data/modules/bsee/directional_survey_validation"
    from worldenergydata.bsee.analysis.directional_survey_validation import (
        write_record,
    )

    record = write_record(inputs, output)
    saved = ROOT / "docs/data-sources/bsee/analysis/survey/one_well_validation.json"
    assert output.read_bytes() == saved.read_bytes()
    assert record == json_load(output)


def json_load(path):
    import json

    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("changed", ["stations.csv", "criteria.json"])
def test_input_changed_during_build_is_refused(tmp_path, monkeypatch, changed):
    """An input rewritten after it was read stops the build; no record is published."""
    from worldenergydata.bsee.analysis import directional_survey_validation as module
    from worldenergydata.common.input_snapshot import InputIntegrityError

    copied = _copied_inputs(tmp_path)
    output = tmp_path / "record.json"
    output.write_bytes(b"previous\n")
    original = module._compare_stations

    def rewrite_then_compare(*args):
        path = copied / changed
        path.write_bytes(path.read_bytes() + b"\n")
        return original(*args)

    monkeypatch.setattr(module, "_compare_stations", rewrite_then_compare)
    with pytest.raises(InputIntegrityError) as error:
        module.write_record(copied, output)
    assert (error.value.reason, error.value.identity) == ("changed", changed)
    assert output.read_bytes() == b"previous\n"
    (copied / changed).write_bytes((copied / changed).read_bytes()[:-1])
    with pytest.raises(InputIntegrityError, match="input changed"):
        module.build_record(copied)


def test_refused_input_leaves_previous_record(tmp_path):
    """A digest refusal happens before parsing and publishes nothing."""
    from worldenergydata.bsee.analysis import directional_survey_validation as module

    copied = _copied_inputs(tmp_path)
    (copied / "stations.csv").write_bytes(
        (copied / "stations.csv").read_bytes() + b"\n"
    )
    output = tmp_path / "record.json"
    output.write_bytes(b"previous\n")
    with pytest.raises(ValueError, match="Survey input digest mismatch"):
        module.write_record(copied, output)
    assert output.read_bytes() == b"previous\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["input", "record.json"]


def test_record_digests_are_of_the_parsed_bytes(tmp_path, monkeypatch):
    """Every recorded digest is of the frozen buffer, read once per file."""
    import hashlib
    from pathlib import Path as _Path

    from worldenergydata.bsee.analysis import directional_survey_validation as module

    copied = _copied_inputs(tmp_path)
    reads = []
    real = _Path.read_bytes

    def counting(self):
        reads.append(self.name)
        return real(self)

    monkeypatch.setattr(_Path, "read_bytes", counting)
    record = module.build_record(copied)
    monkeypatch.undo()
    names = (*module.INPUT_FILES, *module.METHOD_FILES)
    assert sorted(reads) == sorted(names)
    for name in module.INPUT_FILES:
        expected = hashlib.sha256((copied / name).read_bytes()).hexdigest()
        assert record["input_digests"][name] == expected
