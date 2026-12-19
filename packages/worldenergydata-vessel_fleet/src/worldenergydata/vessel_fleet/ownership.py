"""Current drilling-rig owners, after company mergers and rig sales.

Spec sheets and scraped fleet pages name the owner on the day they were read.
``data/rig_ownership_events.yml`` records the sourced deals since then, and this
module applies them::

    from worldenergydata.vessel_fleet import ownership
    fleet = ownership.apply_ownership(fleet)             # owners today
    fleet = ownership.apply_ownership(fleet, "2026-06-30")  # owners on a date
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Union
from urllib.parse import urlparse

import pandas as pd
import yaml

EVENTS_PATH = Path(__file__).resolve().parent / "data" / "rig_ownership_events.yml"


def _key(value: Any) -> str:
    """Case- and spacing-insensitive match key; owners also drop a final dot."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.upper().split()).rstrip(".")


def _validate(document: dict[str, Any]) -> None:
    if document.get("schema_version") != 1:
        raise ValueError("Unsupported ownership schema version")
    seen: set[str] = set()
    for event in document.get("events") or []:
        label = event.get("id")
        if not label or label in seen:
            raise ValueError(f"Missing or repeated ownership event id: {label!r}")
        seen.add(label)
        date.fromisoformat(event["closed"])
        url = urlparse(event.get("source_url") or "")
        if url.scheme != "https" or not url.netloc:
            raise ValueError(f"{label}: source_url must be https")
        if not event.get("from_owner") or not event.get("to_owner"):
            raise ValueError(f"{label}: from_owner and to_owner are required")
        rigs = event.get("rigs") or []
        if bool(rigs) == bool(event.get("all_rigs")):
            raise ValueError(f"{label}: give either rigs or all_rigs")
        kept = {_key(name) for name in event.get("not_transferred") or {}}
        if kept & {_key(name) for name in rigs}:
            raise ValueError(f"{label}: a rig is both moved and not transferred")


@lru_cache(maxsize=1)
def _owner_labels() -> dict[str, str]:
    document = yaml.safe_load(EVENTS_PATH.read_text(encoding="utf-8"))
    return {_key(old): new for old, new in document.get("owner_labels", {}).items()}


@lru_cache(maxsize=8)
def load_ownership_events(path: Path = EVENTS_PATH) -> tuple[dict[str, Any], ...]:
    """Validated ownership events, oldest first."""
    document = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    _validate(document)
    return tuple(sorted(document["events"], key=lambda event: event["closed"]))


def current_owner(
    rig_name: Optional[str],
    owner: Optional[str],
    as_of: Optional[Union[str, date]] = None,
) -> Optional[str]:
    """Owner after every deal closed on or before ``as_of`` (default: all)."""
    cutoff = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    rig = _key(rig_name)
    for event in load_ownership_events():
        if cutoff and date.fromisoformat(event["closed"]) > cutoff:
            break
        if _key(owner) not in {_key(name) for name in event["from_owner"]}:
            continue
        if rig in {_key(name) for name in event.get("not_transferred") or {}}:
            continue
        if event.get("all_rigs") or rig in {_key(name) for name in event["rigs"]}:
            owner = event["to_owner"]
    return _owner_labels().get(_key(owner), owner)


def apply_ownership(
    fleet: pd.DataFrame, as_of: Optional[Union[str, date]] = None
) -> pd.DataFrame:
    """Copy of ``fleet`` with ``OWNER`` brought up to date.

    Blank owners stay blank: a rig name alone does not establish an owner.
    """
    result = fleet.copy()
    if "OWNER" not in result.columns:
        return result
    result["OWNER"] = [
        current_owner(name, owner, as_of) if isinstance(owner, str) else owner
        for name, owner in zip(result["VESSEL_NAME"], result["OWNER"])
    ]
    return result
