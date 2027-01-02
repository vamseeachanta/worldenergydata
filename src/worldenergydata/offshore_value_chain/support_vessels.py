"""Offshore support vessels by fleet, and the fleet counts they are held to.

``FLEET`` is the company whose public list names the vessel. Most lists do not
say which vessels are owned, chartered in or managed; see ``OWNERSHIP``::

    from worldenergydata.offshore_value_chain import support_vessels
    support_vessels.coverage()
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

CURATED = (
    Path(__file__).resolve().parents[3] / "data/modules/offshore_value_chain/curated"
)


def load_vessels() -> pd.DataFrame:
    """One row per vessel. IMO numbers are text, blank when none was found."""
    return pd.read_csv(
        CURATED / "support_vessels.csv", encoding="utf-8", dtype={"IMO_NUMBER": str}
    )


def load_counts() -> pd.DataFrame:
    """The fleet count each company reports, with its date."""
    return pd.read_csv(CURATED / "support_fleet_counts.csv", encoding="utf-8")


def coverage() -> pd.DataFrame:
    """Vessels listed against vessels reported; ``GAP`` is reported minus listed."""
    table = load_counts()[["FLEET", "REPORTED_COUNT", "AS_OF"]].copy()
    listed = load_vessels()["FLEET"].value_counts()
    table["LISTED_COUNT"] = table["FLEET"].map(listed).fillna(0).astype(int)
    table["GAP"] = table["REPORTED_COUNT"] - table["LISTED_COUNT"]
    return table


def imo_is_valid(number: object) -> bool:
    """True when the seventh digit of an IMO number matches its check sum."""
    if not isinstance(number, str):
        return False
    if len(number) != 7 or not (number.isascii() and number.isdigit()):
        return False
    total = sum(int(digit) * weight for digit, weight in zip(number, range(7, 1, -1)))
    return total % 10 == int(number[6])
