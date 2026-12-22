"""Packaged synthetic county records, independent of live provider routing."""

import json
from importlib.resources import files
from pathlib import Path


def county_fixture_count() -> int | None:
    """Return the packaged example size, or None if the resource is absent."""
    path = files(__package__).joinpath("county_records_v1.json")
    # A file linked from a checkout would not travel with the package.
    if isinstance(path, Path) and (path.is_symlink() or path.parent.is_symlink()):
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
