"""Offline tests using synthetic rows; identifiers do not describe real wells."""

import copy
import csv
import hashlib
import io
import json
import zipfile
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError

import pytest

from worldenergydata.bsee.analysis import drilling_refresh as refresh
from worldenergydata.bsee.analysis.drilling_refresh import (
    NetworkBlocked,
    QualityError,
    analyse,
    fetch,
    record_download,
    write_data_quality,
)

FIXTURE = Path(__file__).parent / "fixtures" / "drilling_refresh"
CONFIG = Path("config/analysis/bsee/drilling_refresh.json")


@pytest.fixture
def setup_run(tmp_path):
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    config["data_dir"] = (tmp_path / "data").as_posix()
    config["output_dir"] = (tmp_path / "outputs").as_posix()
    config["population_csv"] = (FIXTURE / "boreholes.csv").as_posix()
    config["synthetic"] = True
    config["sources"] = config["sources"][:1]
    config["sources"][0]["url"] = "https://example.org/synthetic.zip"
    data = Path(config["data_dir"])
    data.mkdir()
    source = config["sources"][0]
    path = data / source["file"]
    with zipfile.ZipFile(path, "w") as archive:
        for table, spec in config["tables"].items():
            archive.writestr(
                spec["member"] + ".txt", (FIXTURE / f"{table}.csv").read_bytes()
            )
    record_download(config, source, path, "2026-01-01T00:00:00Z", 200)
    return config


def rewrite_table(config, table, change):
    spec = config["tables"][table]
    source = config["sources"][0]
    path = Path(config["data_dir"]) / source["file"]
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    name = spec["member"] + ".txt"
    rows = list(csv.DictReader(io.StringIO(members[name].decode("utf-8"))))
    change(rows)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    members[name] = stream.getvalue().encode("utf-8")
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    record_download(config, source, path, "2026-01-01T00:00:00Z", 200)


def test_synthetic_headlines_and_overlap_basis(setup_run):
    result = analyse(setup_run)
    assert result["synthetic"] is True
    # Calendar: (13 + 6) / 2 = 9.5 d. DRL bore sums: 14 + 7 = 21 d.
    # The second bore overlaps the first by 7 d: the API10 union is 14 d.
    # COM spans Jan 15 through Jan 21 inclusive: 7 d.
    assert result["headlines"]["calendar_median_days"] == 9.5
    assert result["headlines"]["bore_drilling_days_sum"] == 21
    assert result["headlines"]["well_drilling_days_union"] == 14
    assert result["headlines"]["completion_days_sum"] == 7
    assert result["sources"][0]["downloaded_at"] == "2026-01-01T00:00:00Z"
    output = Path(setup_run["output_dir"])
    for chart in ("calendar", "completion", "drilldown", "rig_day_basis", "activity"):
        assert (output / f"{chart}.csv").is_file()
        headline = json.loads((output / f"{chart}.json").read_text(encoding="utf-8"))
        assert headline["sources"][0]["sha256"]
        assert "qa_status" not in headline
        assert headline["receipt"] == "qa.json"
    assert "calendar_days [day]" in (output / "calendar.csv").read_text(
        encoding="utf-8"
    )


def test_bsee_timestamps_keep_calendar_year_and_inclusive_days(setup_run):
    rewrite_table(
        setup_run,
        "war",
        lambda rows: rows[0].update(
            WAR_START_DT="1/1/2020 12:01:00 AM", WAR_END_DT="1/7/2020 11:59:00 AM"
        ),
    )
    result = analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 21
    output = Path(setup_run["output_dir"])
    rows = list(csv.DictReader((output / "activity.csv").open(encoding="utf-8")))
    assert {row["year [year]"] for row in rows} == {"2020"}


@pytest.mark.parametrize(
    "table,change,reason",
    [
        ("war", lambda r: r.append(copy.deepcopy(r[0])), "duplicate_keys"),
        ("war", lambda r: r[0].update(SN_WAR=""), "missing_keys"),
        ("war", lambda r: r[0].update(API_WELL_NUMBER="bad"), "invalid_api"),
        ("activity", lambda r: r[0].update(SN_WAR="999"), "orphan_keys"),
    ],
)
def test_fail_closed(setup_run, table, change, reason):
    rewrite_table(setup_run, table, change)
    with pytest.raises(QualityError):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not-evaluated"
    assert reason in str(qa["failures"])
    if table == "war" and reason == "missing_keys":
        assert "public record key" in str(qa["failures"])
        assert {path.name for path in output.iterdir()} == {"qa.json"}
        return
    assert {path.name for path in output.glob("*.csv")} == {"data_quality.csv"}
    quality = json.loads((output / "data_quality.json").read_text(encoding="utf-8"))
    assert any(reason in row["defect"] for row in quality["rows"])
    assert all(row["rule"] == "reported" for row in quality["rows"])
    assert not (output / "activity.json").exists()
    assert not (output / "headlines.json").exists()


@pytest.mark.parametrize(
    "setting,value,reason",
    [("unit", "hour", "unit_check"), ("min_rows", 999, "row_count")],
)
def test_contract_failure(setup_run, setting, value, reason):
    setup_run["tables"]["war"][setting] = value
    with pytest.raises(QualityError):
        analyse(setup_run)
    qa = json.loads(
        (Path(setup_run["output_dir"]) / "qa.json").read_text(encoding="utf-8")
    )
    assert reason in str(qa["failures"])


def test_digest_mismatch_cannot_publish(setup_run):
    path = Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(QualityError, match="digest"):
        analyse(setup_run)
    assert not (Path(setup_run["output_dir"]) / "headlines.json").exists()


def test_existing_outputs_are_never_overwritten(setup_run):
    analyse(setup_run)
    with pytest.raises(FileExistsError):
        analyse(setup_run)


