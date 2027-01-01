"""The dated JSON is evidence of a run, not a live status cache."""

import json
from datetime import datetime, timezone

import pytest

from scripts.audit import data_freshness_scorecard as scorecard


def save(root, name="bsee", **fields):
    (root / "data").mkdir()
    row = dict(
        freshness_status="fresh",
        last_refresh="2026-12-18T20:00:00Z",
        record_count=123,
        refresh_interval_days=7,
    )
    row.update(fields)
    (root / "data/freshness-scorecard.json").write_text(
        json.dumps({"modules": {name: row}})
    )
    (root / "module-manifest.yaml").write_text(f"modules:\n- id: {name}\n")


def test_rebuild_keeps_external_evidence_and_recomputes_age(tmp_path):
    save(tmp_path, scheduler_last_success_ts="2026-12-18T20:00:00Z")
    row = scorecard.build_scorecard(tmp_path, "2026-12-26")["modules"]["bsee"]
    assert row["freshness_status"] == "stale"
    assert row["record_count"] == 123
    assert row["refresh_interval_days"] == 7


@pytest.mark.parametrize(
    "last, expected",
    [
        ("2026-12-18T20:00:00Z", "fresh"),
        ("2026-12-18T20:59:59+01:00", "stale"),
        ("2026-12-26", "unknown"),
        ("bad date", "unknown"),
        (None, "missing"),
    ],
)
def test_read_rechecks_the_instant_even_if_saved_label_disagrees(
    tmp_path, last, expected
):
    save(
        tmp_path,
        last_refresh=last,
        freshness_status="stale" if expected == "fresh" else "fresh",
    )
    now = datetime(2026, 12, 25, 20, tzinfo=timezone.utc)
    row = scorecard.read_scorecard(tmp_path, now=now)["modules"]["bsee"]
    assert row["freshness_status"] == expected


def test_read_uses_external_run_and_its_count(tmp_path):
    save(tmp_path)
    root = tmp_path / "external"
    path = root / "modules/bsee/manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            dict(
                status="success",
                last_success_ts="2026-12-29",
                records_updated=1,
                tables={"a.csv": dict(rows=126, columns=["a"])},
                refresh_interval_days=7,
            )
        )
    )
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    row = scorecard.read_scorecard(tmp_path, data_root=root, now=now)["modules"]["bsee"]
    assert (row["record_count"], row["freshness_status"]) == (126, "fresh")


def test_read_uses_current_interval_after_policy_change(tmp_path):
    save(tmp_path, refresh_interval_days=1)
    folder = tmp_path / ".cache/public-sources/modules/bsee"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                last_success_ts="2026-12-27",
                refresh_interval_days=7,
                records_updated=1,
                tables={"a.csv": dict(rows=120, columns=["a"])},
            )
        )
    )
    now = datetime(2026, 12, 29, tzinfo=timezone.utc)
    row = scorecard.read_scorecard(tmp_path, now=now)["modules"]["bsee"]
    assert (row["freshness_status"], row["record_count"]) == ("stale", 120)
    rebuilt = scorecard.build_scorecard(tmp_path, "2026-12-29")["modules"]["bsee"]
    assert (rebuilt["freshness_status"], rebuilt["record_count"]) == ("stale", 120)


@pytest.mark.parametrize(
    "name,total,written", [("cost", 678, 232), ("eia_us", 789493, 0)]
)
def test_incremental_manifest_preserves_published_total(tmp_path, name, total, written):
    save(tmp_path, name, record_count=total)
    folder = tmp_path / ".cache/public-sources/modules" / name
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                status="success",
                last_success_ts="2026-12-29",
                records_updated=written,
            )
        )
    )
    (folder / "_metadata.json").write_text(
        json.dumps(
            dict(
                last_refresh="2026-12-29",
                record_count=written,
            )
        )
    )
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    for card in (
        scorecard.read_scorecard(tmp_path, now=now),
        scorecard.build_scorecard(tmp_path, "2026-12-30"),
    ):
        row = card["modules"][name]
        assert (row["record_count"], row["freshness_status"]) == (total, "fresh")


