"""Print a pytest-xdist worker count that fits the runner's memory.

``-n logical`` starts one worker per logical CPU. Each full-suite worker
imports every extra and holds about 0.9 GB, so on a self-hosted runner with
many CPUs and 31 GB of memory, 30-odd workers filled memory and swap and the
nightly run stalled until its job timeout (25 and 26 Dec 2026). This caps the
count at what the available memory can hold, and never goes above the CPU
count or below one worker.

Usage: ``pytest -n "$(python scripts/ci/xdist_workers.py)"``.
``WED_XDIST_GB_PER_WORKER`` overrides the per-worker budget (default 2 GiB:
the observed 0.9 GB plus coverage growth and other jobs on the same host).
"""

from __future__ import annotations

import math
import os
import sys
from decimal import Decimal
from pathlib import Path

DEFAULT_GB_PER_WORKER = 2.0
GIB = 1024**3


def available_memory_bytes(meminfo: Path = Path("/proc/meminfo")) -> int | None:
    """MemAvailable in bytes, or None when the file or field is missing."""
    try:
        text = meminfo.read_text(encoding="ascii")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return None


def worker_count(
    cpus: int, available_bytes: int | None, gb_per_worker: float | str
) -> int:
    """Workers that fit both the CPUs and the available memory, at least 1."""
    cpus = max(1, cpus)
    if available_bytes is None:
        return cpus
    # Preserve decimal thresholds such as 22 GiB / 2.2 GiB = 10 workers.
    budget_bytes = Decimal(str(gb_per_worker)) * GIB
    by_memory = int(available_bytes // budget_bytes)
    return max(1, min(cpus, by_memory))


def main() -> int:
    raw = os.environ.get("WED_XDIST_GB_PER_WORKER", str(DEFAULT_GB_PER_WORKER))
    try:
        gb = float(raw)
    except ValueError:
        gb = math.nan
    if not math.isfinite(gb) or gb <= 0:
        print("WED_XDIST_GB_PER_WORKER must be positive and finite", file=sys.stderr)
        return 2
    cpus = os.cpu_count() or 1
    available = available_memory_bytes()
    # Keep the original decimal digits after checking numeric syntax and range.
    count = worker_count(cpus, available, raw)
    avail_gb = "unknown" if available is None else f"{available / GIB:.1f}"
    print(
        f"xdist workers: {count} (cpus={cpus}, available={avail_gb} GiB, "
        f"budget={gb} GiB/worker)",
        file=sys.stderr,
    )
    print(count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
