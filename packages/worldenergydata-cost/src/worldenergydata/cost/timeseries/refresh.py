"""
ABOUTME: Monthly refresh and offline check of the public reference series (CPI, PPI, oil price).
ABOUTME: Replaces only the rows fetched from FRED; hand-cited research rows are never rewritten.

Run from the repository root::

    python -m worldenergydata.cost.timeseries.refresh            # fetch and rewrite
    python -m worldenergydata.cost.timeseries.refresh --check    # offline check

The refresh owns exactly the rows whose ``SOURCE_URL`` is the FRED page of a
series pinned in ``reference_series.REFERENCE_SERIES``. Every other row is
written back unchanged. A manifest beside the CSV records, per series, the
retrieval date, the first and last monthly observation and a digest of the
fetched observations, so freshness can be checked without network access.

Validation runs before anything is written. A failed validation leaves the
curated file and the manifest untouched.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from worldenergydata.cost.timeseries.dataset import (
    TIMESERIES_CSV,
    read_timeseries_csv,
    write_timeseries_csv,
)
from worldenergydata.cost.timeseries.reference_series import (
    FRED_PAGE,
    REFERENCE_SERIES,
    ReferenceSeriesSpec,
    build_reference_observations,
    fetch_fred_series,
)
from worldenergydata.cost.timeseries.schema import CostObservation, csv_header

__all__ = [
    "MANIFEST_NAME",
    "RefreshError",
    "RefreshResult",
    "check_freshness",
    "merge_reference_rows",
    "refresh",
    "validate_reference_rows",
]

MANIFEST_NAME = "reference_series.manifest.json"
START_YEAR = 1998
#: BLS and EIA publish each month about one month in arrears; allow two missed
#: releases before the newest observation counts as stale.
MAX_OBSERVATION_LAG_DAYS = 120
#: A complete calendar year that moves by more than this is treated as a
#: rebased or redefined series, not a routine statistical revision.
MAX_COMPLETE_YEAR_REVISION = 0.05
_CURATED = Path("data/modules/cost/curated")

Fetch = Callable[[str], list[tuple[date, float]]]


class RefreshError(ValueError):
    """The fetched series failed validation; nothing was written."""


@dataclass(frozen=True)
class RefreshResult:
    rows_written: int
    reference_rows: int
    revisions: tuple[str, ...]
    manifest: dict


def _owned_urls(specs: Sequence[ReferenceSeriesSpec]) -> dict[str, ReferenceSeriesSpec]:
    return {FRED_PAGE.format(series_id=spec.series_id): spec for spec in specs}


def _is_owned(row: CostObservation, owned: dict[str, ReferenceSeriesSpec]) -> bool:
    spec = owned.get(row.source_url or "")
    return spec is not None and row.component == spec.component


def merge_reference_rows(
    existing: Sequence[CostObservation],
    fetched: Sequence[CostObservation],
    specs: Sequence[ReferenceSeriesSpec] = REFERENCE_SERIES,
) -> list[CostObservation]:
    """Return ``existing`` with every refresh-owned row replaced by ``fetched``."""
    owned = _owned_urls(specs)
    stray = [row for row in fetched if not _is_owned(row, owned)]
    if stray:
        raise RefreshError("fetched rows include a series the refresh does not own")
    return [row for row in existing if not _is_owned(row, owned)] + list(fetched)


def _complete_year(row: CostObservation) -> bool:
    return "PARTIAL YEAR" not in (row.notes or "")


def validate_reference_rows(
    existing: Sequence[CostObservation],
    fetched: Sequence[CostObservation],
    monthly: dict[str, list[tuple[date, float]]],
    accessed_date: date,
    specs: Sequence[ReferenceSeriesSpec] = REFERENCE_SERIES,
) -> tuple[str, ...]:
    """Validate a fetch against the held rows; return routine revisions found.

    Raises ``RefreshError`` when a series is missing, has a gap in its years,
    holds a non-finite or non-positive value, has lost a year that was held,
    is stale, or has a complete year that moved by more than
    ``MAX_COMPLETE_YEAR_REVISION``.
    """
    owned = _owned_urls(specs)
    problems: list[str] = []
    revisions: list[str] = []
    for url, spec in owned.items():
        name = spec.series_id
        new = {row.year: row for row in fetched if row.source_url == url}
        old = {
            row.year: row
            for row in existing
            if row.source_url == url and row.component == spec.component
        }
        if not new:
            problems.append(f"{name}: no rows fetched")
            continue
        years = sorted(new)
        if years != list(range(years[0], years[-1] + 1)):
            problems.append(f"{name}: gap in fetched years")
        if any(
            row.value is None or not math.isfinite(row.value) or row.value <= 0
            for row in new.values()
        ):
            problems.append(f"{name}: non-finite or non-positive value")
            continue
        lost = sorted(set(old) - set(new))
        if lost:
            problems.append(f"{name}: held years missing from fetch: {lost}")
        observations = monthly.get(name) or []
        if not observations:
            problems.append(f"{name}: no monthly observations recorded")
        else:
            lag = (accessed_date - max(day for day, _ in observations)).days
            if lag > MAX_OBSERVATION_LAG_DAYS:
                problems.append(
                    f"{name}: newest observation is {lag} days old "
                    f"(limit {MAX_OBSERVATION_LAG_DAYS})"
                )
        for year in sorted(set(old) & set(new)):
            before, after = old[year], new[year]
            if (
                before.value is None
                or not math.isfinite(before.value)
                or before.value <= 0
            ):
                problems.append(f"{name} {year}: non-finite or non-positive held value")
                continue
            if not _complete_year(before):
                continue
            if not _complete_year(after):
                problems.append(f"{name} {year}: complete year became partial")
                continue
            change = after.value / before.value - 1.0
            if abs(change) > MAX_COMPLETE_YEAR_REVISION:
                problems.append(
                    f"{name} {year}: complete-year value moved {change:+.1%} "
                    f"({before.value} to {after.value})"
                )
            elif before.value != after.value:
                revisions.append(
                    f"{name} {year}: {before.value} to {after.value} ({change:+.2%})"
                )
    if problems:
        shown = "; ".join(problems[:5])
        more = f"; and {len(problems) - 5} more" if len(problems) > 5 else ""
        raise RefreshError(shown + more)
    return tuple(revisions)


def _rows_digest(rows: Sequence[CostObservation]) -> str:
    """Digest of the held annual rows of one series: year, value and unit."""
    payload = "".join(
        f"{row.year},{row.value!r},{row.unit}\n"
        for row in sorted(rows, key=lambda row: row.year)
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _validate_monthly(series_id: str, observations: list[tuple[date, float]]) -> None:
    """Every monthly observation must be finite and positive before averaging."""
    bad = [
        day.isoformat()
        for day, value in observations
        if not math.isfinite(value) or value <= 0
    ]
    if bad:
        raise RefreshError(
            f"{series_id}: non-finite or non-positive monthly observation at "
            f"{', '.join(bad[:3])}"
            + (f" and {len(bad) - 3} more" if len(bad) > 3 else "")
        )


_MANIFEST_METADATA = {
    "schema": "cost_reference_series_manifest.v1",
    "start_year": START_YEAR,
    "reduction": "calendar-year arithmetic mean of monthly observations",
}


def _series_metadata(spec: ReferenceSeriesSpec) -> dict:
    return {
        "series_id": spec.series_id,
        "component": spec.component.value,
        "title": spec.title,
        "publisher": spec.publisher,
        "source_url": FRED_PAGE.format(series_id=spec.series_id),
        "unit": spec.unit,
    }


def _manifest(
    fetched: Sequence[CostObservation],
    monthly: dict[str, list[tuple[date, float]]],
    accessed_date: date,
    specs: Sequence[ReferenceSeriesSpec],
) -> dict:
    series = []
    for spec in specs:
        observations = sorted(monthly[spec.series_id])
        payload = "".join(
            f"{day.isoformat()},{value!r}\n" for day, value in observations
        )
        url = FRED_PAGE.format(series_id=spec.series_id)
        series.append(
            {
                **_series_metadata(spec),
                "first_observation": observations[0][0].isoformat(),
                "last_observation": observations[-1][0].isoformat(),
                "monthly_observations": len(observations),
                "annual_rows": sum(row.source_url == url for row in fetched),
                "annual_rows_sha256": _rows_digest(
                    [row for row in fetched if row.source_url == url]
                ),
                "observations_sha256": hashlib.sha256(payload.encode()).hexdigest(),
            }
        )
    return {
        **_MANIFEST_METADATA,
        "retrieved_date": accessed_date.isoformat(),
        "series": series,
    }


def _stage_json(payload: dict, path: Path) -> Path:
    """Write the manifest beside its destination and return the staged path."""
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
    ) as handle:
        handle.write(text)
    return Path(handle.name)


def _replace_pair(
    staged_csv: Path,
    csv_path: Path,
    staged_manifest: Path,
    manifest_path: Path,
    previous: bytes,
) -> None:
    """Replace the CSV and its manifest together; restore the CSV on failure."""
    if csv_path.read_bytes() != previous:
        raise RefreshError("source CSV changed during refresh")
    os.replace(staged_csv, csv_path)
    try:
        os.replace(staged_manifest, manifest_path)
    except BaseException:
        csv_path.write_bytes(previous)
        raise


def refresh(
    timeseries_path: Path,
    accessed_date: date,
    fetch: Fetch = fetch_fred_series,
    specs: Sequence[ReferenceSeriesSpec] = REFERENCE_SERIES,
    manifest_path: Path | None = None,
) -> RefreshResult:
    """Fetch every pinned series, validate, then rewrite the CSV and manifest."""
    monthly: dict[str, list[tuple[date, float]]] = {}

    def recording_fetch(series_id: str) -> list[tuple[date, float]]:
        observations = list(fetch(series_id))
        _validate_monthly(series_id, observations)
        monthly[series_id] = observations
        return observations

    previous = timeseries_path.read_bytes()
    reader = csv.reader(io.StringIO(previous.decode("utf-8"), newline=""))
    header = next(reader, [])
    if sorted(header) != sorted(csv_header()) or any(
        len(row) != len(header) for row in reader if row
    ):
        raise RefreshError("unexpected time-series columns")
    existing = read_timeseries_csv(timeseries_path)
    fetched = build_reference_observations(
        accessed_date=accessed_date,
        start_year=START_YEAR,
        specs=tuple(specs),
        fetch=recording_fetch,
    )
    revisions = validate_reference_rows(
        existing, fetched, monthly, accessed_date, specs
    )
    merged = merge_reference_rows(existing, fetched, specs)
    manifest = _manifest(fetched, monthly, accessed_date, specs)

    target_manifest = manifest_path or timeseries_path.with_name(MANIFEST_NAME)
    with tempfile.NamedTemporaryFile(
        dir=timeseries_path.parent, delete=False
    ) as handle:
        staged = Path(handle.name)
    staged_manifest: Path | None = None
    try:
        written = write_timeseries_csv(merged, staged)
        read_timeseries_csv(staged)  # the staged file must pass the row contract
        staged_manifest = _stage_json(manifest, target_manifest)
        _replace_pair(
            staged, timeseries_path, staged_manifest, target_manifest, previous
        )
    finally:
        staged.unlink(missing_ok=True)
        if staged_manifest is not None:
            staged_manifest.unlink(missing_ok=True)
    return RefreshResult(written, len(fetched), revisions, manifest)


def _read_manifest(
    path: Path, specs: Sequence[ReferenceSeriesSpec]
) -> tuple[date, dict]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or not _MANIFEST_METADATA.items() <= manifest.items()
    ):
        raise ValueError("unexpected schema, start year or reduction")
    retrieved_text = manifest["retrieved_date"]
    if not isinstance(retrieved_text, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}", retrieved_text
    ):
        raise ValueError(f"invalid retrieved_date {retrieved_text!r}")
    retrieved = date.fromisoformat(retrieved_text)
    entries = manifest["series"]
    if not isinstance(entries, list):
        raise ValueError("series must be a list")
    recorded = {entry["series_id"]: entry for entry in entries}
    if len(recorded) != len(entries) or set(recorded) != {s.series_id for s in specs}:
        raise ValueError("expected each pinned series exactly once")
    for spec in specs:
        entry = recorded[spec.series_id]
        for key, value in _series_metadata(spec).items():
            if entry.get(key) != value:
                raise ValueError(f"{spec.series_id}: incorrect {key}")
        for key in ("annual_rows", "monthly_observations"):
            if type(entry[key]) is not int or entry[key] <= 0:
                raise ValueError(f"{spec.series_id}: invalid {key}")
        for key in ("annual_rows_sha256", "observations_sha256"):
            if not re.fullmatch("[0-9a-f]{64}", entry[key]):
                raise ValueError(f"{spec.series_id}: invalid {key}")
        for key in ("first_observation", "last_observation"):
            # FRED dates each monthly observation on the first of its month.
            if not isinstance(entry[key], str) or not re.fullmatch(
                r"\d{4}-\d{2}-01", entry[key]
            ):
                raise ValueError(f"{spec.series_id}: invalid {key}")
        first = date.fromisoformat(entry["first_observation"])
        last = date.fromisoformat(entry["last_observation"])
        if not first <= last <= retrieved:
            raise ValueError(f"{spec.series_id}: inconsistent observation dates")
        lag = (retrieved - last).days
        if lag > MAX_OBSERVATION_LAG_DAYS:
            raise ValueError(
                f"{spec.series_id}: last observation {lag} days before retrieval "
                f"(limit {MAX_OBSERVATION_LAG_DAYS})"
            )
        months = (last.year - first.year) * 12 + last.month - first.month + 1
        years = last.year - max(first.year, START_YEAR) + 1
        if entry["annual_rows"] != years:
            raise ValueError(
                f"{spec.series_id}: {entry['annual_rows']} annual rows recorded, "
                f"observations {first.isoformat()} to {last.isoformat()} give {years}"
            )
        if not years <= entry["monthly_observations"] <= months:
            raise ValueError(
                f"{spec.series_id}: {entry['monthly_observations']} monthly "
                f"observations recorded; expected {years} to {months}"
            )
    return retrieved, recorded


def check_freshness(
    timeseries_path: Path,
    today: date,
    max_age_days: int = 45,
    manifest_path: Path | None = None,
    specs: Sequence[ReferenceSeriesSpec] = REFERENCE_SERIES,
) -> list[str]:
    """Check Path inputs for a nonempty sequence of reference series.

    Use a calendar date and a nonnegative Python or NumPy integer day limit.
    Only the optional manifest path may be None (use the CSV's sibling).
    """
    if not isinstance(timeseries_path, Path) or (
        manifest_path is not None and not isinstance(manifest_path, Path)
    ):
        return ["expected Path for time series and manifest"]
    if type(today) is not datetime.date:
        return ["expected a calendar date for today"]
    if isinstance(max_age_days, np.integer) and max_age_days.dtype.kind in "iu":
        max_age_days = int(max_age_days)
    if type(max_age_days) is not int or max_age_days < 0:
        return ["expected a nonnegative integer for max_age_days"]
    if (
        not isinstance(specs, Sequence)
        or not specs
        or not all(isinstance(spec, ReferenceSeriesSpec) for spec in specs)
    ):
        return ["expected reference series specifications"]
    path = manifest_path or timeseries_path.with_name(MANIFEST_NAME)
    if not path.exists():
        return [f"manifest not found: {path.name}; run the refresh"]
    try:
        retrieved, recorded = _read_manifest(path, specs)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        return [f"invalid reference manifest: {exc}"]
    problems: list[str] = []
    age = (today - retrieved).days
    if age > max_age_days:
        problems.append(
            f"reference series retrieved {retrieved.isoformat()}, {age} days ago "
            f"(limit {max_age_days})"
        )
    try:
        rows = read_timeseries_csv(timeseries_path)
    except (KeyError, OSError, TypeError, ValueError, csv.Error) as exc:
        return [f"invalid reference CSV: {exc}"]
    for spec in specs:
        entry = recorded[spec.series_id]
        url = FRED_PAGE.format(series_id=spec.series_id)
        held = [
            row
            for row in rows
            if row.source_url == url and row.component == spec.component
        ]
        if len(held) != entry["annual_rows"]:
            problems.append(
                f"{spec.series_id}: {len(held)} rows held, manifest records "
                f"{entry['annual_rows']}"
            )
        if any(row.accessed_date != retrieved for row in held):
            problems.append(f"{spec.series_id}: row access date differs from manifest")
        if _rows_digest(held) != entry.get("annual_rows_sha256"):
            problems.append(
                f"{spec.series_id}: held years, values or units differ from manifest"
            )
        # Annual rows retain the sample count in both the note and the quote.
        # Only observations before START_YEAR are absent from those counts.
        first = date.fromisoformat(entry["first_observation"])
        last = date.fromisoformat(entry["last_observation"])
        expected_years = range(max(START_YEAR, first.year), last.year + 1)
        if sorted(row.year for row in held) != list(expected_years):
            problems.append(f"invalid reference manifest: {spec.series_id}: held years differ")
            continue
        prior_months = max(0, (START_YEAR - first.year) * 12 + 1 - first.month)
        represented = 0
        prefix = f"invalid reference manifest: {spec.series_id}"
        for row in held:
            match = re.match(
                r"Calendar-year mean of ([1-9]|1[0-2]) monthly observations\.",
                row.notes or "",
            )
            if not match:
                problems.append(f"{prefix}: missing or invalid month count for {row.year}")
                break
            count = int(match[1])
            start = first.month if row.year == first.year else 1
            end = last.month if row.year == last.year else 12
            if (
                count > end - start + 1
                or (first.year == last.year and first != last and count < 2)
                or _complete_year(row) != (count == 12)
                or f"({count} monthly obs)" not in (row.quoted_text or "")
            ):
                problems.append(f"{prefix}: inconsistent monthly coverage for {row.year}")
                break
            represented += count
        else:
            # If the series began before the table, its first observation
            # must exist, but intervening months can be missing.
            minimum = represented + int(prior_months > 0)
            maximum = represented + prior_months
            if not minimum <= entry["monthly_observations"] <= maximum:
                problems.append(
                    f"{prefix}: {entry['monthly_observations']} monthly observations "
                    f"recorded, held rows require {minimum} to {maximum}"
                )
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--timeseries", type=Path, default=_CURATED / TIMESERIES_CSV)
    parser.add_argument("--check", action="store_true", help="offline check only")
    parser.add_argument("--max-age-days", type=int, default=45)
    args = parser.parse_args(argv)
    today = date.today()
    if args.check:
        problems = check_freshness(args.timeseries, today, args.max_age_days)
        for problem in problems:
            print(f"STALE: {problem}", file=sys.stderr)
        if not problems:
            print("reference series: current")
        return 1 if problems else 0
    try:
        result = refresh(args.timeseries, today)
    except (RefreshError, RuntimeError, OSError) as exc:
        print(f"refresh failed, nothing written: {exc}", file=sys.stderr)
        return 2
    for revision in result.revisions:
        print(f"revised: {revision}")
    print(
        f"reference rows: {result.reference_rows}; rows written: {result.rows_written}; "
        f"retrieved {result.manifest['retrieved_date']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
