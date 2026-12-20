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
