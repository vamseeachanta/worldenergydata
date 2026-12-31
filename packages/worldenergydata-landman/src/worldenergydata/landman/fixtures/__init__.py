"""Packaged synthetic county records, independent of live provider routing."""

import json
from importlib.resources import files
from pathlib import Path

from worldenergydata.common.paths import is_link


def county_fixture_count() -> int | None:
    """Return the packaged example size, or None if the resource is absent."""
    path = files(__package__).joinpath("county_records_v1.json")
    # A file linked from a checkout would not travel with the package (#928).
    if isinstance(path, Path):
        package_dirs = path.parents[: len(__package__.split("."))]
        if is_link(path) or any(is_link(parent) for parent in package_dirs):
            return None
    if not path.is_file():
        return None
    example = json.loads(path.read_bytes())
    if (
        not isinstance(example, dict)
        or example.get("mode") != "fixture-only"
        or not isinstance(example.get("records"), list)
        or not example["records"]
    ):
        raise ValueError("Invalid synthetic county fixture")
    return len(example["records"])
