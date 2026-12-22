"""Refuse workflow configuration keys that a router does not read (#2506).

A misspelled key used to be accepted without a message: ``cashflow.discount_rat``
left the NPV at the 0.10 default. A router names the keys it reads; any other
key is refused with the allowed names.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def refuse_unknown_keys(
    mapping: Mapping[str, Any] | None,
    allowed: Iterable[str],
    where: str,
) -> None:
    """Raise ValueError naming every key of *mapping* outside *allowed*."""
    if not mapping:
        return
    allowed = set(allowed)
    unknown = sorted(str(key) for key in mapping if key not in allowed)
    if unknown:
        raise ValueError(
            f"{where}: unknown key(s) {', '.join(unknown)}; "
            f"allowed: {', '.join(sorted(allowed))}"
        )


# Sections that the engine and assetutilities read for every workflow (#2506).
# ``meta.basename`` selects the router; ``meta.label`` names the outputs.
META_KEYS = frozenset({"basename", "label"})
# ``file_management.output_directory`` sets the result folder. ``flag: true``
# only lists input files that no worldenergydata router reads; it is refused.
FILE_MANAGEMENT_KEYS = frozenset({"flag", "output_directory"})
# ``default.log_level`` sets logging; ``default.config.overwrite.output`` keeps
# output names free of a time stamp.
DEFAULT_KEYS = frozenset({"log_level", "config"})
DEFAULT_CONFIG_KEYS = frozenset({"overwrite"})
DEFAULT_OVERWRITE_KEYS = frozenset({"output"})


def refuse_file_management_flag(cfg: Mapping[str, Any] | None) -> None:
    """Refuse ``file_management.flag: true`` with a message (#2506).

    assetutilities then lists the files of ``file_management.input_directory``
    into ``file_management.input_files``. No worldenergydata router reads that
    list, and without ``input_directory`` and ``filename`` the listing stopped
    with ``KeyError: 'input_directory'``, which did not name the key.
    """
    section = (cfg or {}).get("file_management")
    if isinstance(section, Mapping) and section.get("flag"):
        raise ValueError(
            "file_management.flag is true, but no worldenergydata workflow reads "
            "the input-file list it builds; set file_management.flag to false or "
            "remove it"
        )


def refuse_analysis_flag_false(
    analysis: Mapping[str, Any] | None,
    where: str,
) -> None:
    """Refuse ``analysis.flag: false`` where the analysis is the only step (#2506).

    The pipeline_safety and marine_safety routers wrote every output whatever
    the flag said. A workflow whose only step is the analysis cannot honour
    ``false``, so it is refused; ``true`` or no flag runs the analysis.
    """
    if isinstance(analysis, Mapping) and "flag" in analysis and not analysis["flag"]:
        raise ValueError(
            f"{where}: analysis.flag is false, but the analysis is this workflow's "
            "only step and would still write its outputs; set analysis.flag to "
            "true or remove it"
        )


def refuse_unknown_common_keys(
    cfg: Mapping[str, Any] | None,
    where: str,
    meta_keys: Iterable[str] = META_KEYS,
) -> None:
    """Refuse unknown keys in ``meta``, ``file_management`` and ``default``."""
    cfg = cfg or {}
    refuse_unknown_keys(_section(cfg, "meta"), meta_keys, f"{where} meta")
    refuse_unknown_keys(
        _section(cfg, "file_management"),
        FILE_MANAGEMENT_KEYS,
        f"{where} file_management",
    )
    default = _section(cfg, "default")
    refuse_unknown_keys(default, DEFAULT_KEYS, f"{where} default")
    config = _section(default, "config")
    refuse_unknown_keys(config, DEFAULT_CONFIG_KEYS, f"{where} default.config")
    refuse_unknown_keys(
        _section(config, "overwrite"),
        DEFAULT_OVERWRITE_KEYS,
        f"{where} default.config.overwrite",
    )


def _section(cfg: Mapping[str, Any] | None, key: str) -> Mapping[str, Any] | None:
    value = (cfg or {}).get(key)
    return value if isinstance(value, Mapping) else None
