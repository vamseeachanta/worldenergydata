"""The dated JSON is evidence of a run, not a live status cache."""

import json
from datetime import datetime, timezone

import pytest

from scripts.audit import data_freshness_scorecard as scorecard


def save(root, **fields):
    (root / "data").mkdir()
    row = dict(
        freshness_status="fresh",
        last_refresh="2026-12-18T20:00:00Z",
        record_count=123,
        refresh_interval_days=7,
    )
    row.update(fields)
    (root / "data/freshness-scorecard.json").write_text(
        json.dumps({"modules": {"bsee": row}})
    )
    (root / "module-manifest.yaml").write_text("modules:\n- id: bsee\n")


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
                records_updated=126,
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
                records_updated=120,
            )
        )
    )
    now = datetime(2026, 12, 29, tzinfo=timezone.utc)
    row = scorecard.read_scorecard(tmp_path, now=now)["modules"]["bsee"]
    assert (row["freshness_status"], row["record_count"]) == ("stale", 120)
    rebuilt = scorecard.build_scorecard(tmp_path, "2026-12-29")["modules"]["bsee"]
    assert (rebuilt["freshness_status"], rebuilt["record_count"]) == ("stale", 120)
