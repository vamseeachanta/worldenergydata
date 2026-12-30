"""Availability of offshore reference data withheld from public distribution."""

from pathlib import Path
from typing import NoReturn

from worldenergydata.field_development.catalog_validation_common import require
from worldenergydata.field_development.site_environment import _has_text

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data/modules/offshore_assets/curated"
WITHHELD_DATASETS = (
    "country_centroids.csv",
    "coverage_summary.csv",
    "drilling_rigs.csv",
    "fields.csv",
    "host_facilities.csv",
    "jackups.csv",
    "production_facilities.csv",
    "bsee_field_crosswalk.csv",
    "subseaiq_hosts.csv",
    "subseaiq_bsee_block_crosswalk.csv",
)
WITHHELD_REASON = "held privately pending redistribution-terms review"


class DatasetUnavailableError(RuntimeError):
    """A requested bundled dataset is withheld from public distribution."""


def load_withheld_dataset(name: str) -> NoReturn:
    """Explain why a withdrawn dataset cannot be loaded, including jackups."""
    if name not in WITHHELD_DATASETS:
        raise ValueError(f"Unknown withheld dataset: {name}")
    raise DatasetUnavailableError(
        f"The {name} data set is {WITHHELD_REASON}. "
        "No bundled data is available. Independently sourced inputs require "
        "their own provenance and redistribution clearance."
    )


def require_available_source(path: str | Path) -> Path:
    """Reject a bundled legacy path even if a stale copy has been restored.

    Accept a Path or nonblank string without NUL characters.
    An explicit external input remains readable for private use or independently
    sourced collections. Its path does not establish redistribution permission.
    """
    require(
        isinstance(path, (str, Path))
        and _has_text(str(path))
        and "\x00" not in str(path),
        "expected a nonblank source path",
    )
    path = Path(path)
    withheld = [(CURATED / name).resolve() for name in WITHHELD_DATASETS]
    # Reject stale copies of the withdrawn companion to the public field list.
    withheld.append((CURATED / "world_facilities_2014.csv").resolve())
    withheld.extend(
        (ROOT / name).resolve()
        for name in (
            "data/modules/facility_specs/curated/fpso_basic_info.csv",
            "data/modules/facility_specs/curated/fpso_riser_info.csv",
            "data/modules/facility_specs/curated/semisub_basic_info.csv",
            "data/modules/facility_specs/curated/semisub_riser_info.csv",
            "data/modules/facility_specs/curated/spar_basic_info.csv",
            "data/modules/facility_specs/curated/spar_riser_info.csv",
            "data/modules/facility_specs/curated/tlp_basic_info.csv",
            "data/modules/bsee/atlas/2023/field_attribution.json",
            "reports/field-atlas/_roster.json",
            "reports/field-atlas/_atlas_feed.json",
            "reports/decommissioning/regional_liability.csv",
            "reports/field_development/bsee_matched/_summary.json",
        )
    )
    if path.resolve() in withheld:
        raise DatasetUnavailableError(
            f"The {path.name} data set is {WITHHELD_REASON}. "
            "No bundled data is available; use independently sourced inputs."
        )
    return path
