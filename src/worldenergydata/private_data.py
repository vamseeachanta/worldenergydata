"""Locate privately held offshore asset data at read time."""

import csv
import os
from pathlib import Path


class PrivateDataMissing(FileNotFoundError):
    """The selected offshore catalog is missing or contains only a notice."""


def offshore_assets_dir() -> Path:
    """Return the selected dataset directory after checking the fields CSV."""
    direct = os.environ.get("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR")
    root = os.environ.get("WORLDENERGYDATA_PRIVATE_DATA_DIR")
    if direct:
        directory = Path(direct)
    elif root:
        directory = Path(root) / "offshore_assets"
    else:
        directory = Path(__file__).resolve().parents[2] / "data/modules/offshore_assets"

    fields = directory / "curated" / "fields.csv"
    if fields.is_file():
        try:
            with fields.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                header = next(reader, [])
                first_row = next(reader, None)
                if "FIELD_NAME" in header and first_row is None:
                    return directory  # A header-only catalog has zero fields.
                if (
                    header
                    and all(header)
                    and not header[0].lstrip().startswith("#")
                    and (len(header) > 1 or header == ["FIELD_NAME"])
                    and first_row is not None
                    and len(first_row) == len(header)
                ):
                    return directory
        except (FileNotFoundError, UnicodeDecodeError, csv.Error):
            pass
    raise PrivateDataMissing(
        "Offshore asset data is held privately. A valid curated/fields.csv is required. "
        "Set WORLDENERGYDATA_OFFSHORE_ASSETS_DIR to the dataset directory or "
        "WORLDENERGYDATA_PRIVATE_DATA_DIR to its parent."
    )