@pytest.mark.parametrize(
    "name,partial,complete",
    [
        (
            "cost",
            {"reference.csv": 232},
            {"curated/cost_component_timeseries.csv": 680},
        ),
        (
            "eia_us",
            {"eia_petroleum_weekly.parquet": 100},
            {
                "eia_petroleum_weekly.parquet": 100,
                "eia_gas_storage_weekly.parquet": 600,
            },
        ),
    ],
)
def test_incremental_totals_need_the_complete_inventory(
    tmp_path, name, partial, complete
):
    save(tmp_path, name, record_count=678)
    folder = tmp_path / ".cache/public-sources/modules" / name
    folder.mkdir(parents=True)
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    for counts in (partial, {}, complete):
        manifest = dict(
            status="success",
            last_success_ts="2026-12-29",
            records_updated=1,
            tables={
                key: dict(rows=count, columns=["id"]) for key, count in counts.items()
            },
        )
        (folder / "manifest.json").write_text(json.dumps(manifest))
        for card in (
            scorecard.read_scorecard(tmp_path, now=now),
            scorecard.build_scorecard(tmp_path, "2026-12-30"),
        ):
            row = card["modules"][name]
            signatures = card.get("column_signatures", {}).get(name, {})
            if counts != complete:
                assert row["record_count"] == 678
                assert row["freshness_status"] == "stale"
                assert not signatures
            else:
                assert row["record_count"] == sum(complete.values())
                assert row["freshness_status"] == "fresh"
                assert set(signatures) == set(complete)


@pytest.mark.parametrize(
    "name,warning",
    [
        ("metocean", "Partial metocean refresh failures: NCS"),
        ("bsee", "[partial:deterministic] Partial BSEE refresh"),
    ],
)
@pytest.mark.parametrize("external", [True, False])
def test_partial_success_cannot_reset_saved_evidence(tmp_path, name, warning, external):
    stamp = "2026-12-18T20:00:00Z"
    save(tmp_path, name, scheduler_last_success_ts=stamp, record_count=48)
    root = tmp_path / "external"
    folder = (root if external else tmp_path / "data") / "modules" / name
    folder.mkdir(parents=True)
    (folder / "_metadata.json").write_text(
        json.dumps(dict(last_refresh="2026-12-29", record_count=24))
    )
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                status="success",
                last_success_ts="2026-12-29",
                error_msg=warning,
                records_updated=24,
            )
        )
    )
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    for card in (
        scorecard.read_scorecard(tmp_path, root, now),
        scorecard.build_scorecard(tmp_path, "2026-12-30", root),
    ):
        row = card["modules"][name]
        assert (row["record_count"], row["freshness_status"]) == (48, "stale")
        assert row["last_refresh"] == row["scheduler_last_success_ts"] == stamp


@pytest.mark.parametrize("name", ["sodir", "bsee", "hse", "spain_cores", "brazil_anp"])
@pytest.mark.parametrize("manifest", [False, True])
def test_scheduler_writes_cannot_replace_snapshot_before_first_check(
    tmp_path, name, manifest
):
    save(tmp_path, name, record_count=300)
    folder = tmp_path / "data/modules" / name
    folder.mkdir(parents=True)
    (folder / "_metadata.json").write_text(
        json.dumps(dict(last_refresh="2026-12-29", record_count=30))
    )
    if manifest:
        (folder / "manifest.json").write_text(
            json.dumps(
                dict(status="success", last_success_ts="2026-12-29", records_updated=30)
            )
        )
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    for card in (
        scorecard.read_scorecard(tmp_path, now=now),
        scorecard.build_scorecard(tmp_path, "2026-12-30"),
    ):
        row = card["modules"][name]
        assert (row["record_count"], row["freshness_status"]) == (300, "stale")
        assert row["last_refresh"] == "2026-12-18T20:00:00Z"


def test_initial_build_uses_catalogue_total_instead_of_scheduler_writes(tmp_path):
    folder = tmp_path / "data/modules/sodir"
    folder.mkdir(parents=True)
    (tmp_path / "data/catalog.yaml").write_text(
        "modules:\n  sodir:\n    datasets: [{row_count: 300}]\n"
    )
    (folder / "_metadata.json").write_text(
        json.dumps(dict(last_refresh="2026-12-29", record_count=30))
    )
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                last_success_ts="2026-12-29",
                records_updated=30,
                refresh_interval_days=1,
            )
        )
    )
    row = scorecard.build_scorecard(tmp_path, "2026-12-30")["modules"]["sodir"]
    assert row["record_count"] == 300
    assert row["refresh_interval_days"] == 1