def test_fetch_records_exact_bytes(setup_run):
    original = Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    payload = original.read_bytes()
    setup_run["data_dir"] = (Path(setup_run["data_dir"]).parent / "fresh").as_posix()

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return setup_run["sources"][0]["url"]

    manifest = fetch(setup_run, opener=lambda url, timeout: Response(payload))
    entry = manifest["files"][0]
    assert entry["size_bytes"] == len(payload)
    assert entry["sha256"] == hashlib.sha256(payload).hexdigest()
    assert entry["downloaded_at"].endswith("Z")
    assert entry["resolved_url"] == setup_run["sources"][0]["url"]


def test_fetch_resume_does_not_repeat_completed_download(setup_run):
    def unavailable(*args, **kwargs):
        pytest.fail("completed source was fetched again")

    fetch(setup_run, opener=unavailable)


def test_network_failure_is_explicit(setup_run):
    setup_run["data_dir"] += "-unreachable"

    def unavailable(*args, **kwargs):
        raise URLError("offline")

    with pytest.raises(NetworkBlocked, match="BLOCKED-NETWORK"):
        fetch(setup_run, opener=unavailable)


def test_html_response_is_not_data(setup_run):
    path = Path(setup_run["data_dir"]) / "error.zip"
    path.write_bytes(b"<html>unavailable</html>")
    with pytest.raises(QualityError, match="ZIP"):
        record_download(
            setup_run, setup_run["sources"][0], path, "2026-01-01T00:00:00Z", 200
        )


def test_missing_source_column_is_not_evaluated(setup_run):
    rewrite_table(
        setup_run, "war", lambda rows: [row.pop("WAR_END_DT") for row in rows]
    )
    with pytest.raises(QualityError, match="columns"):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    assert (
        json.loads((output / "qa.json").read_text(encoding="utf-8"))["status"]
        == "not-evaluated"
    )
    assert not list(output.glob("*.csv"))


def test_missing_phase_is_null_and_pnd_stays_separate(setup_run):
    rewrite_table(
        setup_run, "activity", lambda rows: rows[2].update(WELL_ACTIVITY_CD="PND")
    )
    result = analyse(setup_run)
    assert result["headlines"]["completion_days_sum"] is None
    rows = list(
        csv.DictReader(
            (Path(setup_run["output_dir"]) / "drilldown.csv").open(encoding="utf-8")
        )
    )
    assert rows[0]["completion_days [day]"] == ""
    assert float(rows[0]["pnd_days [day]"]) == 7


def test_missing_activity_code_retains_unattributed_coverage(setup_run):
    rewrite_table(
        setup_run, "activity", lambda rows: rows[0].update(WELL_ACTIVITY_CD="")
    )
    result = analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 14
    assert result["per_bore"]["990000000100"]["reports_without_code"] == 1


def test_ambiguous_archive_member_is_rejected(setup_run):
    path = Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(
            "duplicate/mv_war_main.txt", (FIXTURE / "war.csv").read_bytes()
        )
    record_download(
        setup_run, setup_run["sources"][0], path, "2026-01-01T00:00:00Z", 200
    )
    with pytest.raises(QualityError, match="ambiguous"):
        analyse(setup_run)


def test_retained_qa_receipt_matches_manifest_and_workflow():
    directory = Path("docs/modules/bsee/analysis/drilling_refresh")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    qa = json.loads((directory / "qa.json").read_text(encoding="utf-8"))
    assert qa["sources"] == manifest["files"]
    assert qa["status"] == "not-evaluated"
    assert qa["failures"]
    # This immutable receipt identifies the implementation used for that vintage.
    assert len(qa["workflow_sha256"]) == 64


