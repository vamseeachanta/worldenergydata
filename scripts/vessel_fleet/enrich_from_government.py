#!/usr/bin/env python3
"""Download vessel fleet data from government and rig count sources.

Each source is tried, whatever happens to the others. The exit status is 0 only
when every source was downloaded and saved, so a caller can tell a failed
refresh from a complete one. Files from an earlier run are left in place.

Usage:
    python scripts/vessel_fleet/enrich_from_government.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Callable

import pandas as pd

_SCRIPT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from worldenergydata.vessel_fleet.collectors.baker_hughes_collector import (  # noqa: E402
    BakerHughesCollector,
)
from worldenergydata.vessel_fleet.collectors.boem_collector import (  # noqa: E402
    BOEMCollector,
)
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

_DATA_DIR = _PROJECT_ROOT / "data" / "modules" / "vessel_fleet" / "raw"


def _refresh(
    label: str, download: Callable[[], pd.DataFrame], folder: str, filename: str
) -> bool:
    """Download one source and save it. Return False when nothing was saved."""
    logger.info("Downloading %s...", label)
    try:
        frame = download()
        if frame.empty:
            # The collectors log a download error and return an empty table.
            logger.error("%s: no rows were downloaded, nothing saved", label)
            return False
        ParquetStore(base_dir=_DATA_DIR / folder).save(
            frame.to_dict(orient="records"), filename=filename
        )
    except Exception as exc:
        logger.error("%s: refresh failed: %s", label, exc)
        return False
    logger.info("%s: saved %d rows", label, len(frame))
    return True


def main() -> int:
    boem = BOEMCollector()
    rigs = BakerHughesCollector()
    sources = (
        (
            "BOEM platform structures",
            boem.download_platform_structures,
            "boem",
            "platform_structures.parquet",
        ),
        (
            "Baker Hughes North America rig count",
            rigs.download_na_rig_count,
            "baker_hughes",
            "na_rig_count.parquet",
        ),
        (
            "Baker Hughes international rig count",
            rigs.download_international_rig_count,
            "baker_hughes",
            "international_rig_count.parquet",
        ),
    )
    failed = [source[0] for source in sources if not _refresh(*source)]
    if failed:
        logger.error(
            "%d of %d sources were not refreshed: %s",
            len(failed),
            len(sources),
            ", ".join(failed),
        )
        return 1
    logger.info("All %d sources refreshed", len(sources))
    return 0


if __name__ == "__main__":
    sys.exit(main())
