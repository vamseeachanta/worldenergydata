"""Adapt existing synthetic fixtures to the generator's factory signatures."""

from tests.unit.bsee.fieldreserves_helpers import history_archive
from tests.unit.bsee.test_fieldreserves_mcp import RETRIEVED, _manifest
from worldenergydata.bsee.fieldreserves_loader import load_history


def reserves_files(directory):
    body = history_archive()
    (directory / "Hist.zip").write_bytes(body)
    _manifest(directory, body)


def reserves_history():
    return load_history(history_archive(), retrieved_utc=RETRIEVED)
