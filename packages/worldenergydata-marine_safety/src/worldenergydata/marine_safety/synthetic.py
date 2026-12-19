"""Recognise invented sample incidents and keep them out of reports.

The demonstration incidents under ``data/modules/marine_safety/synthetic/`` were
written by hand to exercise the report tools. None of them happened. They are
marked three ways so that a copy is still recognisable:

* the folder is named ``synthetic``;
* each file name starts with ``synthetic_``;
* each row carries ``data_status = synthetic`` in its first column.

A report builder or database loader calls :func:`refuse_synthetic` on every
input path before reading it (see issue #2344).
"""

from __future__ import annotations

import csv
from pathlib import Path

SYNTHETIC_DIR_NAME = "synthetic"
SYNTHETIC_PREFIX = "synthetic_"
STATUS_COLUMN = "data_status"
SYNTHETIC_STATUS = "synthetic"


class SyntheticDataError(ValueError):
    """Raised when invented sample data is offered as evidence."""


def _row_marked_synthetic(path: Path) -> bool:
    if not path.is_file() or path.suffix.lower() != ".csv":
        return False
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or STATUS_COLUMN not in reader.fieldnames:
            return False
        for row in reader:
            if (row.get(STATUS_COLUMN) or "").strip().lower() == SYNTHETIC_STATUS:
                return True
    return False


def is_synthetic(path: str | Path) -> bool:
    """Return True for a path named, placed or labelled as synthetic."""
    path = Path(path)
    if path.name.lower().startswith(SYNTHETIC_PREFIX):
        return True
    if any(part.lower() == SYNTHETIC_DIR_NAME for part in path.parts):
        return True
    return _row_marked_synthetic(path)


def refuse_synthetic(path: str | Path) -> Path:
    """Raise :class:`SyntheticDataError` if *path* holds invented sample data."""
    path = Path(path)
    if is_synthetic(path):
        raise SyntheticDataError(
            f"{path} is invented sample data (synthetic), not incident records; "
            "a report cannot be built from it (issue #2344)"
        )
    return path
