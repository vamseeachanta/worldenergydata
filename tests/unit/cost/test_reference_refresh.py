"""Offline tests for the reference-series refresh: ownership, validation, freshness."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost.timeseries import refresh as refresh_module
from worldenergydata.cost.timeseries.dataset import (
    read_timeseries_csv,
    write_timeseries_csv,
)
from worldenergydata.cost.timeseries.reference_series import (
    FRED_PAGE,
    REFERENCE_SERIES,
)
from worldenergydata.cost.timeseries.refresh import (
    MANIFEST_NAME,
    RefreshError,
    check_freshness,
    main,
    refresh,
)

CURATED = Path("data/modules/cost/curated/cost_component_timeseries.csv")
ACCESSED = date(2026, 11, 12)


def _monthly(first_year: int, last: date, level: float = 100.0):
    out = []
    year, month = first_year, 1
    while date(year, month, 1) <= last:
        out.append((date(year, month, 1), level + (year - first_year) + month / 100))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def _fetch(last: date = date(2026, 9, 1), level: float = 100.0):
    return lambda series_id: _monthly(1998, last, level)


def _owned(rows):
    urls = {FRED_PAGE.format(series_id=spec.series_id) for spec in REFERENCE_SERIES}
    return [row for row in rows if row.source_url in urls]


@pytest.fixture()
def held(tmp_path: Path) -> Path:
    """The held research rows only, so synthetic series have nothing to contradict."""
    path = tmp_path / "cost_component_timeseries.csv"
    rows = read_timeseries_csv(CURATED)
    write_timeseries_csv([row for row in rows if row not in _owned(rows)], path)
    return path


def test_refresh_replaces_only_owned_rows(held: Path) -> None:
    research_before = read_timeseries_csv(held)
    assert research_before and not _owned(research_before)
    result = refresh(held, ACCESSED, fetch=_fetch())
    after = read_timeseries_csv(held)
    research_after = [row for row in after if row not in _owned(after)]
    assert sorted(map(repr, research_after)) == sorted(map(repr, research_before))
    owned = _owned(after)
    assert len(owned) == result.reference_rows == 29 * len(REFERENCE_SERIES)
    assert {row.accessed_date for row in owned} == {ACCESSED}
    assert result.rows_written == len(after)


def test_refresh_is_idempotent_and_writes_manifest(held: Path) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    first = held.read_bytes()
    manifest_path = held.with_name(MANIFEST_NAME)
    manifest = manifest_path.read_text(encoding="utf-8")
    result = refresh(held, ACCESSED, fetch=_fetch())
    assert held.read_bytes() == first
    assert manifest_path.read_text(encoding="utf-8") == manifest
    assert result.revisions == ()
    entries = json.loads(manifest)["series"]
    assert [entry["series_id"] for entry in entries] == [
        spec.series_id for spec in REFERENCE_SERIES
    ]
    assert {entry["last_observation"] for entry in entries} == {"2026-09-01"}
    assert {entry["annual_rows"] for entry in entries} == {29}


def test_small_revision_is_reported_not_blocked(held: Path) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    result = refresh(held, ACCESSED, fetch=_fetch(level=100.5))
    assert any("2005" in line for line in result.revisions)


def test_large_complete_year_move_blocks_and_leaves_file(held: Path) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    snapshot = held.read_bytes()
    with pytest.raises(RefreshError, match="complete-year value moved"):
        refresh(held, ACCESSED, fetch=_fetch(level=200.0))
    assert held.read_bytes() == snapshot


def test_stale_source_blocks(held: Path) -> None:
    snapshot = held.read_bytes()
    with pytest.raises(RefreshError, match="newest observation"):
        refresh(held, ACCESSED, fetch=_fetch(last=date(2026, 5, 1)))
    assert held.read_bytes() == snapshot
    assert not held.with_name(MANIFEST_NAME).exists()


def test_lost_years_and_bad_values_block(held: Path) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    short = lambda series_id: _monthly(2001, date(2026, 9, 1), 103.0)
    with pytest.raises(RefreshError, match="held years missing"):
        refresh(held, ACCESSED, fetch=short)
    negative = lambda series_id: [
        (day, -value) for day, value in _monthly(1998, date(2026, 9, 1))
    ]
    with pytest.raises(RefreshError, match="non-positive"):
        refresh(held, ACCESSED, fetch=negative)


def test_check_freshness(held: Path) -> None:
    assert check_freshness(held, ACCESSED)[0].startswith("manifest not found")
    refresh(held, ACCESSED, fetch=_fetch())
    assert check_freshness(held, date(2026, 12, 1)) == []
    [problem] = check_freshness(held, date(2027, 2, 1))
    assert "retrieved 2026-11-12" in problem
    rows = read_timeseries_csv(held)
    write_timeseries_csv([row for row in rows if row is not _owned(rows)[0]], held)
    assert any("rows held" in line for line in check_freshness(held, ACCESSED))


def test_cli_check_reports_missing_manifest(held: Path, capsys) -> None:
    assert main(["--check", "--timeseries", str(held)]) == 1
    assert "STALE" in capsys.readouterr().err


def test_curated_snapshot_is_consistent_with_its_manifest() -> None:
    manifest = json.loads(CURATED.with_name(MANIFEST_NAME).read_text(encoding="utf-8"))
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    assert check_freshness(CURATED, retrieved) == []


def test_annual_values_match_independent_arithmetic(held: Path) -> None:
    """Fixture month m of year y is 100 + (y - 1998) + m/100."""
    refresh(held, ACCESSED, fetch=_fetch())
    owned = _owned(read_timeseries_csv(held))
    by_year: dict[int, set[float]] = {}
    for row in owned:
        by_year.setdefault(row.year, set()).add(row.value)
    assert by_year[1998] == {100.065}  # mean of 100.01 .. 100.12
    assert by_year[2026] == {128.05}  # January to September: 128.01 .. 128.09
    partial = {row.year for row in owned if "PARTIAL YEAR" in (row.notes or "")}
    assert partial == {2026}


def test_one_bad_month_blocks_before_averaging(held: Path) -> None:
    snapshot = held.read_bytes()

    def mixed(series_id: str):
        months = _monthly(1998, date(2026, 9, 1))
        months[-1] = (months[-1][0], -1.0)  # annual mean stays positive
        return months

    with pytest.raises(RefreshError, match="monthly observation at 2026-09-01"):
        refresh(held, ACCESSED, fetch=mixed)
    assert held.read_bytes() == snapshot
    assert not held.with_name(MANIFEST_NAME).exists()


def test_check_detects_edited_value_and_unit(held: Path) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    rows = read_timeseries_csv(held)
    target = next(
        row
        for row in rows
        if row.component.value == "index_ppi_drilling" and row.year == 2026
    )
    scaled = [
        row.model_copy(update={"value": row.value * 100}) if row is target else row
        for row in rows
    ]
    write_timeseries_csv(scaled, held)
    assert any("values or units" in line for line in check_freshness(held, ACCESSED))
    relabelled = [
        row.model_copy(update={"unit": "index_other"}) if row is target else row
        for row in rows
    ]
    write_timeseries_csv(relabelled, held)
    assert any("values or units" in line for line in check_freshness(held, ACCESSED))
    write_timeseries_csv(rows, held)
    assert check_freshness(held, ACCESSED) == []


def test_manifest_write_failure_restores_previous_pair(held: Path, monkeypatch) -> None:
    refresh(held, ACCESSED, fetch=_fetch())
    manifest_path = held.with_name(MANIFEST_NAME)
    csv_before, manifest_before = held.read_bytes(), manifest_path.read_bytes()
    real_replace = refresh_module.os.replace

    def failing_replace(source, destination):
        if Path(destination) == manifest_path:
            raise OSError("manifest write failed")
        return real_replace(source, destination)

    monkeypatch.setattr(refresh_module.os, "replace", failing_replace)
    with pytest.raises(OSError, match="manifest write failed"):
        refresh(held, date(2026, 11, 13), fetch=_fetch(level=100.5))
    monkeypatch.undo()
    assert held.read_bytes() == csv_before
    assert manifest_path.read_bytes() == manifest_before
    assert sorted(path.name for path in held.parent.iterdir()) == sorted(
        [held.name, MANIFEST_NAME]
    )
    assert check_freshness(held, ACCESSED) == []


def test_partial_fetch_cannot_reset_complete_year_baseline(held):
    spec = next(s for s in REFERENCE_SERIES if s.series_id == "PCU213111213111")
    # Synthetic months reproduce the 2013 drilling PPI means with and without December.
    months = [
        (
            day,
            value if day.year != 2013 else (446.4 if day.month == 12 else 4758.2 / 11),
        )
        for day, value in _fetch()(spec.series_id)
    ]
    refresh(held, ACCESSED, fetch=lambda _: months, specs=(spec,))
    [year] = [r for r in _owned(read_timeseries_csv(held)) if r.year == 2013]
    assert year.value == 433.7167
    baseline = held.read_bytes()
    manifest = held.with_name(MANIFEST_NAME).read_bytes()
    partial = [(d, v) for d, v in months if d != date(2013, 12, 1)]
    revised = [(d, v * 1.2 if d.year == 2013 else v) for d, v in months]
    for observations, reason in [(partial, "partial"), (revised, "value moved")]:
        with pytest.raises(RefreshError, match=reason):
            refresh(held, ACCESSED, fetch=lambda _: observations, specs=(spec,))
        assert held.read_bytes() == baseline
        assert held.with_name(MANIFEST_NAME).read_bytes() == manifest


def test_fetch_preserves_concurrent_research_edit(held):
    rows = read_timeseries_csv(held)
    rows[0] = rows[0].model_copy(update={"notes": "new research note"})

    def fetch(series):
        write_timeseries_csv(rows, held)
        return _fetch()(series)

    with pytest.raises(RefreshError, match="changed"):
        refresh(held, ACCESSED, fetch=fetch, specs=REFERENCE_SERIES[:1])
    assert read_timeseries_csv(held) == rows
    assert not held.with_name(MANIFEST_NAME).exists()


def test_refresh_refuses_unrecognized_spreadsheet_columns(held):
    with held.open(newline="", encoding="utf-8") as f:
        header, *rows = csv.reader(f)
    with held.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([*header, "REVIEW_NOTES"])
        writer.writerows([*row, "keep"] for row in rows)
    original = held.read_bytes()
    with pytest.raises(RefreshError, match="columns"):
        refresh(held, ACCESSED, fetch=_fetch())
    assert held.read_bytes() == original


@pytest.mark.parametrize(
    "key", ["unit", "retrieved_date", "series", "series_id", "annual_rows"]
)
def test_check_refuses_invalid_manifest(held, key, capsys):
    manifest = refresh(held, ACCESSED, fetch=_fetch()).manifest
    first = manifest["series"][0]
    if key == "unit":
        first[key] = "usd_per_bbl"
    else:
        del (manifest if key in manifest else first)[key]
    held.with_name(MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    assert check_freshness(held, ACCESSED)
    assert main(["--check", "--timeseries", str(held)]) == 1
    assert "invalid reference manifest" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["0", "-1", "NaN", "inf"])
def test_invalid_held_baseline_rejected(held, bad):
    refresh(held, ACCESSED, fetch=_fetch(), specs=REFERENCE_SERIES[:1])
    held.write_bytes(held.read_bytes().replace(b",100.065,", f",{bad},".encode(), 1))
    original = held.read_bytes()
    with pytest.raises(RefreshError, match="held"):
        refresh(held, ACCESSED, fetch=_fetch(), specs=REFERENCE_SERIES[:1])
    assert held.read_bytes() == original


# The fixture fetch holds 1998-01 to 2026-09: 29 annual rows, 345 months, and
# its newest observation is 72 days old at ACCESSED (2026-11-12).
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("last_observation", "2026-07-01"),  # 134 days before retrieval
        ("last_observation", "2025-09-01"),  # 28 years, 29 rows recorded
        ("first_observation", "2026-10-01"),  # after the last observation
        ("monthly_observations", 1),  # fewer than one per annual row
        ("monthly_observations", 28),
        ("monthly_observations", 29),
        ("monthly_observations", 344),
        ("last_observation", "2026-07-15"),
        ("monthly_observations", 346),  # more than the 345 months spanned
        ("annual_rows", 28),
        ("annual_rows", 30),
        ("monthly_observations", True),
        ("monthly_observations", float("nan")),
        ("monthly_observations", None),
        ("monthly_observations", 345.0),
        ("last_observation", "2026-09-15"),
        ("last_observation", "20260901"),
        ("last_observation", None),
        ("last_observation", True),
        ("first_observation", 199801),
        ("retrieved_date", "20261112"),
        ("retrieved_date", "2026-11-12T00:00"),
        ("retrieved_date", True),
        ("retrieved_date", None),
    ],
)
def test_check_refuses_impossible_observation_coverage(held, key, value, capsys):
    manifest = refresh(held, ACCESSED, fetch=_fetch()).manifest
    (manifest if key in manifest else manifest["series"][0])[key] = value
    held.with_name(MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    assert check_freshness(held, ACCESSED)
    assert main(["--check", "--timeseries", str(held)]) == 1
    assert "invalid reference manifest" in capsys.readouterr().err


def test_check_coverage_bounds(held):
    # Six observations in two partial years, with no pre-1998 history.
    months = _monthly(2025, date(2026, 3, 1))[-6:]
    today = date(2026, 4, 1)
    manifest = refresh(held, today, fetch=lambda _: months).manifest
    entry = manifest["series"][0]
    assert check_freshness(held, today) == []
    # The first year needs October to December. A November start cannot fit.
    entry.update(first_observation="2025-11-01", monthly_observations=5)
    held.with_name(MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    assert check_freshness(held, today)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("last_observation", "2025-11-01"),
        ("last_observation", "2026-10-01"),
        ("monthly_observations", 1),
        ("monthly_observations", 29),
        ("monthly_observations", 346),
        ("monthly_observations", 959),
    ],
)
def test_held_manifest_contradictions_rejected(tmp_path, key, value):
    """The annual CPI rows account for 346 observations, plus 1 to 612 earlier."""
    path = tmp_path / CURATED.name
    path.write_bytes(CURATED.read_bytes())
    manifest = json.loads(CURATED.with_name(MANIFEST_NAME).read_text("utf-8"))
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    assert (
        check_freshness(path, retrieved, manifest_path=CURATED.with_name(MANIFEST_NAME))
        == []
    )
    cpi = next(e for e in manifest["series"] if e["series_id"] == "CPIAUCSL")
    cpi[key] = value
    path.with_name(MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    problems = check_freshness(path, retrieved)
    assert problems and problems[0].startswith("invalid reference manifest")


def test_history_can_be_sparse_before_the_first_annual_row(tmp_path):
    manifest = json.loads(CURATED.with_name(MANIFEST_NAME).read_text("utf-8"))
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    cpi = next(e for e in manifest["series"] if e["series_id"] == "CPIAUCSL")
    path = tmp_path / MANIFEST_NAME
    for count in (347, 958):
        cpi["monthly_observations"] = count
        path.write_text(json.dumps(manifest), encoding="utf-8")
        assert check_freshness(CURATED, retrieved, np.int32(45), path) == []
    cpi["monthly_observations"] = 346
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert check_freshness(CURATED, retrieved, np.int32(45), path)


@pytest.mark.parametrize("bad", ["", "NaN", "12.0", "13", "0", "11", "True", "1j"])
def test_invalid_annual_month_counts_fail_closed(tmp_path, bad):
    held = tmp_path / CURATED.name
    held.write_text(
        CURATED.read_text().replace("mean of 12 monthly", f"mean of {bad} monthly", 1)
    )
    path = CURATED.with_name(MANIFEST_NAME)
    retrieved = date.fromisoformat(json.loads(path.read_text())["retrieved_date"])
    assert check_freshness(held, retrieved, manifest_path=path)


def test_check_handles_missing_coverage_column(held):
    refresh(held, ACCESSED, fetch=_fetch())
    with held.open(newline="") as stream:
        header, *rows = csv.reader(stream)
    assert header[-1] == "NOTES"
    with held.open("w", newline="") as stream:
        csv.writer(stream).writerows(row[:-1] for row in [header, *rows])
    assert main(["--check", "--timeseries", str(held)]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=3),
        np.timedelta64(45, "D"),
        np.datetime64("2026-12-18"),
        datetime(2026, 12, 18),
        1j,
        "45",
        -1,
        45.0,
    ],
)
def test_check_refuses_invalid_age_limit(bad):
    assert check_freshness(CURATED, date(2026, 12, 18), bad)


def test_check_rejects_invalid_paths_dates_and_specs():
    today = date(2026, 12, 18)
    for bad in (
        False,
        np.bool_(False),
        np.ma.masked,
        np.int32(0),
        float("nan"),
        timedelta(0),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-18"),
        datetime(2026, 12, 18),
        1j,
        "bad",
    ):
        assert check_freshness(bad, today)
        assert check_freshness(CURATED, bad)
        assert check_freshness(CURATED, today, manifest_path=bad)
        assert check_freshness(CURATED, today, specs=bad)
    assert check_freshness(None, today)
    assert check_freshness(CURATED, None)
    assert check_freshness(CURATED, today, specs=None)


def test_manifest_years_must_be_the_held_years(held):
    # The held digest alone cannot establish coverage. Change the held year
    # and repin the digest while keeping the declared dates and counts.
    months = [(date(2025, 12, 1), 100.0), (date(2026, 1, 1), 101.0)]
    today = date(2026, 3, 1)
    manifest = refresh(held, today, fetch=lambda _: months).manifest
    rows = read_timeseries_csv(held)
    url = manifest["series"][0]["source_url"]
    for i, row in enumerate(rows):
        if row.source_url == url and row.year == 2025:
            rows[i] = row.model_copy(update={"year": 2024})
    write_timeseries_csv(rows, held)
    manifest["series"][0]["annual_rows_sha256"] = refresh_module._rows_digest(
        [r for r in rows if r.source_url == url]
    )
    held.with_name(MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    assert any("held years" in p for p in check_freshness(held, today))
