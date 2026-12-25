"""Monthly near-surface current speed percentiles from public NDBC ADCP files (#427).

Input: NDBC historical ADCP archives ``<station>a<year>.txt.gz`` downloaded from
https://www.ndbc.noaa.gov/data/historical/adcp/ (NOAA data, public domain). The
TABS buoys used here carry one current meter; bin 1 (``DEP01``) is 2 m deep.

Output (both retained in Git):
  - ``CURRENT_CSV``: one row per station and calendar month, pooled over years,
    with p50/p90 of the bin-1 speed in m/s (linear-interpolated percentiles).
  - ``CURRENT_MANIFEST``: one row per source file with its URL, bytes and sha256.

Run:  python3 reports/gtm/build_tabs_current_monthly.py <dir-of-downloaded-files>
"""

import csv
import gzip
import hashlib
import math
import os
import re
import sys

import numpy as np

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CURRENT_CSV = "data/modules/metocean/ndbc_tabs_current_monthly.csv"
CURRENT_MANIFEST = "data/modules/metocean/ndbc_tabs_current_manifest.csv"
URL = "https://www.ndbc.noaa.gov/data/historical/adcp/{name}"
STATIONS = ("42049", "42050", "42051")
MISSING_SPEED = 999.0
#: A station-month needs this many valid readings (about 15 days at 30 min).
MIN_VALID = 720
_NAME = re.compile(r"^(\d{5})a(\d{4})\.txt\.gz$")


def parse_file(path):
    """Yield (month, depth_m, speed_m_s) for each valid bin-1 reading."""
    with gzip.open(path, "rt", encoding="ascii") as f:
        for n, line in enumerate(f, 1):
            if line.startswith("#") or not line.strip():
                continue
            parts = line.split()
            if len(parts) < 8:
                raise ValueError(f"{path}:{n}: fewer than 8 fields")
            month, depth, speed = int(parts[1]), float(parts[5]), float(parts[7])
            if not 1 <= month <= 12:
                raise ValueError(f"{path}:{n}: month {month} out of range")
            if speed == MISSING_SPEED:
                continue
            if not math.isfinite(speed) or speed < 0:
                raise ValueError(f"{path}:{n}: speed {parts[7]!r} invalid")
            yield month, depth, speed / 100.0


def build(src_dir):
    """Return (monthly rows, manifest rows) for the STATIONS files in src_dir."""
    samples, years, manifest = {}, {}, []
    for name in sorted(os.listdir(src_dir)):
        m = _NAME.match(name)
        if not m or m.group(1) not in STATIONS:
            continue
        stn, year = m.groups()
        path = os.path.join(src_dir, name)
        with open(path, "rb") as f:
            raw = f.read()
        valid = 0
        for month, depth, speed in parse_file(path):
            if depth != 2.0:
                raise ValueError(f"{name}: bin-1 depth {depth} m, expected 2.0 m")
            samples.setdefault((stn, month), []).append(speed)
            years.setdefault((stn, month), set()).add(year)
            valid += 1
        manifest.append(
            {
                "file": name,
                "url": URL.format(name=name),
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "valid_readings": valid,
            }
        )
    rows = []
    for (stn, month), vals in sorted(samples.items()):
        if len(vals) < MIN_VALID:
            continue
        p50, p90 = np.percentile(np.asarray(vals), [50, 90])
        rows.append(
            {
                "station_id": stn,
                "month": month,
                "depth_m": 2.0,
                "valid_readings": len(vals),
                "contributing_years": len(years[(stn, month)]),
                "speed_p50_m_s": round(float(p50), 3),
                "speed_p90_m_s": round(float(p90), 3),
            }
        )
    return rows, manifest


def _write(rel, rows):
    with open(os.path.join(REPO_ROOT, rel), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv):
    rows, manifest = build(argv[1])
    _write(CURRENT_CSV, rows)
    _write(CURRENT_MANIFEST, manifest)
    print(f"{len(rows)} station-months from {len(manifest)} files")


if __name__ == "__main__":
    main(sys.argv)
