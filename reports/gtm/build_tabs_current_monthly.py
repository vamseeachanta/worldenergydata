"""Monthly near-surface current speed percentiles from public NDBC ADCP files (#427).

Input: NDBC historical ADCP archives ``<station>a<year>.txt.gz`` downloaded from
https://www.ndbc.noaa.gov/data/historical/adcp/. These are TABS buoys (Texas A&M
GERG for the Texas General Land Office), distributed by NOAA NDBC; their data terms
are not confirmed. The TABS buoys used here carry one current meter; bin 1
(``DEP01``) is 2 m deep.

Output (both retained in Git):
  - ``CURRENT_CSV``: one row per station and calendar month, pooled over years,
    with p50/p90 of the bin-1 speed in m/s (linear-interpolated percentiles),
    kept at 6 decimals so the report's mean is not rounded twice.
  - ``CURRENT_MANIFEST``: one row per source file with its URL, bytes and sha256.

Run:  python3 reports/gtm/build_tabs_current_monthly.py <dir-of-downloaded-files>
      [--refresh]

Without ``--refresh`` the files found must match the retained manifest by name
and sha256. Nothing is written unless the whole build succeeds.
"""

import csv
import gzip
import hashlib
import io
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
#: Decimals kept in CURRENT_CSV (1e-6 m/s; the report shows 2).
DECIMALS = 6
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
                "speed_p50_m_s": round(float(p50), DECIMALS),
                "speed_p90_m_s": round(float(p90), DECIMALS),
            }
        )
    return rows, manifest


def _read_manifest(rel):
    path = os.path.join(REPO_ROOT, rel)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {r["file"]: r["sha256"] for r in csv.DictReader(f)}


def check(rows, manifest, retained, refresh=False):
    """Raise ValueError unless rows exist and, without refresh, the files match."""
    if not rows or not manifest:
        raise ValueError("no station files or no station-month rows; nothing written")
    if refresh:
        return
    found = {m["file"]: m["sha256"] for m in manifest}
    if found != retained:
        missing = sorted(set(retained) - set(found))
        extra = sorted(set(found) - set(retained))
        changed = sorted(n for n in found if n in retained and found[n] != retained[n])
        raise ValueError(
            f"files differ from the retained manifest (missing {missing}, extra "
            f"{extra}, sha256 changed {changed}); pass --refresh to accept"
        )


def _text(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def main(argv):
    args = [a for a in argv[1:] if a != "--refresh"]
    if len(args) != 1:
        raise SystemExit("usage: build_tabs_current_monthly.py <dir> [--refresh]")
    rows, manifest = build(args[0])
    check(rows, manifest, _read_manifest(CURRENT_MANIFEST), "--refresh" in argv[1:])
    out = {CURRENT_CSV: _text(rows), CURRENT_MANIFEST: _text(manifest)}
    for rel, text in out.items():
        with open(os.path.join(REPO_ROOT, rel), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    print(f"{len(rows)} station-months from {len(manifest)} files")


if __name__ == "__main__":
    main(sys.argv)
