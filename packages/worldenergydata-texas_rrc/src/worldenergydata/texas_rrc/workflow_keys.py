"""Keys of the offline (``data.source: csv``) Texas RRC workflow file (#2506).

A misspelled key was accepted without a message. The engine checks the top
level on the file as read, before it merges configuration and command-line
options, and checks the sections before it calls ``TexasRRC.router``.
Inputs for the live RRC sources are not checked.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from worldenergydata.common.config_keys import refuse_unknown_keys

TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "data",
    "data_types",
    "analysis",
    "texas_rrc",
}
_DATA = {"source", "files"}
_ANALYSIS = {"enabled", "types", "aggregation", "filters"}


def is_csv_workflow(cfg: Mapping[str, Any]) -> bool:
    """Return True for the offline csv workflow."""
    data = cfg.get("data")
    return isinstance(data, Mapping) and data.get("source") == "csv"


def check_csv_section_keys(cfg: Mapping[str, Any]) -> None:
    """Refuse an unknown key in ``data`` or ``analysis`` of a csv workflow."""
    if not is_csv_workflow(cfg):
        return
    refuse_unknown_keys(cfg.get("data"), _DATA, "texas_rrc data")
    refuse_unknown_keys(cfg.get("analysis"), _ANALYSIS, "texas_rrc analysis")
