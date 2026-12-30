"""Offline Texas RRC snapshot reader: layout, units, identifiers, freshness."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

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
