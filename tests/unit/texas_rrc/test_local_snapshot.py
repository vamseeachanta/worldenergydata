"""Offline Texas RRC snapshot reader: layout, units, identifiers, freshness."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.texas_rrc.data.loaders import PDQLoader
from worldenergydata.texas_rrc.local_snapshot import (
    PDQ_VOLUME_FIELDS,
    WELLBORE_COLUMNS,
    SnapshotFormatError,
    api10_from_rrc,
    build_inventory,
    check_pdq_table,
    field_month_volumes,
    iter_pdq_rows,
    module_status,
    parse_volume,
    pdq_date_range,
    resolve_raw_root,
    rrc_api_number,
    snapshot_freshness,
    write_module_status,
)

LEASE_HEADER = (
    "OIL_GAS_CODE}DISTRICT_NO}LEASE_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}"
    "OPERATOR_NO}FIELD_NO}LEASE_OIL_PROD_VOL}LEASE_GAS_PROD_VOL}"
    "LEASE_COND_PROD_VOL}LEASE_CSGD_PROD_VOL}DISTRICT_NAME}LEASE_NAME}"
    "OPERATOR_NAME}FIELD_NAME"
)
FIELD_HEADER = (
    "DISTRICT_NO}FIELD_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}DISTRICT_NAME}"
    "FIELD_NAME}FIELD_OIL_PROD_VOL}FIELD_GAS_PROD_VOL}FIELD_COND_PROD_VOL}"
    "FIELD_CSGD_PROD_VOL"
)
WELL_HEADER = "OIL_GAS_CODE}DISTRICT_NO}LEASE_NO}WELL_NO}API_COUNTY_CODE}API_UNIQUE_NO"


def _snapshot(tmp_path: Path, extra: dict[str, str] | None = None) -> Path:
    root = tmp_path / "texas_rrc"
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    archive.parent.mkdir(parents=True)
    members = {
        "GP_DATE_RANGE_CYCLE_DATA_TABLE.dsv": (
            "OLDEST_PROD_CYCLE_YEAR_MONTH}NEWEST_PROD_CYCLE_YEAR_MONTH}"
            "NEWEST_SCHED_CYCLE_YEAR_MONTH}GAS_EXTRACT_DATE}OIL_EXTRACT_DATE\n"
            "199301}202604}202607}18-JUN-26}18-JUN-26\n\n"
        ),
        "OG_LEASE_CYCLE_DATA_TABLE.dsv": (
            LEASE_HEADER + "\n"
            "O}08}012345}2026}01}202601}111111}85280300}1000}0}5}2500}08}A}OPR}SPRABERRY\n"
            "G}08}054321}2026}01}202601}222222}85280300}0}700}40}0}08}B}OPR}SPRABERRY\n"
        ),
        "OG_FIELD_CYCLE_DATA_TABLE.dsv": (
            FIELD_HEADER + "\n"
            "08}85280300}2026}01}202601}08}SPRABERRY}1000}700}45}2500\n"
            "7C}85280300}2026}01}202601}7C}SPRABERRY}10}0}0}20\n"
            "08}85280300}2026}02}202602}08}SPRABERRY}9}9}9}9\n"
        ),
        "OG_WELL_COMPLETION_DATA_TABLE.dsv": (
            WELL_HEADER + "\n"
            "O}08}012345}   1}003}01168\n"
            "O}08}012345}   2}003}01168\n"
        ),
    }
    members.update(extra or {})
    with zipfile.ZipFile(archive, "w") as zf:
        for name, text in members.items():
            zf.writestr(name, text)
    wellbore = root / "raw/wellbore/query/OG_WELLBORE_EWA_Report.csv"
    wellbore.parent.mkdir(parents=True)
    row = ['"x"'] * len(WELLBORE_COLUMNS)
    row[2] = '"00300001"'
    row[WELLBORE_COLUMNS.index("MODIFIED_DT")] = '"01-DEC-20 03.11.10.000000 AM"'
    wellbore.write_text(",".join(row) + "\n", encoding="latin-1")
    manifests = root / "manifests"
    manifests.mkdir()
    (manifests / "production_pdq-20260630T155507Z.json").write_text(
        json.dumps(
            {
                "source_id": "production_pdq",
                "status": "downloaded",
                "retrieved_at": "2026-06-30T15:55:07Z",
                "raw_path": "/somewhere/private/PDQ_DSV.zip",
            }
        )
    )
    return root


def test_units_are_the_manuals():
    # PDQ manual pp. 26-39: oil and condensate in BBL, both gases in MCF.
    assert PDQ_VOLUME_FIELDS["LEASE_OIL_PROD_VOL"].unit == "BBL"
    assert PDQ_VOLUME_FIELDS["LEASE_COND_PROD_VOL"].unit == "BBL"
    assert PDQ_VOLUME_FIELDS["LEASE_GAS_PROD_VOL"].unit == "MCF"
    assert PDQ_VOLUME_FIELDS["LEASE_CSGD_PROD_VOL"].unit == "MCF"
    assert PDQ_VOLUME_FIELDS["LEASE_OIL_PROD_VOL"].page == 39
    assert len(WELLBORE_COLUMNS) == 59
    assert WELLBORE_COLUMNS[2] == "API_NO"


def test_api_numbers_follow_the_manual():
    assert rrc_api_number("003", "01168") == "00301168"
    assert api10_from_rrc("00301168") == "4200301168"
    for county, unique in (("03", "01168"), ("003", "1168"), ("00A", "01168")):
        with pytest.raises(SnapshotFormatError):
            rrc_api_number(county, unique)
    with pytest.raises(SnapshotFormatError):
        api10_from_rrc("4200301168")


def test_volumes_must_be_whole_numbers():
    assert parse_volume("LEASE_OIL_PROD_VOL", "1000") == 1000
    assert parse_volume("LEASE_OIL_PROD_VOL", " ") is None
    with pytest.raises(SnapshotFormatError):
        parse_volume("LEASE_OIL_PROD_VOL", "10.5")
    with pytest.raises(KeyError):
        parse_volume("LEASE_WATER_PROD_VOL", "1")


def test_loader_reads_local_snapshot_without_network(tmp_path, monkeypatch):
    root = _snapshot(tmp_path)

    def no_network(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr("urllib.request.urlopen", no_network)
    records = list(PDQLoader().iter_local_snapshot(root))
    assert [r["lease_number"] for r in records] == ["012345", "054321"]
    assert records[0]["oil_bbl"] == 1000
    assert records[0]["casinghead_gas_mcf"] == 2500
    assert records[1]["gas_well_gas_mcf"] == 700
    assert records[1]["condensate_bbl"] == 40
    assert records[0]["production_month"] == "202601"
    assert len(list(PDQLoader().iter_local_snapshot(root, limit=1))) == 1


def test_root_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("WED_TEXAS_RRC_ROOT", str(tmp_path))
    assert resolve_raw_root() == tmp_path
    assert resolve_raw_root(tmp_path / "x") == tmp_path / "x"


def test_ragged_rows_are_refused(tmp_path):
    root = _snapshot(
        tmp_path,
        {"OG_FIELD_CYCLE_DATA_TABLE.dsv": FIELD_HEADER + "\n08}85280300}2026\n"},
    )
    with pytest.raises(SnapshotFormatError, match="fields"):
        field_month_volumes(
            root / "raw/production/pdq/PDQ_DSV.zip", ["85280300"], ["202601"]
        )


def test_field_volumes_sum_all_districts_of_one_field(tmp_path):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    volumes = field_month_volumes(archive, ["85280300"], ["202601"])
    assert volumes == {
        ("85280300", "202601"): {
            "FIELD_OIL_PROD_VOL": 1010,
            "FIELD_CSGD_PROD_VOL": 2520,
            "FIELD_GAS_PROD_VOL": 700,
            "FIELD_COND_PROD_VOL": 45,
        }
    }


def test_table_check_counts_and_api(tmp_path):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    lease = check_pdq_table(archive, "OG_LEASE_CYCLE_DATA_TABLE")
    assert lease["rows"] == 2
    assert lease["volumes"]["LEASE_OIL_PROD_VOL"]["sum"] == 1000
    assert lease["volumes"]["LEASE_OIL_PROD_VOL"]["not_whole"] == 0
    wells = check_pdq_table(archive, "OG_WELL_COMPLETION_DATA_TABLE")
    assert wells["api"] == {"invalid": 0, "distinct": 1, "repeated_rows": 1}


def test_inventory_names_tables_dates_and_no_private_path(tmp_path):
    root = _snapshot(tmp_path)
    inventory = build_inventory(root)
    pdq = inventory["sources"]["production_pdq"]["pdq"]
    tables = {t["table"]: t for t in pdq["tables"]}
    assert tables["OG_LEASE_CYCLE_DATA_TABLE"]["data_rows"] == 2
    assert (
        tables["OG_LEASE_CYCLE_DATA_TABLE"]["volume_units"]["LEASE_GAS_PROD_VOL"]
        == "MCF"
    )
    assert pdq["date_range"]["NEWEST_PROD_CYCLE_YEAR_MONTH"] == "202604"
    wellbore = inventory["sources"]["wellbore_query"]["wellbore"]
    assert wellbore["rows_with_59_fields"] == 1
    assert wellbore["newest_modified_dt"] == "2020-12-01"
    assert (
        inventory["manifests"]["production_pdq"]["retrieved_at"]
        == "2026-06-30T15:55:07Z"
    )
    text = json.dumps(inventory)
    assert str(tmp_path) not in text
    assert "/somewhere/private" not in text


def test_date_range_reads_the_single_row(tmp_path):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    assert pdq_date_range(archive)["OIL_EXTRACT_DATE"] == "18-JUN-26"


@pytest.mark.parametrize(
    ("files_date", "as_of", "expected"),
    [
        ("2026-06-30T15:59:26Z", "2026-12-29", ("stale", 181)),
        ("2026-12-01T00:00:00Z", "2026-12-29", ("fresh", 28)),
        ("2026-11-24T00:00:00Z", "2026-12-29", ("fresh", 35)),
        ("2026-11-23T00:00:00Z", "2026-12-29", ("stale", 36)),
        (None, "2026-12-29", ("missing", None)),
    ],
)
def test_never_fresh_when_older_than_interval(files_date, as_of, expected):
    assert snapshot_freshness(files_date, as_of) == expected


def test_module_status_uses_file_dates_not_run_time(tmp_path):
    root = _snapshot(tmp_path)
    inventory = build_inventory(root)
    status = module_status(inventory, "2099-01-01")["manifest"]
    assert status["last_success_ts"] == "2026-06-30T15:55:07Z"
    assert status["freshness_status"] == "stale"
    assert status["record_count"] == 2
    assert status["refresh_interval_days"] == 35
    assert status["newest_production_month"] == "2026-04"
    paths = write_module_status(inventory, tmp_path / "out", "2099-01-01")
    assert json.loads(paths["metadata"].read_text())["record_count"] == 2


# --- second-reader round 2 -------------------------------------------------


def _manifest_only_root(tmp_path: Path, status: str = "downloaded") -> Path:
    root = tmp_path / "texas_rrc"
    (root / "manifests").mkdir(parents=True)
    (root / "manifests" / "production_pdq-20261228T120000Z.json").write_text(
        json.dumps(
            {
                "source_id": "production_pdq",
                "status": status,
                "retrieved_at": "2026-12-28T12:00:00Z",
                "error": None if status == "downloaded" else "HTTP 500",
            }
        )
    )
    return root


def test_a_manifest_without_the_archive_is_not_success(tmp_path):
    """Point 1: a downloaded manifest alone must not read as fresh."""
    status = module_status(build_inventory(_manifest_only_root(tmp_path)), "2026-12-29")
    manifest = status["manifest"]
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["age_days"] is None
    assert manifest["production_archive_present"] is False


def test_an_error_manifest_is_not_fresh_even_with_the_archive(tmp_path):
    """Point 1: a failed retrieval beside an old archive is not success."""
    root = _snapshot(tmp_path)
    (root / "manifests" / "production_pdq-20260630T155507Z.json").unlink()
    (root / "manifests" / "production_pdq-20261228T120000Z.json").write_text(
        json.dumps(
            {
                "source_id": "production_pdq",
                "status": "error",
                "retrieved_at": "2026-12-28T12:00:00Z",
                "error": "HTTP 500",
            }
        )
    )
    manifest = module_status(build_inventory(root), "2026-12-29")["manifest"]
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["last_success_ts"] is None


def test_scorecard_does_not_call_a_missing_archive_fresh(tmp_path):
    """Point 1: the scorecard reads the written manifest; it must not be fresh."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "audit"))
    from data_freshness_scorecard import _freshness_status

    out = tmp_path / "out"
    paths = write_module_status(
        build_inventory(_manifest_only_root(tmp_path)), out, "2026-12-29"
    )
    manifest = json.loads(paths["manifest"].read_text())
    assert _freshness_status("available", 1, {}, manifest, "2026-12-29") != "fresh"


