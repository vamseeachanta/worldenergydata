"""Refuse workflow configuration keys that a router does not read (#2506).

A misspelled key used to be accepted without a message: ``cashflow.discount_rat``
left the NPV at the 0.10 default. A router names the keys it reads; any other
key is refused with the allowed names.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def _engine_key(key: Any) -> bool:
    """Keys the engine and assetutilities add at the top level.

    ``Analysis`` and ``_config_dir_path`` come from configuration. The engine
    also merges command-line options (``--no-cov`` under pytest) as keys with
    hyphens; workflow keys use underscores.
    """
    return isinstance(key, str) and (
        key[:1].isupper() or key.startswith("_") or "-" in key
    )


def refuse_unknown_keys(
    mapping: Mapping[str, Any] | None,
    allowed: Iterable[str],
    where: str,
    *,
    engine_keys: bool = False,
) -> None:
    """Raise ValueError naming every key of *mapping* outside *allowed*.

    With ``engine_keys`` the keys the engine adds at the top level are allowed.
    """
    if not mapping:
        return
    allowed = set(allowed)
    unknown = sorted(
        str(key)
        for key in mapping
        if key not in allowed and not (engine_keys and _engine_key(key))
    )
    if unknown:
        raise ValueError(
            f"{where}: unknown key(s) {', '.join(unknown)}; "
            f"allowed: {', '.join(sorted(allowed))}"
        )
