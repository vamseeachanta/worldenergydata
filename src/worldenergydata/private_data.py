"""Locate privately held offshore asset data at read time."""

import csv
import os
from pathlib import Path


class PrivateDataMissing(FileNotFoundError):
    """A selected private input is missing or contains only a notice."""


#: Where the FDAS V30 workbook set sits inside the private llm-wiki-fdas repository.
FDAS_V30_IN_WIKI = Path("sources/worldenergydata/FDAS_V30")
#: Repository-relative path the set had before it moved. Frozen manifests and
#: provenance records keep it as an identifier; nothing reads it.
FDAS_V30_LEGACY_PATH = "docs/modules/bsee/analysis/production/FDAS_V30"


def fdas_v30_dir() -> Path:
    """Return the FDAS V30 workbook folder, held in the private llm-wiki-fdas repository.

    ``FDAS_V30_DIR`` names the folder directly. Otherwise it is
    ``sources/worldenergydata/FDAS_V30`` under ``LLM_WIKI_FDAS_DIR``, which defaults
    to an ``llm-wiki-fdas`` checkout beside this repository. The folder may be absent
    (public CI has no copy); callers check before reading.
    """
    direct = os.environ.get("FDAS_V30_DIR")
    if direct:
        return Path(direct)
    wiki = os.environ.get("LLM_WIKI_FDAS_DIR")
    if wiki:
        return Path(wiki) / FDAS_V30_IN_WIKI
    return (
        Path(__file__).resolve().parents[2].parent / "llm-wiki-fdas" / FDAS_V30_IN_WIKI
    )


def fdas_v30_path(path: str | Path) -> Path:
    """Map a path under the old in-repository V30 folder to its private location.

    Configuration files still name inputs by the old repository-relative path;
    anything else is returned unchanged.
    """
    text = str(path).replace("\\", "/")
    prefix = FDAS_V30_LEGACY_PATH + "/"
    if text.startswith(prefix):
        return fdas_v30_dir() / text[len(prefix) :]
    return Path(path)


def resolve_input(root: str | Path, relative: str | Path) -> Path:
    """``root / relative``, or the private copy of a V30 file that is not under root.

    Modules that record inputs by repository-relative path keep that path as the
    identifier; only the read goes to the private llm-wiki-fdas copy. A missing
    private file raises PrivateDataMissing with configuration guidance.
    """
    candidate = Path(root) / relative
    if not candidate.exists():
        mapped = fdas_v30_path(relative)
        if mapped != Path(relative):
            if not mapped.is_file():
                raise PrivateDataMissing(
                    "Private V30 input is unavailable. Set FDAS_V30_DIR to the "
                    "workbook directory or LLM_WIKI_FDAS_DIR to the private checkout."
                )
            return mapped
    return candidate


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