def test_a_snapshot_retrieved_after_the_report_day_is_unavailable(tmp_path):
    """Point 3: June files cannot describe 31 March."""
    assert snapshot_freshness("2026-06-30T15:55:07Z", "2026-03-31") == (
        "unavailable",
        -92,
    )
    manifest = module_status(build_inventory(_snapshot(tmp_path)), "2026-03-31")[
        "manifest"
    ]
    assert manifest["freshness_status"] == "unavailable"
    assert manifest["status"] == "error"
    # The same day as the retrieval is still fresh (age 0).
    assert snapshot_freshness("2026-06-30T15:55:07Z", "2026-06-30T15:55:07Z") == (
        "fresh",
        0,
    )


@pytest.mark.parametrize("ending", ["\n\n", "\r\n\r\n", "\n\n\n"])
def test_blank_lines_are_not_production_records(tmp_path, ending):
    """Point 4: inventory and loader count the same rows."""
    body = (
        LEASE_HEADER
        + "\n"
        + (
            "O}08}012345}2026}01}202601}111111}85280300}1000}0}5}2500}08}A}OPR}SPRABERRY"
        )
    )
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": body + ending})
    inventory = build_inventory(root)
    tables = {
        t["table"]: t for t in inventory["sources"]["production_pdq"]["pdq"]["tables"]
    }
    assert tables["OG_LEASE_CYCLE_DATA_TABLE"]["data_rows"] == 1
    assert tables["GP_DATE_RANGE_CYCLE_DATA_TABLE"]["data_rows"] == 1
    assert len(list(PDQLoader().iter_local_snapshot(root))) == 1
    assert module_status(inventory, "2026-07-01")["manifest"]["record_count"] == 1


