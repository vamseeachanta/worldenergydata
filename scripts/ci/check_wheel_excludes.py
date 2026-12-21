"""Check that built wheels leave out paths their packages decided not to ship.

Each entry maps a wheel distribution name (as in the wheel file name) to the
installed path prefixes that must not appear in it, with the issue that made
the decision. The package's pyproject.toml states the same decision.

Usage: python scripts/ci/check_wheel_excludes.py WHEEL [WHEEL ...]
"""

from __future__ import annotations

import sys
from pathlib import Path
from zipfile import ZipFile

# Distribution name -> (excluded path prefixes, reason).
EXCLUDED = {
    "worldenergydata_marine_safety": (
        ("worldenergydata/marine_safety/docs/",),
        "#2446: assessment documents are read in the repository, not when installed",
    ),
}


def check_wheel(path: Path) -> list[str]:
    """Return one message per excluded file found in the wheel at ``path``."""
    distribution = path.name.split("-", 1)[0]
    if distribution not in EXCLUDED:
        return []
    prefixes, reason = EXCLUDED[distribution]
    with ZipFile(path) as wheel:
        names = wheel.namelist()
    return [
        f"{path.name}: {name} is shipped but excluded ({reason})"
        for name in names
        if name.startswith(prefixes)
    ]


def main(argv: list[str]) -> int:
    if not argv:
        print("check_wheel_excludes: no wheels given", file=sys.stderr)
        return 2
    wheels = [Path(arg) for arg in argv]
    checked = [w for w in wheels if w.name.split("-", 1)[0] in EXCLUDED]
    errors = [message for wheel in wheels for message in check_wheel(wheel)]
    for message in errors:
        print(message, file=sys.stderr)
    missing = set(EXCLUDED) - {w.name.split("-", 1)[0] for w in checked}
    for distribution in sorted(missing):
        print(
            f"check_wheel_excludes: no wheel for {distribution} was given",
            file=sys.stderr,
        )
    if errors or missing:
        return 1
    print(f"check_wheel_excludes: {len(checked)} wheel(s) leave out excluded paths")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
