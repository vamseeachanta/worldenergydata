"""Offline tests for the committed oil price refresh."""

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "eia"))

import refresh_prices  # noqa: E402


def test_equal_series_pass():
    prices = {"2026-10": 102.07, "2026-11": 89.38}
    assert refresh_prices.compare_wti(dict(prices), prices) == []


def test_old_month_rounded_by_eia_is_reported():
    assert refresh_prices.compare_wti({"2021-08": 67.73}, {"2021-08": 67.7}) == [
        "2021-08"
    ]


@pytest.mark.parametrize(
    "mirror,eia",
    [
        ({"2026-10": 102.07}, {"2026-10": 102.1}),  # recent: to the cent
        ({"2021-08": 67.83}, {"2021-08": 67.7}),  # more than rounding
        ({"2021-08": 67.73}, {"2021-08": 67.71}),  # EIA figure is not rounded
        ({"2026-10": 102.07}, {"2026-10": 102.07, "2026-11": 89.38}),  # missing
    ],
)
def test_disagreement_is_refused(mirror, eia):
    with pytest.raises(ValueError):
        refresh_prices.compare_wti(mirror, eia)


def test_raw_directory_must_be_outside_the_checkout():
    with pytest.raises(ValueError, match="outside"):
        refresh_prices.refresh(ROOT / "data")


def test_committed_price_table_matches_its_metadata():
    content = refresh_prices.PRICE_TABLE.read_bytes()
    metadata = json.loads((refresh_prices.PRICE_DIR / "_metadata.json").read_text())
    rows = list(csv.DictReader(content.decode().splitlines()))
    assert hashlib.sha256(content).hexdigest() == metadata["sha256"]
    assert len(rows) == metadata["record_count"]
    keys = [(r["frequency"], r["period"]) for r in rows]
    assert len(set(keys)) == len(keys)
    assert all(float(r["usd_per_bbl"]) > 0 for r in rows)
    for frequency, latest in metadata["latest_period"].items():
        assert max(p for f, p in keys if f == frequency) == latest