def test_header_only_table_counts_zero(tmp_path):
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER})
    tables = {
        t["table"]: t
        for t in build_inventory(root)["sources"]["production_pdq"]["pdq"]["tables"]
    }
    assert tables["OG_LEASE_CYCLE_DATA_TABLE"]["data_rows"] == 0


def test_stray_files_are_not_opened(tmp_path):
    """Point 5: .DS_Store sorts before PDQ_DSV.zip and must be ignored."""
    root = _snapshot(tmp_path)
    (root / "raw/production/pdq/.DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    (root / "raw/wellbore/query/.DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    (root / "raw/wellbore/query/A_notes.csv").write_text("a,b\n")
    inventory = build_inventory(root)
    pdq = inventory["sources"]["production_pdq"]
    assert pdq["file_count"] == 2
    assert pdq["pdq"]["date_range"]["NEWEST_PROD_CYCLE_YEAR_MONTH"] == "202604"
    assert (
        inventory["sources"]["wellbore_query"]["wellbore"]["rows_with_59_fields"] == 1
    )


def test_blank_field_volume_is_unknown_not_zero(tmp_path):
    """Point 2: one blank district volume makes the field sum unknown."""
    root = _snapshot(
        tmp_path,
        {
            "OG_FIELD_CYCLE_DATA_TABLE.dsv": (
                FIELD_HEADER + "\n"
                "08}85280300}2026}01}202601}08}SPRABERRY}}700}45}2500\n"
                "7C}85280300}2026}01}202601}7C}SPRABERRY}10}0}0}20\n"
            )
        },
    )
    volumes = field_month_volumes(
        root / "raw/production/pdq/PDQ_DSV.zip", ["85280300"], ["202601"]
    )
    assert volumes[("85280300", "202601")]["FIELD_OIL_PROD_VOL"] is None
    assert volumes[("85280300", "202601")]["FIELD_CSGD_PROD_VOL"] == 2520


def test_api_42_cites_the_well_records_page():
    """Point 7: 42 is the well-records page's, not the wellbore manual's."""
    import worldenergydata.texas_rrc.local_snapshot as snapshot

    assert "oil-and-gas-well-records-online" in snapshot.__doc__
    assert "well-records page" in api10_from_rrc.__doc__


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        1,
        np.int32(1),
        1.0,
        float("nan"),
        np.timedelta64(1, "D"),
        datetime(2026, 1, 1),
        timedelta(days=1),
        1 + 0j,
        np.ma.masked,
        b"1",
    ],
)
def test_parse_volume_refuses_non_text(value):
    with pytest.raises(TypeError):
        parse_volume("LEASE_OIL_PROD_VOL", value)


@pytest.mark.parametrize("text", ["NaN", "1e3", "1,000", "--1", "0x10", "1 000"])
def test_parse_volume_refuses_malformed_text(text):
    with pytest.raises(SnapshotFormatError):
        parse_volume("LEASE_OIL_PROD_VOL", text)


def test_freshness_accepts_numpy_integer_interval():
    assert snapshot_freshness("2026-11-24", "2026-12-29", np.int32(35)) == ("fresh", 35)


@pytest.mark.parametrize(
    "interval",
    [True, np.bool_(True), np.timedelta64(35, "D"), 35.0, float("nan"), None, 35 + 0j],
)
def test_freshness_refuses_non_integer_interval(interval):
    with pytest.raises(TypeError):
        snapshot_freshness("2026-11-24", "2026-12-29", interval)


@pytest.mark.parametrize(
    ("files_date", "as_of", "error"),
    [
        ("2026-11-24", None, TypeError),
        ("2026-11-24", datetime(2026, 12, 29), TypeError),
        ("2026-11-24", np.datetime64("2026-12-29"), TypeError),
        (datetime(2026, 11, 24), "2026-12-29", TypeError),
        (float("nan"), "2026-12-29", TypeError),
        ("2026-11-24", "29/12/2026", ValueError),
        ("not a date", "2026-12-29", ValueError),
        ("2026-11-24", "NaN", ValueError),
    ],
)
def test_freshness_refuses_bad_dates(files_date, as_of, error):
    with pytest.raises(error):
        snapshot_freshness(files_date, as_of)


def test_freshness_refuses_negative_interval():
    with pytest.raises(ValueError):
        snapshot_freshness("2026-11-24", "2026-12-29", -1)


@pytest.mark.parametrize(
    ("fields", "months", "error"),
    [
        (["85280300"], ["202613"], ValueError),
        (["85280300"], ["202600"], ValueError),
        (["85280300"], [202601], TypeError),
        (["85280300"], [np.int32(202601)], TypeError),
        ([85280300], ["202601"], TypeError),
        ([True], ["202601"], TypeError),
        (["8528030"], ["202601"], ValueError),
        ("85280300", ["202601"], TypeError),
    ],
)
def test_field_volumes_refuse_bad_keys(tmp_path, fields, months, error):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(error):
        field_month_volumes(archive, fields, months)


def test_cli_reports_missing_and_unavailable_snapshots(tmp_path):
    """Points 1 and 3 as the snapshot-status command prints them."""
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.texas_rrc import app

    runner = CliRunner()
    missing = runner.invoke(
        app,
        [
            "snapshot-status",
            "--root",
            str(_manifest_only_root(tmp_path / "a")),
            "--as-of",
            "2026-12-29",
        ],
    )
    assert missing.exit_code == 0, missing.output
    assert "missing" in missing.output
    assert "missing (no downloaded" in " ".join(missing.output.split())
    future = runner.invoke(
        app,
        [
            "snapshot-status",
            "--root",
            str(_snapshot(tmp_path / "b")),
            "--as-of",
            "2026-03-31",
        ],
    )
    assert future.exit_code == 0, future.output
    assert "unavailable" in future.output
    assert "-92 days old" not in future.output


# --- second-reader round 3 -------------------------------------------------


@pytest.mark.parametrize(
    ("files_date", "as_of", "expected"),
    [
        # Retrieved during the report day: in time, age 0 (point 1).
        ("2026-06-30T15:55:07Z", "2026-06-30", ("fresh", 0)),
        ("2026-06-30T00:00:00Z", "2026-06-30", ("fresh", 0)),
        ("2026-06-30T23:59:59Z", "2026-06-30", ("fresh", 0)),
        # 00:00 UTC of the next day is after the report day.
        ("2026-07-01T00:00:00Z", "2026-06-30", ("unavailable", -1)),
        # A report time, not a date, is exact.
        ("2026-06-30T15:55:07Z", "2026-06-30T15:00:00Z", ("unavailable", -1)),
        ("2026-06-30T15:55:07Z", "2026-06-30T16:00:00Z", ("fresh", 0)),
        # The committed age stays 181 (whole days to 00:00 UTC of 29 Dec).
        ("2026-06-30T15:55:07Z", "2026-12-29", ("stale", 181)),
    ],
)
def test_a_snapshot_checked_on_its_download_day_is_in_time(files_date, as_of, expected):
    assert snapshot_freshness(files_date, as_of) == expected


@pytest.mark.parametrize("as_of", ["", "   "])
def test_freshness_refuses_empty_report_day(as_of):
    with pytest.raises(ValueError):
        snapshot_freshness("2026-11-24", as_of)