def test_refresh_record_refuses_invalid_paths_and_module_ids(tmp_path):
    from datetime import timedelta

    import numpy as np

    save(tmp_path)
    for bad in (
        False,
        True,
        np.bool_(True),
        np.ma.masked,
        np.ma.array(1, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1),
        datetime(2027, 1, 1),
        np.datetime64("2027"),
        1j,
        "../bad",
    ):
        for index in range(4):
            args = [tmp_path, "metocean", tmp_path, "modules/metocean"]
            args[index] = bad
            with pytest.raises((TypeError, ValueError)):
                scorecard._refresh_record(*args)
        for reader in (scorecard.read_scorecard, scorecard.build_scorecard):
            with pytest.raises((TypeError, ValueError)):
                reader(bad)
            with pytest.raises((TypeError, ValueError)):
                reader(tmp_path, data_root=bad)
        with pytest.raises((TypeError, ValueError)):
            scorecard.read_scorecard(tmp_path, now=bad)
        with pytest.raises((TypeError, ValueError)):
            scorecard.build_scorecard(tmp_path, report_date=bad)


def test_apply_run_checks_arguments_and_inventory_counts():
    from datetime import timedelta

    import numpy as np

    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    row = dict(refresh_interval_days=1, record_count=300)
    table = dict(rows=100, columns=["id"])
    manifest = dict(last_success_ts="2026-12-29", tables={"a": table})
    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.ma.array(1, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2026, 12, 30),
        np.datetime64("2026"),
        1j,
        "../bad",
    ):
        for index in range(5):
            args = ["sodir", row.copy(), {}, manifest, now]
            args[index] = bad
            with pytest.raises((TypeError, ValueError)):
                scorecard._apply_run(*args)
        with pytest.raises((TypeError, ValueError)):
            scorecard._apply_run(
                "sodir", row.copy(), {}, dict(tables={"a": dict(rows=bad)}), now
            )
    table["rows"] = np.int32(100)
    scorecard._apply_run("sodir", row, {}, manifest, now)
    assert row["record_count"] == 100
    assert type(row["record_count"]) is int


@pytest.mark.parametrize(
    "name,total,interval,day",
    [("wind", 77_839, 92, "2027-03-21"), ("oil_price", 800, 31, "2027-01-19")],
)
def test_zero_checkout_count_keeps_saved_evidence_and_ages_it(
    tmp_path, name, total, interval, day
):
    save(
        tmp_path,
        name,
        last_refresh="2026-12-18",
        record_count=total,
        refresh_interval_days=interval,
    )
    folder = tmp_path / "data/modules" / name
    folder.mkdir(parents=True)
    (folder / "_metadata.json").write_text(
        json.dumps(dict(last_refresh="2026-12-30", record_count=0))
    )
    now = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    for card in (
        scorecard.read_scorecard(tmp_path, now=now),
        scorecard.build_scorecard(tmp_path, day),
    ):
        row = card["modules"][name]
        assert row["record_count"] == total
        assert row["last_refresh"] == "2026-12-18"
        assert row["freshness_status"] == "stale"


def test_newer_checkout_metadata_replaces_saved_run_for_both_readers(tmp_path):
    save(
        tmp_path,
        "oil_price",
        scheduler_last_success_ts="2026-12-18T20:00:00Z",
        record_count=800,
    )
    folder = tmp_path / "data/modules/oil_price"
    folder.mkdir(parents=True)
    for stamp, total, expected in [("2026-11-01", 700, 800), ("2027-03-01", 806, 806)]:
        (folder / "_metadata.json").write_text(
            json.dumps(dict(last_refresh=stamp, record_count=total))
        )
        now = datetime(2027, 3, 2, tzinfo=timezone.utc)
        for card in (
            scorecard.build_scorecard(tmp_path, "2027-03-02"),
            scorecard.read_scorecard(tmp_path, now=now),
        ):
            row = card["modules"]["oil_price"]
            assert row["record_count"] == expected
            if expected == 806:
                assert row["last_refresh"] == stamp
                assert row["scheduler_last_success_ts"] is None
                assert row["freshness_status"] == "fresh"


def test_manifest_inventory_owns_date_if_metadata_rollback_failed(tmp_path):
    save(tmp_path)
    folder = tmp_path / ".cache/public-sources/modules/bsee"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                status="success",
                last_success_ts="2026-12-19",
                tables={
                    "a": dict(rows=101, columns=["x"]),
                    "b": dict(rows=25, columns=["x"]),
                },
            )
        )
    )
    (folder / "_metadata.json").write_text(
        json.dumps(dict(last_refresh="2026-12-29", record_count=200))
    )
    row = scorecard.read_scorecard(
        tmp_path, now=datetime(2026, 12, 30, tzinfo=timezone.utc)
    )["modules"]["bsee"]
    assert (row["last_refresh"], row["record_count"], row["freshness_status"]) == (
        "2026-12-19",
        126,
        "stale",
    )