def test_synthetic_quality_table_covers_retained_defect_types(setup_run):
    rewrite_table(
        setup_run,
        "war",
        lambda rows: (
            rows[0].update(WAR_END_DT="12/31/2019"),
            rows[1].update(WAR_END_DT="12/31/2020"),
        ),
    )
    rewrite_table(
        setup_run,
        "activity",
        lambda rows: (rows[0].update(WELL_ACTIVITY_CD=""), rows.pop()),
    )
    rewrite_table(
        setup_run,
        "boreholes",
        lambda rows: (
            rows[0].update(WELL_SPUD_DATE="", TOTAL_DEPTH_DATE=""),
            rows.pop(),
        ),
    )
    result = analyse(setup_run)
    output = Path(setup_run["output_dir"])
    quality = json.loads((output / "data_quality.json").read_text(encoding="utf-8"))
    assert quality["synthetic"] is True
    counts = {row["defect"]: row["count"] for row in quality["rows"]}
    assert counts == {
        "war.reversed_dates": 1,
        "war.implausible_span": 1,
        "activity.missing_keys": 1,
        "boreholes.missing_dates": 2,
        "unattributed_reports": 1,
        "population_coverage": 1,
    }
    with (output / "data_quality.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == ["defect", "count", "example_id", "rule", "reason"]
        rows = list(reader)
    assert len(rows) == len(counts)
    assert all(row["example_id"].isdigit() for row in rows)
    text = (output / "public_data_quality.txt").read_text(encoding="utf-8")
    assert text.startswith("Public data quality\n")
    for row in quality["rows"]:
        assert f"{row['defect']}: {row['count']}" in text
        account = quality["accounting"][row["defect"]]
        assert account["reported"] == row["count"]
    assert result["headlines"]["calendar_median_days"] is None
    assert result["headlines"]["bore_drilling_days_sum"] is None
    assert result["coverage"]["status"] == "partial"


@pytest.mark.parametrize(
    "outcomes",
    [[], ["2"], ["1", "1"]],
)
def test_synthetic_accounting_fails_closed(tmp_path, outcomes):
    defects = {"war.reversed_dates": ["1"]}
    with pytest.raises(QualityError, match="accounting"):
        write_data_quality(
            tmp_path, defects, {"war.reversed_dates": outcomes}, synthetic=True
        )
    assert not list(tmp_path.iterdir())


def test_synthetic_accounting_rejects_free_text_identifier(tmp_path):
    defects = {"war.reversed_dates": ["untrusted source text"]}
    with pytest.raises(QualityError, match="public record key"):
        write_data_quality(tmp_path, defects, defects, synthetic=True)
    assert not list(tmp_path.iterdir())


def test_passing_rows_are_the_only_statistics_input(setup_run):
    result = analyse(setup_run)
    output = Path(setup_run["output_dir"])
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    quality = json.loads((output / "data_quality.json").read_text(encoding="utf-8"))
    workflow = Path(
        "packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/drilling_refresh.py"
    )
    assert qa["workflow_sha256"] == refresh._workflow_digest(workflow)
    assert qa["failures"] == []
    assert qa["product_sha256"] == {
        name: hashlib.sha256((output / f"{name}.csv").read_bytes()).hexdigest()
        for name in ("calendar", "rig_day_basis")
    }
    assert qa["headlines"] == result["headlines"]
    assert qa["coverage"] == result["coverage"]
    assert quality["rows"] == []
    assert "No source defects were detected" in result["public_data_quality"]
    assert result["qa_status"] == "pass"


def test_synthetic_exclusion_prevents_statistics_computation(setup_run, monkeypatch):
    from worldenergydata.bsee.analysis import drilling_refresh

    def forbidden(*args, **kwargs):
        pytest.fail("excluded source records reached statistics")

    monkeypatch.setattr(drilling_refresh, "_products", forbidden)
    rewrite_table(setup_run, "war", lambda rows: rows.append(copy.deepcopy(rows[0])))
    with pytest.raises(QualityError):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    assert {path.name for path in output.iterdir()} == {
        "qa.json",
        "data_quality.csv",
        "data_quality.json",
        "public_data_quality.txt",
    }


def test_statistics_reject_quality_defects_before_importing_dependencies():
    from worldenergydata.bsee.analysis.drilling_refresh import _products

    with pytest.raises(QualityError, match="exclude all statistics"):
        _products({}, {}, set(), [], {"rows": [{"defect": "war.reversed_dates"}]})


@pytest.mark.parametrize(
    "excluded", [{}, {"war.reversed_dates": ["1"], "extra": ["2"]}]
)
def test_synthetic_accounting_requires_matching_classes(tmp_path, excluded):
    with pytest.raises(QualityError, match="accounting"):
        write_data_quality(
            tmp_path, {"war.reversed_dates": ["1"]}, excluded, synthetic=True
        )
    assert not list(tmp_path.iterdir())


def test_retained_public_quality_accounting_and_provenance():
    directory = Path("docs/modules/bsee/analysis/drilling_refresh/quality")
    qa = json.loads((directory / "qa.json").read_text(encoding="utf-8"))
    quality = json.loads((directory / "data_quality.json").read_text(encoding="utf-8"))
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    workflow = Path(
        "packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/drilling_refresh.py"
    )
    # The retained 2026-12-19 run predates CSV digests. Pin both versions
    # until the next public rebuild, without relabelling the archived run.
    assert qa["workflow_sha256"] == (
        "9d6e20ccb7e39d2425e4fb537af9d4f5458307183bf7f53707feff381549292f"
    )
    assert refresh._workflow_digest(workflow) == (
        "8ded3190c10aa3fe7c9b03b12d36398747ace726d32ee81d651d95195c533fd4"
    ), (
        "Rebuild with python -m worldenergydata.bsee.analysis.drilling_refresh "
        "config/analysis/bsee/drilling_refresh.json using new data and output directories"
    )
    assert qa["sources"] == manifest["files"]
    assert qa["data_quality"] == quality
    assert quality["synthetic"] is False
    assert qa["status"] == "pass"
    expected = {
        f"{name}.{check}": count
        for name, table in qa["tables"].items()
        for check, count in table["checks"].items()
        if count
    }
    expected.update({key: count for key, count in qa["joins"].items() if count})
    assert {row["defect"]: row["count"] for row in quality["rows"]} == expected
    with (directory / "data_quality.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows == [
        {key: str(value) for key, value in row.items()} for row in quality["rows"]
    ]
    for row in quality["rows"]:
        assert quality["accounting"][row["defect"]] == {"reported": row["count"]}
        assert row["example_id"].lstrip("-").isdigit()
    assert (directory / "public_data_quality.txt").read_text(
        encoding="utf-8"
    ) == quality["public_data_quality"]


def test_synthetic_qa_count_disagreement_withholds_statistics(setup_run, monkeypatch):
    from worldenergydata.bsee.analysis import drilling_refresh

    original = drilling_refresh._quality

    def inconsistent(*args):
        qa = original(*args)
        qa["tables"]["war"]["checks"]["missing_dates"] = 1
        return qa

    monkeypatch.setattr(drilling_refresh, "_quality", inconsistent)
    with pytest.raises(QualityError, match="accounting"):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    assert {path.name for path in output.iterdir()} == {"qa.json"}
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not-evaluated"
    assert "accounting" in str(qa["failures"])
    assert qa["criterion"]
    assert qa["basis"] == "DRL+COM"


def test_synthetic_missing_public_example_is_not_invented(setup_run):
    rewrite_table(
        setup_run, "boreholes", lambda rows: rows[0].update(API_WELL_NUMBER="bad")
    )
    with pytest.raises(QualityError, match="public record key"):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    assert {path.name for path in output.iterdir()} == {"qa.json"}
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    assert "public record key" in str(qa["failures"])


def test_unselected_row_defects_do_not_block_population(setup_run):
    rewrite_table(
        setup_run,
        "war",
        lambda rows: rows.append(
            dict(
                SN_WAR="5",
                API_WELL_NUMBER="990000000200",
                WAR_START_DT="01/07/2020",
                WAR_END_DT="01/01/2020",
            )
        ),
    )
    result = refresh.analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 21
    assert result["headlines"]["activity_code_records"] == 4
    qa = json.loads(
        (Path(setup_run["output_dir"]) / "qa.json").read_text(encoding="utf-8")
    )
    assert qa["tables"]["war"]["checks"]["reversed_dates"] == 1
    assert qa["population_tables"]["war"]["checks"]["reversed_dates"] == 0
    assert qa["status"] == "pass"


def test_undated_bore_has_null_calendar_result(setup_run):
    rewrite_table(
        setup_run, "boreholes", lambda rows: rows[0].update(WELL_SPUD_DATE="")
    )
    result = refresh.analyse(setup_run)
    assert result["headlines"]["calendar_median_days"] == 6
    assert result["headlines"]["bore_drilling_days_sum"] == 21
    assert result["coverage"]["selected_bores"] == 2
    assert result["coverage"]["calendar_evaluated_bores"] == 1
    assert result["coverage"]["status"] == "partial"
    with (Path(setup_run["output_dir"]) / "calendar.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["calendar_days [day]"] == ""
    assert "missing_dates" in rows[0]["status [category]"]


@pytest.mark.parametrize(
    "change",
    [
        dict(WAR_START_DT=""),
        dict(WAR_START_DT="02/30/2020"),
        dict(WAR_END_DT="12/31/2019"),
        dict(WAR_END_DT="12/31/2020"),
    ],
)
def test_invalid_population_interval_is_not_evaluated_per_bore(setup_run, change):
    rewrite_table(setup_run, "war", lambda rows: rows[0].update(**change))
    result = refresh.analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 7
    assert result["headlines"]["well_drilling_days_union"] is None
    assert result["headlines"]["activity_code_records"] == 1
    assert result["coverage"]["drilling_evaluated_bores"] == 1
    assert result["coverage"]["status"] == "partial"
    with (Path(setup_run["output_dir"]) / "drilldown.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["drilling_days [day]"] == ""
    assert "not-evaluated" in rows[0]["days_status [category]"]


def test_unattributed_week_preserves_bore_coverage(setup_run):
    rewrite_table(setup_run, "activity", lambda rows: rows.pop())
    result = refresh.analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 14
    with (Path(setup_run["output_dir"]) / "drilldown.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows[1]["reports_without_code [record]"] == "1"
    assert rows[1]["drilling_days [day]"] == ""


def test_negative_war_key_is_reported_without_bore_substitution(setup_run):
    rewrite_table(setup_run, "war", lambda rows: rows[0].update(SN_WAR="-1"))
    rewrite_table(setup_run, "activity", lambda rows: rows.pop(0))
    refresh.analyse(setup_run)
    quality = json.loads(
        (Path(setup_run["output_dir"]) / "data_quality.json").read_text(
            encoding="utf-8"
        )
    )
    row = next(
        row for row in quality["rows"] if row["defect"] == "unattributed_reports"
    )
    assert row["example_id"] == "-1"
    assert row["rule"] == "reported"
    assert quality["accounting"]["unattributed_reports"] == {"reported": 1}


def test_invalid_war_key_cannot_fall_back_to_bore_key():
    with pytest.raises(refresh.QualityError, match="public record key"):
        refresh._public_key(dict(SN_WAR="invalid", API_WELL_NUMBER="990000000100"))


def test_exclusive_ninety_day_span_matches_canonical_boundary(setup_run):
    rewrite_table(
        setup_run, "war", lambda rows: rows[0].update(WAR_END_DT="03/31/2020")
    )
    result = refresh.analyse(setup_run)
    # Leap-year Jan 1 to Mar 31 is 90 exclusive days; inclusive union is 91.
    # The second bore contributes seven days: 91 + 7 = 98.
    assert result["headlines"]["bore_drilling_days_sum"] == 98


def test_configured_date_range_is_enforced(setup_run):
    setup_run["tables"]["war"].update(date_min="1900-01-01", date_max="2026-12-31")
    rewrite_table(
        setup_run,
        "war",
        lambda rows: rows[0].update(WAR_START_DT="01/01/2099", WAR_END_DT="01/07/2099"),
    )
    result = refresh.analyse(setup_run)
    assert result["headlines"]["bore_drilling_days_sum"] == 7
    qa = json.loads(
        (Path(setup_run["output_dir"]) / "qa.json").read_text(encoding="utf-8")
    )
    assert qa["tables"]["war"]["checks"]["out_of_range_dates"] == 2
    with (Path(setup_run["output_dir"]) / "drilldown.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["drilling_days [day]"] == ""
    assert "out_of_range_dates" in rows[0]["days_status [category]"]


@pytest.mark.parametrize(
    "table, source_date, expected",
    [
        ("war", "04/06/1988", 1),
        ("war", "04/07/1988", 0),
        ("war", "04/08/1988", 0),
        ("war", "10/16/2026", 0),
        ("war", "12/16/2026", 0),
        ("war", "12/17/2026", 1),
        ("boreholes", "05/09/1947", 1),
        ("boreholes", "05/10/1947", 0),
        ("boreholes", "05/11/1947", 0),
        ("boreholes", "06/09/2026", 0),
        ("boreholes", "07/04/2026", 0),
        ("boreholes", "07/05/2026", 1),
    ],
)
def test_date_bounds_include_each_endpoint_independently(
    setup_run, table, source_date, expected
):
    spec = setup_run["tables"][table]
    assert (
        spec["dates"]
        == {
            "war": ["WAR_START_DT", "WAR_END_DT"],
            "boreholes": ["WELL_SPUD_DATE", "TOTAL_DEPTH_DATE"],
        }[table]
    )
    # Vary one date field at a time; every other required date stays in range.
    for column in spec["dates"]:
        row = {
            key: "1" if key == "SN_WAR" else "990000000100"
            for key in spec["keys"] + spec["required"]
        }
        row.update({key: "01/01/2020" for key in spec["dates"]})
        row[column] = source_date
        qa = refresh._table_qa([row], spec, "day")
        assert qa["checks"]["out_of_range_dates"] == expected, column


@pytest.mark.parametrize("table", ["war", "boreholes"])
def test_date_bounds_record_a_basis_beside_each_criterion(table):
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    spec = config["tables"][table]
    manifest = json.loads(
        Path(
            "docs/modules/bsee/analysis/drilling_refresh/quality/manifest.json"
        ).read_text(encoding="utf-8")
    )
    for endpoint in ("date_min", "date_max"):
        basis = spec[f"{endpoint}_basis"]
        reference, pointer = basis["reference"].split("#", 1)
        evidence = json.loads(Path(reference).read_text(encoding="utf-8"))
        assert evidence["sources"] == manifest["files"]
        assert basis["archive_sha256"] == manifest["files"][0]["sha256"]
        for key in pointer.strip("/").split("/"):
            evidence = evidence[key]
        assert evidence == spec[endpoint]
        assert spec[endpoint] in basis["derivation"]


def test_workflow_digest_ignores_checkout_line_endings(tmp_path):
    lf, crlf = tmp_path / "lf.py", tmp_path / "crlf.py"
    lf.write_text("value = 1\n", encoding="utf-8", newline="\n")
    crlf.write_bytes(b"value = 1\r\n")
    assert refresh._workflow_digest(lf) == hashlib.sha256(lf.read_bytes()).hexdigest()
    assert refresh._workflow_digest(crlf) == refresh._workflow_digest(lf)
    assert refresh._digest(crlf) != refresh._digest(lf)


def test_http_incomplete_read_is_a_controlled_failure(setup_run):
    setup_run["data_dir"] += "-incomplete"

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return setup_run["sources"][0]["url"]

        def read(self, *args):
            raise IncompleteRead(b"", 100)

    with pytest.raises(refresh.NetworkBlocked):
        refresh.fetch(setup_run, opener=lambda *args, **kwargs: Response())
    assert not (Path(setup_run["data_dir"]) / "manifest.json").exists()
    assert (Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]).exists()


def test_raw_archive_digest_keeps_crlf_bytes(setup_run):
    path = Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("line_endings.txt", b"first\r\nsecond\r\n")
    manifest = refresh.record_download(
        setup_run, setup_run["sources"][0], path, "2026-01-01T00:00:00Z", 200
    )
    assert (
        manifest["files"][0]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("offset", [-10, 10])
def test_content_length_mismatch_keeps_partial_file_without_provenance(
    setup_run, offset
):
    payload = (
        Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    ).read_bytes()
    setup_run["data_dir"] += "-mismatch"

    class Response(io.BytesIO):
        status = 200
        headers = {"content-length": str(len(payload) + offset)}

        def geturl(self):
            return setup_run["sources"][0]["url"]

    with pytest.raises(refresh.NetworkBlocked, match="Content-Length"):
        refresh.fetch(setup_run, opener=lambda *args, **kwargs: Response(payload))
    assert not (Path(setup_run["data_dir"]) / "manifest.json").exists()
    assert (Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]).exists()


def test_short_valid_zip_is_rejected_by_content_length(setup_run):
    payload = (
        Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    ).read_bytes()
    setup_run["data_dir"] += "-short"

    class Response(io.BytesIO):
        status = 200
        headers = {"Content-Length": str(len(payload) + 10)}

        def geturl(self):
            return setup_run["sources"][0]["url"]

    with pytest.raises(refresh.NetworkBlocked, match="Content-Length"):
        refresh.fetch(setup_run, opener=lambda *args, **kwargs: Response(payload))
    assert not (Path(setup_run["data_dir"]) / "manifest.json").exists()


def test_missing_configuration_is_reported_without_a_local_path(tmp_path, capsys):
    path = tmp_path / "missing.json"
    assert refresh.main([path.as_posix()]) == 1
    text = capsys.readouterr().out
    assert "configuration" in text
    assert path.as_posix() not in text


def test_missing_population_file_does_not_export_a_local_path(setup_run):
    setup_run["population_csv"] = (
        Path(setup_run["data_dir"]) / "missing.csv"
    ).as_posix()
    with pytest.raises(QualityError):
        analyse(setup_run)
    text = (Path(setup_run["output_dir"]) / "qa.json").read_text(encoding="utf-8")
    assert setup_run["population_csv"] not in text


@pytest.mark.parametrize("timestamp", [None, "invalid", "2026-01-01T01:00:00+01:00"])
def test_invalid_source_retrieval_time_withholds_statistics(setup_run, timestamp):
    path = Path(setup_run["data_dir"]) / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if timestamp is None:
        manifest["files"][0].pop("downloaded_at")
    else:
        manifest["files"][0]["downloaded_at"] = timestamp
    path.write_text(json.dumps(manifest) + "\n", encoding="utf-8", newline="\n")
    with pytest.raises(QualityError, match="retrieval time"):
        analyse(setup_run)
    assert not (Path(setup_run["output_dir"]) / "headlines.json").exists()


@pytest.mark.parametrize("error_type", [RuntimeError, KeyError, MemoryError])
def test_product_failure_never_leaves_a_passing_receipt(
    setup_run, monkeypatch, error_type
):
    output = Path(setup_run["output_dir"])
    observed = []

    def broken(*args, **kwargs):
        observed.append(
            json.loads((output / "qa.json").read_text(encoding="utf-8"))["status"]
        )
        raise error_type("synthetic product failure")

    monkeypatch.setattr(refresh, "_products", broken)
    with pytest.raises(QualityError, match="product generation"):
        analyse(setup_run)
    assert observed == ["pending-products"]
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not-evaluated"
    assert error_type.__name__ in str(qa["failures"])


def test_retained_phase_reasons_and_overlap_are_generated(setup_run):
    result = analyse(setup_run)
    assert (
        result["per_bore"]["990000000101"]["completion_status"] == "no_activity_coded"
    )
    assert result["phase_status_counts"]["completion"]["no_activity_coded"] == 1
    # A 21-day API12 DRL sum minus the 14-day API10 union is 7 days of overlap.
    assert result["overlap"]["drilling_days"] == 7
    assert result["overlap"]["all_war_days"] == 7
    assert result["overlap"]["wells_with_multiple_bores"] == 1
    output = Path(setup_run["output_dir"])
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    quality = json.loads((output / "data_quality.json").read_text(encoding="utf-8"))
    assert qa["phase_status_counts"] == result["phase_status_counts"]
    assert qa["overlap"] == result["overlap"]
    assert qa["data_quality"] == quality


@pytest.mark.parametrize("field", ["size_bytes", "sha256", "http_status", "file"])
def test_malformed_resume_metadata_is_a_quality_failure(setup_run, field):
    path = Path(setup_run["data_dir"]) / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"][0].pop(field)
    path.write_text(json.dumps(manifest) + "\n", encoding="utf-8", newline="\n")
    with pytest.raises(QualityError, match="provenance|manifest"):
        fetch(setup_run)


@pytest.mark.parametrize("change", ["scheme", "host"])
def test_redirect_target_must_preserve_public_https_origin(setup_run, change):
    payload = (
        Path(setup_run["data_dir"]) / setup_run["sources"][0]["file"]
    ).read_bytes()
    setup_run["data_dir"] += "-redirect"
    url = setup_run["sources"][0]["url"]

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return (
                url.replace("https:", "http:")
                if change == "scheme"
                else url.replace("//", "//alternate-")
            )

    with pytest.raises(NetworkBlocked, match="redirect"):
        fetch(setup_run, opener=lambda *args, **kwargs: Response(payload))
    assert not (Path(setup_run["data_dir"]) / "manifest.json").exists()


def test_blank_activity_report_key_is_a_structural_failure(setup_run):
    rewrite_table(setup_run, "activity", lambda rows: rows[0].update(SN_WAR=""))
    with pytest.raises(QualityError):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not-evaluated"
    assert qa["tables"]["activity"]["checks"]["invalid_war"] == 1
    assert {path.name for path in output.iterdir()} == {"qa.json"}


def test_span_boundary_preserves_source_time_precision(setup_run):
    rewrite_table(
        setup_run,
        "war",
        lambda rows: rows[0].update(
            WAR_START_DT="01/01/2020 11:59:00 PM", WAR_END_DT="04/01/2020 12:01:00 AM"
        ),
    )
    result = analyse(setup_run)
    # The timestamp difference floors to 90 days, matching the canonical check.
    # Calendar-inclusive union: Jan 1 through Apr 1 = 92 days, plus 7 = 99.
    assert result["headlines"]["bore_drilling_days_sum"] == 99


def test_partial_product_write_carries_no_passing_verdict(setup_run, monkeypatch):
    original = refresh._json

    def interrupted(path, value):
        if path.name == "activity.json":
            raise OSError("synthetic write failure")
        original(path, value)

    monkeypatch.setattr(refresh, "_json", interrupted)
    with pytest.raises(QualityError, match="product generation"):
        analyse(setup_run)
    output = Path(setup_run["output_dir"])
    qa = json.loads((output / "qa.json").read_text(encoding="utf-8"))
    chart = json.loads((output / "calendar.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not-evaluated"
    assert "qa_status" not in chart
    assert chart["receipt"] == "qa.json"


def test_csv_phase_gaps_have_reasons(setup_run):
    analyse(setup_run)
    with (Path(setup_run["output_dir"]) / "drilldown.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows[1]["completion_days [day]"] == ""
    assert rows[1]["completion_status [category]"] == "no_activity_coded"


def test_absent_war_marks_the_bore_and_sibling_union_not_evaluated(setup_run):
    rewrite_table(
        setup_run, "war", lambda rows: rows.__setitem__(slice(None), rows[-1:])
    )
    rewrite_table(
        setup_run, "activity", lambda rows: rows.__setitem__(slice(None), rows[-1:])
    )
    result = analyse(setup_run)
    assert result["per_bore"]["990000000100"]["rig"] == ["missing_war"]
    assert result["headlines"]["bore_drilling_days_sum"] == 7
    assert result["headlines"]["well_drilling_days_union"] is None
    output = Path(setup_run["output_dir"])
    with (output / "rig_day_basis.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["drilling_days_union [day]"] == ""
    assert "missing_war" in rows[0]["drilling_status [category]"]
    assert result["overlap"]["evaluated_wells"] == 0


@pytest.mark.parametrize("code", ["NONE", "nan"])
def test_missing_code_sentinels_share_the_canonical_rule(setup_run, code):
    rewrite_table(
        setup_run, "activity", lambda rows: rows[-1].update(WELL_ACTIVITY_CD=code)
    )
    result = analyse(setup_run)
    assert result["headlines"]["activity_code_records"] == 3
    bore = result["per_bore"]["990000000101"]
    assert bore["reports_without_code"] == 1
    assert bore["drilling_status"] == "no_activity_coded"


def test_activity_tokens_use_the_canonical_case(setup_run):
    rewrite_table(
        setup_run, "activity", lambda rows: rows[0].update(WELL_ACTIVITY_CD="drl")
    )
    analyse(setup_run)
    with (Path(setup_run["output_dir"]) / "activity.csv").open(
        encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert {row["activity_code [token]"] for row in rows} == {"DRL", "COM"}


@pytest.mark.parametrize("failure", ["date_bound", "csv_field"])
def test_source_stage_failures_always_leave_a_receipt(setup_run, failure):
    limit = csv.field_size_limit()
    try:
        if failure == "date_bound":
            setup_run["tables"]["war"]["date_min"] = None
        else:
            rewrite_table(
                setup_run, "war", lambda rows: rows[0].update(EXTRA="x" * 129)
            )
            csv.field_size_limit(128)
        with pytest.raises(QualityError, match="source evaluation"):
            analyse(setup_run)
    finally:
        csv.field_size_limit(limit)
    qa = json.loads(
        (Path(setup_run["output_dir"]) / "qa.json").read_text(encoding="utf-8")
    )
    assert qa["status"] == "not-evaluated"


def test_unsupported_basis_has_blocking_quality_text(setup_run):
    setup_run["basis"] = "unsupported"
    with pytest.raises(QualityError):
        analyse(setup_run)
    text = (Path(setup_run["output_dir"]) / "public_data_quality.txt").read_text(
        encoding="utf-8"
    )
    assert "not evaluated" in text
    assert "withheld" in text


def _yearly_tables():
    """Five synthetic reports: four start in 2020, one in 2021."""
    reports = [
        ("1", "01/01/2020", "01/07/2020"),
        ("2", "02/07/2020", "02/01/2020"),  # reversed
        ("3", "03/01/2020", "03/07/2020"),  # no activity record
        ("4", "04/01/2020", "04/07/2020"),  # blank code
        ("5", "01/01/2021", "12/31/2021"),  # implausible span, unlisted code
    ]
    activity = [("1", "DRL"), ("2", "COM"), ("4", ""), ("5", "UNLISTED")]
    return {
        "war": [
            {
                "SN_WAR": key,
                "API_WELL_NUMBER": "000000000001",
                "WAR_START_DT": start,
                "WAR_END_DT": end,
            }
            for key, start, end in reports
        ],
        "activity": [{"SN_WAR": k, "WELL_ACTIVITY_CD": c} for k, c in activity],
    }


def test_yearly_shares_match_hand_counts():
    rows = {
        (r["year"], r["defect"]): r for r in refresh.yearly_defects(_yearly_tables())
    }
    assert len(rows) == 8  # two years, four defects, zeros included
    missing = rows[2020, "missing_activity_code"]
    assert (missing["count"], missing["reports"], missing["affected_share"]) == (
        2,
        4,
        0.5,
    )
    assert missing["example_id"] == "3"
    assert rows[2020, "reversed_dates"]["affected_share"] == 0.25
    assert rows[2020, "unknown_activity_code"]["count"] == 0
    assert rows[2020, "unknown_activity_code"]["example_id"] is None
    assert rows[2021, "unknown_activity_code"]["affected_share"] == 1.0
    assert rows[2021, "implausible_span"]["count"] == 1


def test_yearly_unreadable_start_has_no_year():
    tables = _yearly_tables()
    tables["war"][0]["WAR_START_DT"] = "not a date"
    last = refresh.yearly_defects(tables)[-1]
    assert (last["year"], last["reports"]) == (None, 1)


def test_yearly_table_agrees_with_the_diagnostic_helper():
    import pandas as pd

    from worldenergydata.bsee.analysis.war_activity_codes import activity_codes
    from worldenergydata.bsee.analysis.war_quality_table import summarize_quality

    tables = _yearly_tables()
    frame = pd.DataFrame(tables["war"]).merge(
        pd.DataFrame(tables["activity"]), on="SN_WAR", how="left"
    )
    helper = summarize_quality(frame, activity_codes())
    expected = {(r.year, r.defect_type): r.affected_share for r in helper.itertuples()}
    rows = {
        (r["year"], r["defect"]): r["affected_share"]
        for r in refresh.yearly_defects(tables)
    }
    # The helper reports missing and unlisted codes as one defect.
    for year in (2020, 2021):
        both = rows[year, "missing_activity_code"] + rows[year, "unknown_activity_code"]
        assert both == expected[year, "unknown_activity_code"]
    assert rows[2020, "reversed_dates"] == expected[2020, "reversed_dates"]


def test_yearly_counts_must_agree_with_source_qa(tmp_path):
    checks = {"reversed_dates": 2, "implausible_span": 1}
    qa = {"tables": {"war": {"checks": checks}}, "sources": []}
    with pytest.raises(QualityError, match="yearly defect counts disagree"):
        refresh.write_yearly_quality(tmp_path, _yearly_tables(), qa)
    assert not list(tmp_path.iterdir())


def test_retained_yearly_table_matches_the_retained_receipt():
    directory = Path("docs/modules/bsee/analysis/drilling_refresh/quality")
    qa = json.loads((directory / "qa.json").read_text(encoding="utf-8"))
    yearly = json.loads(
        (directory / "data_quality_by_year.json").read_text(encoding="utf-8")
    )
    assert yearly["synthetic"] is False
    assert yearly["sources"] == qa["sources"]
    totals, reports = {}, {}
    for row in yearly["rows"]:
        totals[row["defect"]] = totals.get(row["defect"], 0) + row["count"]
        reports[row["year"]] = row["reports"]
        assert row["affected_share"] == row["count"] / row["reports"]
    war, activity = qa["tables"]["war"], qa["tables"]["activity"]
    assert sum(reports.values()) == war["rows"]
    assert totals["reversed_dates"] == war["checks"]["reversed_dates"]
    assert totals["implausible_span"] == war["checks"]["implausible_span"]
    assert (
        totals["missing_activity_code"]
        == qa["joins"]["unattributed_reports"] + activity["checks"]["missing_keys"]
    )
    with (directory / "data_quality_by_year.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows == [
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in yearly["rows"]
    ]


@pytest.fixture
def annual_inputs(setup_run, tmp_path):
    return _annual_inputs(setup_run, tmp_path)


def _annual_inputs(setup_run, tmp_path):
    analyse(setup_run)
    extra = tmp_path / "extra"
    extra.mkdir()
    files = []
    for name, text in {
        "boreholes.csv": (
            "api12,water_depth_ft,planning_area\n"
            "990000000100,1000,East\n990000000101,1000,East\n"
        ),
        "completions.csv": (
            "api12,completion_id,completion_date,completion_days\n"
            "990000000100,c1,2021-01-01,4\n990000000101,c2,2021-01-02,8\n"
            "990000000101,c3,2021-01-03,\n990000000101,c4,2022-01-03,\n"
        ),
    }.items():
        data = text.encode()
        (extra / name).write_bytes(data)
        files.append(
            dict(
                file=name,
                sha256=hashlib.sha256(data).hexdigest(),
                size_bytes=len(data),
                downloaded_at="2026-01-02T00:00:00Z",
                url="https://example.org/" + name,
                http_status=200,
            )
        )
    (extra / "manifest.json").write_text(
        json.dumps(dict(source_kind="synthetic", files=files))
    )
    return Path(setup_run["output_dir"]), extra, tmp_path / "annual"


def test_annual_well_charts_count_wells_once_on_each_event_basis(annual_inputs):
    from worldenergydata.bsee.analysis.annual_well_charts import export_well_charts
    from worldenergydata.reporting.chart_bundle import validate_chart_bundle

    refresh_dir, extra, out = annual_inputs
    export_well_charts(refresh_dir, extra, out, min_cell_size=2)
    counts = validate_chart_bundle(out / "well_counts.json")
    assert counts.x_values == ("2020 | 1000-3000 ft", "2021 | 1000-3000 ft")
    assert [s.values for s in counts.series] == [(1, None), (None, 1)]
    days = validate_chart_bundle(out / "well_days.json")
    metrics = {s.name: s.values for s in days.series}
    # Two siblings, same API10. Overlap must not turn 14 rig days into 21.
    assert metrics["spud calendar median [day]"] == (13, None)
    assert metrics["spud DRL median [day]"] == (14, None)
    assert metrics["completion COM median [day]"] == (None, 7)
    qa = json.loads((out / "qa.json").read_text())
    assert qa["year_floor"] == 2004 and "weekly" in qa["quantization_caveat"]
    assert all(c["small_cell"] for c in qa["cells"])


@pytest.mark.parametrize("damage", ["failed", "wrong_population", "mixed_vintages"])
def test_annual_well_charts_refuse_unqualified_exports(annual_inputs, damage):
    from worldenergydata.bsee.analysis.annual_well_charts import export_well_charts

    folder, extra, out = annual_inputs
    if damage == "wrong_population":
        path = folder / "calendar.csv"
        path.write_text(path.read_text().replace("990000000101", "990000000100"))
    else:
        path = folder / ("qa.json" if damage == "failed" else "rig_day_basis.json")
        data = json.loads(path.read_text())
        data.update(
            {"status": "not-evaluated"}
            if damage == "failed"
            else {"population_sha256": "0" * 64}
        )
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        export_well_charts(folder, extra, out, min_cell_size=1)
    assert not out.exists()


@pytest.mark.parametrize(
    "product, old, new",
    [("rig_day_basis", b",14", b",21"), ("calendar", b",13,", b",31,")],
)
def test_changed_product_values_block_well_charts(annual_inputs, product, old, new):
    from worldenergydata.bsee.analysis.annual_well_charts import export_well_charts

    folder, extra, out = annual_inputs
    path = folder / f"{product}.csv"
    data = path.read_bytes()
    assert old in data
    path.write_bytes(data.replace(old, new, 1))
    with pytest.raises(ValueError, match=product):
        export_well_charts(folder, extra, out, min_cell_size=2)
    assert not out.exists()


def test_milestone_after_download_blocks_well_charts(setup_run, tmp_path):
    from worldenergydata.bsee.analysis.annual_well_charts import export_well_charts

    source = setup_run["sources"][0]
    path = Path(setup_run["data_dir"]) / source["file"]
    record_download(setup_run, source, path, "2020-01-13T23:59:59Z", 200)
    folder, extra, out = _annual_inputs(setup_run, tmp_path)

    with pytest.raises(ValueError, match="after retrieval"):
        export_well_charts(folder, extra, out, min_cell_size=2)
    assert not out.exists()


def test_completion_after_download_blocks_well_charts(annual_inputs):
    from worldenergydata.bsee.analysis.annual_well_charts import export_well_charts

    folder, extra, out = annual_inputs
    manifest = extra / "manifest.json"
    data = json.loads(manifest.read_text())
    # Earlier completions on this well must not mask a later impossible event.
    data["files"][1]["downloaded_at"] = "2022-01-02T23:59:59Z"
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="after retrieval"):
        export_well_charts(folder, extra, out, min_cell_size=2)
    assert not out.exists()


def test_area_charts_count_events_and_only_measured_durations(annual_inputs):
    from worldenergydata.bsee.analysis.completion_intervention.annual_completions import (
        export_completion_charts,
    )
    from worldenergydata.reporting.chart_bundle import validate_chart_bundle

    folder, extra, out = annual_inputs
    export_completion_charts(folder, extra, out, min_cell_size=3)
    counts = validate_chart_bundle(out / "completion_counts.json")
    assert counts.x_values == (
        "2021 | East | 1000-3000 ft",
        "2022 | East | 1000-3000 ft",
    )
    assert [s.values for s in counts.series] == [(3, 1), (2, 0)]
    days = validate_chart_bundle(out / "completion_days.json")
    # Interpolate between 4 and 8. No duration in 2022 remains missing.
    assert [s.values for s in days.series] == [(5, None), (6, None), (7, None)]
    flags = validate_chart_bundle(out / "completion_flags.json")
    assert [s.values for s in flags.series] == [(0, 1), (1, 1)]
    assert (
        counts.input_sha256
        == hashlib.sha256((extra / "completions.csv").read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("invalid", ["-2", "nan", "inf", "unmeasured"])
def test_bad_completion_duration_stops_release(annual_inputs, invalid):
    from worldenergydata.bsee.analysis.completion_intervention.annual_completions import (
        export_completion_charts,
    )

    folder, extra, out = annual_inputs
    path = extra / "completions.csv"
    data = path.read_bytes().replace(b",4\n", f",{invalid}\n".encode())
    path.write_bytes(data)
    manifest = json.loads((extra / "manifest.json").read_text())
    manifest["files"][1].update(
        size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest()
    )
    (extra / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="completion_days"):
        export_completion_charts(folder, extra, out, min_cell_size=1)
    assert not out.exists()