def test_same_day_module_status_is_success(tmp_path):
    manifest = module_status(build_inventory(_snapshot(tmp_path)), "2026-06-30")[
        "manifest"
    ]
    assert manifest["status"] == "success"
    assert manifest["freshness_status"] == "fresh"
    assert manifest["age_days"] == 0


def test_evening_run_west_of_greenwich_uses_the_utc_day(tmp_path, monkeypatch):
    """Point 1: 22:54 on 29 Dec in Chicago is 04:54Z on 30 Dec."""
    import time

    from typer.testing import CliRunner

    import worldenergydata.cli.commands.texas_rrc as cli

    real = datetime
    instant = real(2026, 12, 30, 4, 54, 4, tzinfo=__import__("datetime").timezone.utc)

    class FrozenDatetime(real):
        @classmethod
        def now(cls, tz=None):
            return (
                instant.astimezone(tz)
                if tz
                else instant.astimezone().replace(tzinfo=None)
            )

    monkeypatch.setenv("TZ", "America/Chicago")
    time.tzset()
    try:
        monkeypatch.setattr(cli, "datetime", FrozenDatetime)
        assert cli._today() == "2026-12-30"
        root = _snapshot(tmp_path)
        (root / "manifests" / "production_pdq-20261230T045404Z.json").write_text(
            json.dumps(
                {
                    "source_id": "production_pdq",
                    "status": "downloaded",
                    "retrieved_at": "2026-12-30T04:54:04Z",
                }
            )
        )
        out = tmp_path / "out"
        result = CliRunner().invoke(
            cli.app, ["snapshot-status", "--root", str(root), "--output", str(out)]
        )
        assert result.exit_code == 0, result.output
        assert "unavailable" not in result.output
        manifest = json.loads((out / "manifest.json").read_text())
        assert manifest["status"] == "success"
        assert manifest["freshness_status"] == "fresh"
        assert manifest["age_days"] == 0
    finally:
        monkeypatch.undo()
        time.tzset()


def _replace_archive(root: Path, members: dict[str, str]) -> None:
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    archive.unlink()
    with zipfile.ZipFile(archive, "w") as zf:
        for name, text in members.items():
            zf.writestr(name, text)


def test_a_dump_without_the_lease_table_is_not_success(tmp_path):
    """Point 2: only the date-range table is not a production snapshot."""
    root = _snapshot(tmp_path)
    _replace_archive(
        root,
        {
            "GP_DATE_RANGE_CYCLE_DATA_TABLE.dsv": (
                "OLDEST_PROD_CYCLE_YEAR_MONTH}NEWEST_PROD_CYCLE_YEAR_MONTH}"
                "NEWEST_SCHED_CYCLE_YEAR_MONTH}GAS_EXTRACT_DATE}OIL_EXTRACT_DATE\n"
                "199301}202604}202607}18-JUN-26}18-JUN-26\n"
            )
        },
    )
    for count_rows in (True, False):
        manifest = module_status(build_inventory(root, count_rows), "2026-07-01")[
            "manifest"
        ]
        assert manifest["status"] == "error"
        assert manifest["freshness_status"] == "missing"
        assert manifest["record_count"] is None
        assert "not in PDQ_DSV.zip" in manifest["production_table_problem"]


def test_a_header_only_lease_table_is_not_success(tmp_path):
    """Point 2: zero counted lease rows is not a production snapshot."""
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n"})
    manifest = module_status(build_inventory(root), "2026-07-01")["manifest"]
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["record_count"] == 0
    assert "no data rows" in manifest["production_table_problem"]


def test_a_full_dump_has_no_table_problem(tmp_path):
    manifest = module_status(build_inventory(_snapshot(tmp_path)), "2026-07-01")[
        "manifest"
    ]
    assert manifest["status"] == "success"
    assert manifest["production_table_problem"] is None


def test_uncounted_inventory_is_not_written(tmp_path):
    """Point 2: writing would replace the published count with null."""
    inventory = build_inventory(_snapshot(tmp_path), count_rows=False)
    with pytest.raises(ValueError):
        write_module_status(inventory, tmp_path / "out", "2026-07-01")
    assert not (tmp_path / "out" / "manifest.json").exists()


def test_cli_refuses_output_without_counted_rows(tmp_path):
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.texas_rrc import app

    out = tmp_path / "out"
    out.mkdir()
    (out / "_metadata.json").write_text('{"record_count": 78399639}\n')
    result = CliRunner().invoke(
        app,
        [
            "snapshot-status",
            "--root",
            str(_snapshot(tmp_path)),
            "--no-count-rows",
            "--output",
            str(out),
        ],
    )
    assert result.exit_code == 2
    assert json.loads((out / "_metadata.json").read_text())["record_count"] == 78399639


@pytest.mark.parametrize(
    "contents", ["", LEASE_HEADER + "\n", LEASE_HEADER + "\r\n\n\r\n"]
)
def test_quick_status_requires_a_lease_row(tmp_path, contents):
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.texas_rrc import app

    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": contents})
    result = CliRunner().invoke(
        app,
        [
            "snapshot-status",
            "--root",
            str(root),
            "--no-count-rows",
            "--as-of",
            "2026-07-01",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "missing" in result.output
    assert "OG_LEASE_CYCLE_DATA_TABLE" in result.output


def test_quick_status_probes_past_blank_lines_without_counting(tmp_path, monkeypatch):
    import worldenergydata.texas_rrc.local_snapshot as snapshot

    def no_count(stream):
        pytest.fail("quick status counted the entire table")

    monkeypatch.setattr(snapshot, "_count_data_rows", no_count)
    lease = (
        LEASE_HEADER
        + "\n\r\n\nO}08}012345}2026}01}202601}111111}85280300}1000}0}5}2500}08}A}OPR}SPRABERRY"
    )
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    inventory = build_inventory(root, count_rows=False)
    manifest = module_status(inventory, "2026-07-01")["manifest"]
    assert manifest["freshness_status"] == "fresh"
    assert manifest["record_count"] is None
    # An older quick inventory without evidence of a row cannot prove freshness.
    tables = inventory["sources"]["production_pdq"]["pdq"]["tables"]
    lease_table = next(t for t in tables if t["table"] == "OG_LEASE_CYCLE_DATA_TABLE")
    lease_table.pop("has_data_rows", None)
    assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "error"


@pytest.mark.parametrize("missing", PDQLoader.DSV_LEASE_FIELD_MAPPING)
def test_status_requires_the_loader_columns(tmp_path, missing):
    from scripts.audit.data_freshness_scorecard import _freshness_status

    header = LEASE_HEADER.split("}")
    row = "O}08}012345}2026}01}202601}111111}85280300}1000}0}5}2500}08}A}OPR}SPRABERRY".split(
        "}"
    )
    row.pop(header.index(missing))
    header.remove(missing)
    lease = "}".join(header) + "\n" + "}".join(row)
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    with pytest.raises(SnapshotFormatError, match=missing):
        next(PDQLoader().iter_local_snapshot(root))
    day = "2026-07-01"
    paths = write_module_status(build_inventory(root), tmp_path / "out", day)
    written = json.loads(paths["manifest"].read_text())
    quick = module_status(build_inventory(root, False), day)["manifest"]
    for manifest in (written, quick):
        assert manifest["status"] == "error"
        assert manifest["freshness_status"] == "missing"
        assert missing in manifest["production_table_problem"]
        assert _freshness_status("available", 1, {}, manifest, day) != "fresh"


@pytest.mark.parametrize("same_size", [True, False])
def test_restored_archive_uses_its_own_download_date(tmp_path, same_size):
    root = _snapshot(tmp_path)
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    june = archive.read_bytes()
    # Change the ZIP comment while keeping the file valid, including at equal size.
    with zipfile.ZipFile(archive, "a") as dump:
        dump.comment = b"December"
    december = archive.read_bytes()
    if same_size:
        with zipfile.ZipFile(archive, "a") as dump:
            dump.comment = b"June    "
        june = archive.read_bytes()
    archive.write_bytes(june)
    for stamp, day, data in (
        ("20260630T155507Z", "2026-06-30T15:55:07Z", june),
        ("20261228T120000Z", "2026-12-28T12:00:00Z", december),
    ):
        (root / "manifests" / f"production_pdq-{stamp}.json").write_text(
            json.dumps(
                dict(
                    source_id="production_pdq",
                    status="downloaded",
                    retrieved_at=day,
                    byte_size=len(data),
                    checksum_sha256=hashlib.sha256(data).hexdigest(),
                )
            )
        )
    for count_rows in (False, True):
        inventory = build_inventory(root, count_rows)
        status = module_status(inventory, "2026-12-29")["manifest"]
        assert status["freshness_status"] == "stale"
        assert status["age_days"] == 181
        assert status["last_success_ts"] == "2026-06-30T15:55:07Z"
        assert inventory["manifests"]["production_pdq"]["byte_size"] == len(june)


@pytest.mark.parametrize(
    "bad",
    [
        "size",
        "checksum",
        "size_only",
        "checksum_only",
        "float_size",
        "nan",
        "bool",
        "malformed",
    ],
)
def test_archive_mismatch_cannot_fall_back_to_an_unverified_date(tmp_path, bad):
    root = _snapshot(tmp_path)
    data = (root / "raw/production/pdq/PDQ_DSV.zip").read_bytes()
    record = dict(
        source_id="production_pdq",
        status="downloaded",
        retrieved_at="2026-07-01T00:00:00Z",
    )
    if bad != "checksum_only":
        record["byte_size"] = {
            "size": len(data) + 1,
            "size_only": len(data) + 1,
            "float_size": float(len(data)),
            "nan": float("nan"),
            "bool": True,
        }.get(bad, len(data))
    if bad != "size_only":
        record["checksum_sha256"] = {
            "checksum": "0" * 64,
            "checksum_only": "0" * 64,
            "malformed": True,
        }.get(bad, hashlib.sha256(data).hexdigest())
    (root / "manifests" / "production_pdq-20260701T000000Z.json").write_text(
        json.dumps(record)
    )
    status = module_status(build_inventory(root), "2026-07-01")
    manifest = status["manifest"]
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["raw_files_date"] is None
    assert manifest["last_success_ts"] is None
    assert status["metadata"]["last_refresh"] is None


@pytest.mark.parametrize(
    "flag",
    [
        1,
        np.int32(1),
        np.bool_(True),
        None,
        np.ma.masked,
        float("nan"),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        datetime(2026, 1, 1),
        timedelta(days=1),
        1j,
        "false",
    ],
)
def test_inventory_needs_an_explicit_boolean_flag(tmp_path, flag):
    root = _snapshot(tmp_path)
    with pytest.raises(TypeError):
        build_inventory(root, count_rows=flag)
    with pytest.raises(TypeError, match="must be bools"):
        build_inventory(root, check_tables=flag)


@pytest.mark.parametrize("bad_date", [None, "", True, float("nan"), "not a date"])
def test_unusable_download_date_cannot_borrow_file_mtime(tmp_path, bad_date):
    root = _snapshot(tmp_path)
    path = next((root / "manifests").glob("*.json"))
    record = json.loads(path.read_text())
    record["retrieved_at"] = bad_date
    path.write_text(json.dumps(record))
    manifest = module_status(build_inventory(root), "2026-07-01")["manifest"]
    assert manifest["freshness_status"] == "missing"
    assert manifest["last_success_ts"] is None


def test_only_positive_integer_counts_prove_a_lease_row(tmp_path):
    inventory = build_inventory(_snapshot(tmp_path))
    tables = inventory["sources"]["production_pdq"]["pdq"]["tables"]
    lease = next(t for t in tables if t["table"] == "OG_LEASE_CYCLE_DATA_TABLE")
    lease["data_rows"] = np.int32(2)
    assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "success"
    for invalid in (
        True,
        np.bool_(True),
        float("nan"),
        None,
        np.ma.masked,
        -1,
        np.timedelta64(1, "D"),
        np.datetime64("2026-07-01"),
        1j,
        "2",
    ):
        lease["data_rows"] = invalid
        assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "error"


@pytest.mark.parametrize("count_rows", [True, False])
def test_a_ragged_line_is_not_a_lease_record(tmp_path, count_rows):
    lease = LEASE_HEADER + "\n\r\nO}08}012345\n"
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    manifest = module_status(build_inventory(root, count_rows), "2026-07-01")[
        "manifest"
    ]
    assert manifest["status"] == "error"
    assert "fields" in manifest["production_table_problem"]


# Round 4. Point 1: an unusable lease table must not pass freshness.
GOOD_LEASE_ROW = (
    "O}08}012345}2026}01}202601}111111}85280300}1000}0}5}2500}08}A}OPR}SPRABERRY\n"
)


def _cli_status(root: Path, out: Path, *extra: str):
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.texas_rrc import app

    result = CliRunner().invoke(
        app,
        [
            "snapshot-status",
            "--root",
            str(root),
            "--as-of",
            "2026-07-01",
            "--output",
            str(out),
            *extra,
        ],
    )
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    return result, manifest


@pytest.mark.parametrize("bad", ["NaN", "nan", "1.5", "1e3", "x"])
@pytest.mark.parametrize("count_rows", [True, False])
def test_a_first_record_with_a_malformed_volume_is_not_fresh(tmp_path, bad, count_rows):
    row = GOOD_LEASE_ROW.replace("}1000}", f"}}{bad}}}")
    root = _snapshot(
        tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n" + row}
    )
    with pytest.raises(SnapshotFormatError):
        next(PDQLoader().iter_local_snapshot(root))
    manifest = module_status(build_inventory(root, count_rows), "2026-07-01")[
        "manifest"
    ]
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert "LEASE_OIL_PROD_VOL" in manifest["production_table_problem"]


def test_check_tables_failure_reaches_the_written_status(tmp_path):
    """The reviewer's repro: one NaN lease row, --check-tables --output."""
    row = GOOD_LEASE_ROW.replace("}1000}", "}NaN}")
    root = _snapshot(
        tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n" + row}
    )
    result, manifest = _cli_status(root, tmp_path / "out", "--check-tables")
    assert result.exit_code == 0, result.output
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["production_table_problem"]


def test_a_malformed_later_volume_fails_default_output(tmp_path):
    lease = (
        LEASE_HEADER + "\n" + GOOD_LEASE_ROW + GOOD_LEASE_ROW.replace("}1000}", "}NaN}")
    )
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    _matching_manifest(root)
    result, manifest = _cli_status(root, tmp_path / "out")
    assert result.exit_code == 0, result.output
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert (
        "malformed volumes in LEASE_OIL_PROD_VOL"
        in manifest["production_table_problem"]
    )


def test_a_ragged_later_line_fails_counting(tmp_path):
    """The reviewer's second repro: a valid row, then ``G}08}054321``."""
    lease = LEASE_HEADER + "\n" + GOOD_LEASE_ROW + "G}08}054321\n"
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    manifest = module_status(build_inventory(root), "2026-07-01")["manifest"]
    assert manifest["status"] == "error"
    assert "line 3: 3 fields, header has 16" in manifest["production_table_problem"]
    assert manifest["record_count"] is None
    result, written = _cli_status(root, tmp_path / "out", "--check-tables")
    assert result.exit_code == 0, result.output
    assert written["status"] == "error"


def test_default_count_includes_the_lease_check(tmp_path):
    inventory = build_inventory(_snapshot(tmp_path))
    (check,) = inventory["checks"]
    assert check["table"] == "OG_LEASE_CYCLE_DATA_TABLE"
    assert check["rows"] == 2
    assert check["volumes"]["LEASE_OIL_PROD_VOL"]["sum"] == 1000
    check["volumes"].pop("LEASE_OIL_PROD_VOL")
    assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "error"
    inventory.pop("checks")
    assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "error"


# Point 2: a blank or malformed volume makes the table's total unknown.
@pytest.mark.parametrize(
    "rows, expected",
    [
        ([""], None),
        (["", "500"], None),
        (["NaN", "500"], None),
        (["500", "-20"], 480),
    ],
)
def test_table_sum_is_unknown_when_a_volume_is_missing(tmp_path, rows, expected):
    lease = (
        LEASE_HEADER
        + "\n"
        + "".join(GOOD_LEASE_ROW.replace("}1000}", f"}}{value}}}") for value in rows)
    )
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    result = check_pdq_table(
        root / "raw/production/pdq/PDQ_DSV.zip", "OG_LEASE_CYCLE_DATA_TABLE"
    )
    assert result["volumes"]["LEASE_OIL_PROD_VOL"]["sum"] == expected
    assert result["volumes"]["LEASE_GAS_PROD_VOL"]["sum"] == 0


# Point 3: an archive without usable date-range metadata gives an error status.
def _matching_manifest(root: Path) -> None:
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    data = archive.read_bytes()
    (root / "manifests/production_pdq-20260630T155507Z.json").write_text(
        json.dumps(
            {
                "source_id": "production_pdq",
                "status": "downloaded",
                "retrieved_at": "2026-06-30T15:55:07Z",
                "byte_size": len(data),
                "checksum_sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    )


@pytest.mark.parametrize(
    "members, problem",
    [
        ({}, "not in PDQ_DSV.zip"),
        (
            {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n" + GOOD_LEASE_ROW},
            "no table GP_DATE_RANGE_CYCLE_DATA_TABLE",
        ),
        (
            {
                "OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n" + GOOD_LEASE_ROW,
                "GP_DATE_RANGE_CYCLE_DATA_TABLE.dsv": "",
            },
            "empty date-range table",
        ),
    ],
)
def test_an_archive_without_date_range_reports_an_error(tmp_path, members, problem):
    root = _snapshot(tmp_path)
    _replace_archive(root, members)
    _matching_manifest(root)
    result, manifest = _cli_status(root, tmp_path / "out", "--check-tables")
    assert result.exit_code == 0, result.output
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert problem in manifest["production_table_problem"]
    assert manifest["newest_production_month"] is None


@pytest.mark.parametrize(
    "field, value",
    [
        ("OIL_GAS_CODE", ""),
        ("OIL_GAS_CODE", "X"),
        ("DISTRICT_NO", "  "),
        ("DISTRICT_NO", "7C"),
        ("DISTRICT_NO", "00"),
        ("DISTRICT_NO", "12"),
        ("DISTRICT_NO", "15"),
        ("LEASE_NO", ""),
        ("LEASE_NO", "NaN"),
        ("LEASE_NO", "1234567"),
        ("CYCLE_YEAR_MONTH", "  "),
        ("CYCLE_YEAR_MONTH", "202600"),
        ("CYCLE_YEAR_MONTH", "202613"),
        ("CYCLE_YEAR_MONTH", "000001"),
        ("CYCLE_YEAR", "2025"),
        ("CYCLE_MONTH", "02"),
    ],
)
def test_bad_lease_keys_fail_loader_and_status(tmp_path, field, value):
    cells = GOOD_LEASE_ROW.split("}")
    cells[LEASE_HEADER.split("}").index(field)] = value
    lease = LEASE_HEADER + "\n" + GOOD_LEASE_ROW + "}".join(cells)
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    _matching_manifest(root)
    manifest = module_status(build_inventory(root), "2026-07-01")["manifest"]
    assert manifest["status"] == "error"
    assert field in manifest["production_table_problem"]
    with pytest.raises(SnapshotFormatError, match=field):
        list(PDQLoader().iter_local_snapshot(root))


def test_empty_lease_record_fails_even_with_checks(tmp_path):
    lease = LEASE_HEADER + "\n" + "}" * 15 + "\n"
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    _matching_manifest(root)
    result, manifest = _cli_status(root, tmp_path / "out", "--check-tables")
    assert result.exit_code == 0, result.output
    assert manifest["freshness_status"] == "missing"
    assert manifest["production_table_problem"]
    assert (
        module_status(build_inventory(root, False), "2026-07-01")["manifest"]["status"]
        == "error"
    )
    with pytest.raises(SnapshotFormatError):
        next(PDQLoader().iter_local_snapshot(root))


def test_all_nullable_volumes_may_be_blank(tmp_path):
    lease = LEASE_HEADER + "\n" + GOOD_LEASE_ROW.replace("}1000}0}5}2500}", "}}}}}")
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    inventory = build_inventory(root)
    assert module_status(inventory, "2026-07-01")["manifest"]["status"] == "success"
    assert next(PDQLoader().iter_local_snapshot(root))["oil_bbl"] is None
    assert all(v["sum"] is None for v in inventory["checks"][0]["volumes"].values())


@pytest.mark.parametrize(
    "column",
    [
        "OLDEST_PROD_CYCLE_YEAR_MONTH",
        "NEWEST_PROD_CYCLE_YEAR_MONTH",
        "NEWEST_SCHED_CYCLE_YEAR_MONTH",
    ],
)
@pytest.mark.parametrize("value", [None, "", "202613", "202600", "000001", "NaN"])
def test_invalid_range_month_cannot_publish_fresh(tmp_path, column, value):
    row = dict(
        OLDEST_PROD_CYCLE_YEAR_MONTH="199301",
        NEWEST_PROD_CYCLE_YEAR_MONTH="202604",
        NEWEST_SCHED_CYCLE_YEAR_MONTH="202607",
        GAS_EXTRACT_DATE="",
        OIL_EXTRACT_DATE="",
    )
    if value is None:
        row.pop(column)
    else:
        row[column] = value
    contents = "}".join(row) + "\n" + "}".join(row.values()) + "\n"
    root = _snapshot(tmp_path, {"GP_DATE_RANGE_CYCLE_DATA_TABLE.dsv": contents})
    _matching_manifest(root)
    inventory = build_inventory(root, check_tables=True)
    paths = write_module_status(inventory, tmp_path / "out", "2026-07-01")
    manifest = json.loads(paths["manifest"].read_text())
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert column in manifest["production_table_problem"]
    assert manifest["newest_production_month"] is None
    with pytest.raises(SnapshotFormatError, match=column):
        pdq_date_range(root / "raw/production/pdq/PDQ_DSV.zip")


@pytest.mark.parametrize("options", [(), ("--check-tables",)])
@pytest.mark.parametrize("damage", ["zero", "truncated", "crc"])
def test_corrupt_zip_overwrites_previous_success(tmp_path, options, damage):
    root = _snapshot(tmp_path)
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    data = archive.read_bytes()
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.json").write_text('{"status": "success"}')
    if damage == "crc":
        data = data.replace(b"}1000}", b"}1001}", 1)
    else:
        data = data[:-22] if damage == "truncated" else b""
    archive.write_bytes(data)
    _matching_manifest(root)
    result, manifest = _cli_status(root, out, *options)
    assert result.exit_code == 0, result.exception
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["raw_files_date"] is None
    assert "PDQ_DSV.zip" in manifest["production_table_problem"]
    if damage == "crc":
        assert "CRC" in manifest["production_table_problem"]


@pytest.mark.parametrize(
    "name,header",
    [
        ("OG_LEASE_CYCLE_DATA_TABLE", LEASE_HEADER),
        ("OG_FIELD_CYCLE_DATA_TABLE", FIELD_HEADER),
    ],
)
def test_header_only_volumes_have_no_sum(tmp_path, name, header):
    root = _snapshot(tmp_path, {name + ".dsv": header + "\n"})
    out = tmp_path / "out"
    result, _ = _cli_status(root, out, "--check-tables")
    assert result.exit_code == 0, result.output
    checks = json.loads((out / "raw_inventory.json").read_text())["checks"]
    check = next(c for c in checks if c["table"] == name)
    assert check["rows"] == 0
    assert len(check["volumes"]) == 4
    assert all(v["sum"] is None for v in check["volumes"].values())


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        1j,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        timedelta(days=1),
        datetime(2026, 1, 1),
        "bad",
        -1,
    ],
)
def test_invalid_loader_limits_are_refused(tmp_path, bad):
    root = _snapshot(tmp_path)
    with pytest.raises((TypeError, ValueError), match="limit"):
        list(PDQLoader().iter_local_snapshot(root, limit=bad))


def test_loader_limit_does_not_read_the_next_row(tmp_path):
    lease = LEASE_HEADER + "\n" + GOOD_LEASE_ROW + "G}08\n"
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    assert len(list(PDQLoader().iter_local_snapshot(root, limit=np.int32(1)))) == 1
    assert not list(PDQLoader().iter_local_snapshot(root, limit=0))


@pytest.mark.parametrize(
    "records", ["202603}202602}202604\n", "199301}202601}202604\n" * 2]
)
def test_ambiguous_or_reversed_production_range_is_refused(tmp_path, records):
    header = (
        "OLDEST_PROD_CYCLE_YEAR_MONTH}NEWEST_PROD_CYCLE_YEAR_MONTH}"
        "NEWEST_SCHED_CYCLE_YEAR_MONTH\n"
    )
    root = _snapshot(tmp_path, {"GP_DATE_RANGE_CYCLE_DATA_TABLE.dsv": header + records})
    with pytest.raises(SnapshotFormatError):
        pdq_date_range(root / "raw/production/pdq/PDQ_DSV.zip")


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        np.bool_(True),
        np.int32(202604),
        np.ma.masked,
        float("nan"),
        datetime(2026, 4, 1),
        timedelta(days=1),
        np.datetime64("2026-04-01"),
        np.timedelta64(1, "D"),
        1j,
        "",
        "202613",
    ],
)
def test_cached_inventory_cannot_bypass_month_checks(tmp_path, value):
    inventory = build_inventory(_snapshot(tmp_path))
    date_range = inventory["sources"]["production_pdq"]["pdq"]["date_range"]
    date_range["NEWEST_PROD_CYCLE_YEAR_MONTH"] = value
    manifest = module_status(inventory, "2026-07-01")["manifest"]
    assert manifest["freshness_status"] == "missing"
    assert manifest["newest_production_month"] is None
    assert "NEWEST_PROD_CYCLE_YEAR_MONTH" in manifest["production_table_problem"]


def test_internal_district_07_is_oil_only(tmp_path):
    oil = GOOD_LEASE_ROW.replace("O}08}", "O}07}")
    gas = GOOD_LEASE_ROW.replace("O}08}", "G}07}")
    lease = LEASE_HEADER + "\n" + oil + gas
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    records = PDQLoader().iter_local_snapshot(root)
    assert next(records)["district_no"] == "07"
    with pytest.raises(SnapshotFormatError, match="DISTRICT_NO"):
        next(records)
    assert (
        module_status(build_inventory(root), "2026-07-01")["manifest"]["status"]
        == "error"
    )


# --- second-reader round 6 -------------------------------------------------
# Finding 1. PDQ manual PDF pp. 11-12: CYCLE_YEAR_MONTH is nullable;
# CYCLE_YEAR and CYCLE_MONTH are required and give the month.
def test_a_blank_combined_month_keeps_the_field_row(tmp_path):
    field = (
        FIELD_HEADER + "\n"
        "10}85280300}2026}01}202601}08}SPRABERRY}100}1000}10}200\n"
        "09}85280300}2026}01}}7C}SPRABERRY}50}0}5}100\n"
    )
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    volumes = field_month_volumes(
        root / "raw/production/pdq/PDQ_DSV.zip", ["85280300"], ["202601"]
    )
    # 100 + 50 = 150 BBL oil, 200 + 100 = 300 MCF casinghead gas.
    assert volumes[("85280300", "202601")]["FIELD_OIL_PROD_VOL"] == 150
    assert volumes[("85280300", "202601")]["FIELD_CSGD_PROD_VOL"] == 300


@pytest.mark.parametrize("mode", ["loader", "quick", "count", "check"])
def test_blank_lease_month_is_refused(tmp_path, mode):
    row = GOOD_LEASE_ROW.replace("}202601}", "}}")
    root = _snapshot(
        tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": LEASE_HEADER + "\n" + row}
    )
    _matching_manifest(root)
    if mode == "loader":
        with pytest.raises(SnapshotFormatError, match="CYCLE_YEAR_MONTH"):
            list(PDQLoader().iter_local_snapshot(root))
        return
    if mode == "quick":
        inventory = build_inventory(root, count_rows=False)
        manifest = module_status(inventory, "2026-07-01")["manifest"]
    else:
        options = ("--check-tables",) if mode == "check" else ()
        result, manifest = _cli_status(root, tmp_path / "out", *options)
        assert result.exit_code == 0, result.exception
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert "CYCLE_YEAR_MONTH" in manifest["production_table_problem"]


@pytest.mark.parametrize(
    "header, row",
    [
        ("CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH", "2026}01}"),
        ("CYCLE_YEAR}CYCLE_MONTH", "2026}01"),
    ],
)
def test_county_requires_combined_month_even_when_unselected(tmp_path, header, row):
    county = f"COUNTY_NO}}{header}\n003}}{row}\n"
    root = _snapshot(tmp_path, {"OG_COUNTY_CYCLE_DATA_TABLE.dsv": county})
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(SnapshotFormatError, match="CYCLE_YEAR_MONTH"):
        list(iter_pdq_rows(archive, "og_county_cycle_data_table.dsv", ["COUNTY_NO"]))


@pytest.mark.parametrize(
    "year, month, combined",
    [
        ("2026", "01", "202602"),
        ("2026", "", ""),
        ("", "01", ""),
        ("2026", "13", ""),
        ("2026", "00", ""),
        ("NaN", "01", ""),
        ("2026", "1.0", ""),
        ("2026", "001", ""),
    ],
)
def test_contradictory_or_missing_months_are_refused(tmp_path, year, month, combined):
    field = (
        FIELD_HEADER + "\n"
        f"09}}85280300}}{year}}}{month}}}{combined}}}7C}}SPRABERRY}}50}}0}}5}}100\n"
    )
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    with pytest.raises(SnapshotFormatError, match="CYCLE_"):
        field_month_volumes(
            root / "raw/production/pdq/PDQ_DSV.zip", ["85280300"], ["202601"]
        )
    checks = build_inventory(root, check_tables=True)["checks"]
    field_check = next(c for c in checks if c["table"] == "OG_FIELD_CYCLE_DATA_TABLE")
    assert "CYCLE_" in field_check["problem"]


def test_null_column_selection_is_refused(tmp_path):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(TypeError):
        list(iter_pdq_rows(archive, "OG_LEASE_CYCLE_DATA_TABLE", None))


def test_a_month_column_needs_its_year_and_month_parts(tmp_path):
    field = "FIELD_NO}CYCLE_YEAR_MONTH}FIELD_OIL_PROD_VOL\n85280300}202601}1\n"
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    with pytest.raises(SnapshotFormatError, match="CYCLE_MONTH, CYCLE_YEAR"):
        check_pdq_table(
            root / "raw/production/pdq/PDQ_DSV.zip", "OG_FIELD_CYCLE_DATA_TABLE"
        )


# Finding 2: a repeated column would be read once and summed twice.
@pytest.mark.parametrize("count_rows", [True, False])
def test_a_repeated_volume_column_is_refused(tmp_path, count_rows):
    lease = (
        LEASE_HEADER + "}LEASE_OIL_PROD_VOL\n" + GOOD_LEASE_ROW.rstrip("\n") + "}1000\n"
    )
    root = _snapshot(tmp_path, {"OG_LEASE_CYCLE_DATA_TABLE.dsv": lease})
    _matching_manifest(root)
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(SnapshotFormatError, match="repeats columns: LEASE_OIL"):
        check_pdq_table(archive, "OG_LEASE_CYCLE_DATA_TABLE")
    with pytest.raises(SnapshotFormatError, match="repeats columns"):
        list(PDQLoader().iter_local_snapshot(root))
    manifest = module_status(build_inventory(root, count_rows), "2026-07-01")[
        "manifest"
    ]
    assert manifest["status"] == "error"
    assert "repeats columns" in manifest["production_table_problem"]


def test_a_repeated_field_volume_column_is_refused(tmp_path):
    field = (
        FIELD_HEADER + "}FIELD_OIL_PROD_VOL\n"
        "08}85280300}2026}01}202601}08}SPRABERRY}1000}700}45}2500}1000\n"
    )
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    with pytest.raises(SnapshotFormatError, match="repeats columns"):
        field_month_volumes(
            root / "raw/production/pdq/PDQ_DSV.zip", ["85280300"], ["202601"]
        )


# Finding 3: an interrupted download manifest gives a written error status.
@pytest.mark.parametrize(
    "content",
    [b"", b'{"source_id":"production_pdq",', b"null", b"[]", b'"x"', b"\xff\xfe"],
)
def test_an_unreadable_manifest_replaces_a_fresh_status(tmp_path, content):
    root = _snapshot(tmp_path)
    _matching_manifest(root)
    out = tmp_path / "out"
    result, manifest = _cli_status(root, out)
    assert manifest["status"] == "success"
    (root / "manifests/production_pdq-20260630T155507Z.json").write_bytes(content)
    result, manifest = _cli_status(root, out)
    assert result.exit_code == 0, result.exception
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert manifest["raw_files_date"] is None
    assert "unreadable download manifests" in manifest["production_table_problem"]


def test_an_unreadable_other_manifest_also_blocks_success(tmp_path):
    """Its source cannot be read, so it may be the production download."""
    root = _snapshot(tmp_path)
    _matching_manifest(root)
    (root / "manifests/partial.json").write_text("")
    manifest = module_status(build_inventory(root), "2026-07-01")["manifest"]
    assert manifest["status"] == "error"
    assert "partial.json" in manifest["production_table_problem"]


# Finding 4: an impossible ZIP member date is archive damage, not a crash.
@pytest.mark.parametrize("options", [(), ("--check-tables",)])
def test_an_invalid_member_date_overwrites_previous_success(tmp_path, options):
    root = _snapshot(tmp_path)
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    data = bytearray(archive.read_bytes())
    pos = data.index(b"PK\x01\x02")
    data[pos + 14 : pos + 16] = b"\0\0"
    archive.write_bytes(data)
    _matching_manifest(root)
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.json").write_text('{"status": "success"}')
    result, manifest = _cli_status(root, out, *options)
    assert result.exit_code == 0, result.exception
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert "invalid member date" in manifest["production_table_problem"]


@pytest.mark.parametrize(
    "identifier", ["", "   ", "NaN", "8528030", "852803000", "8528030X", " 85280300"]
)
def test_invalid_field_no_stops_comparison_before_filtering(tmp_path, identifier):
    field = (
        FIELD_HEADER + "\n"
        "10}85280300}2026}01}202601}08}SPRABERRY}100}1000}10}200\n"
        f"09}}{identifier}}}2026}}01}}202601}}7C}}SPRABERRY}}50}}0}}5}}100\n"
    )
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    archive = root / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(SnapshotFormatError, match="line 3.*FIELD_NO"):
        field_month_volumes(archive, ["85280300"], ["202601"])


@pytest.mark.parametrize("identifier", ["", "NaN", None])
def test_invalid_field_no_reaches_inventory_and_status(tmp_path, identifier):
    field = (
        FIELD_HEADER + "\n"
        "10}85280300}2026}01}202601}08}SPRABERRY}100}1000}10}200\n"
        "09}85280300}2026}01}202601}7C}SPRABERRY}50}0}5}100\n"
    )
    if identifier is None:
        field = field.replace("FIELD_NO}", "").replace("85280300}", "")
    else:
        field = field.replace("09}85280300}", f"09}}{identifier}}}")
    root = _snapshot(tmp_path, {"OG_FIELD_CYCLE_DATA_TABLE.dsv": field})
    _matching_manifest(root)
    out = tmp_path / "out"
    result, manifest = _cli_status(root, out, "--check-tables")
    assert result.exit_code == 0, result.output
    checks = json.loads((out / "raw_inventory.json").read_text())["checks"]
    check = next(c for c in checks if c["table"] == "OG_FIELD_CYCLE_DATA_TABLE")
    assert "FIELD_NO" in check.get("problem", "")
    assert "volumes" not in check
    assert manifest["status"] == "error"
    assert manifest["freshness_status"] == "missing"
    assert "FIELD_NO" in manifest["production_table_problem"]


def test_field_selector_rejects_non_ascii_digits(tmp_path):
    archive = _snapshot(tmp_path) / "raw/production/pdq/PDQ_DSV.zip"
    with pytest.raises(ValueError, match="field number"):
        field_month_volumes(archive, ["８５２８０３００"], ["202601"])
