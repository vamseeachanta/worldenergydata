"""International country-level oil production from EIA INTL series.

EIA series format: INTL.57-1-{country_code}-TBPD.A
  (annual, thousand barrels per day)

This module ships built-in mock data for 25 countries (year 2023 estimates)
so tests run without any live API access. For live data, use EIAApiClient
with the INTL series IDs.

Reference: EIA International Energy Statistics
https://www.eia.gov/international/data/world

Units. The INTL series above publish annual production in thousand barrels
per day ("TBPD" in the series ID). ``production_kbd`` keeps that unit,
``COUNTRY_UNITS`` is the one definition, and every loaded frame carries it as
``frame.attrs["units"]``.

Built-in estimates. ``MOCK_COUNTRY_PRODUCTION`` records its provenance on
every row: ``source``, ``source_revision``, ``retrieved``, ``value_status``
(published, inferred or unknown, as AGENTS.md defines) and a footnote. The
repository records no EIA revision or retrieval date for these numbers, so
each is marked ``unknown`` and must not be used as a published EIA value
(#1605). The values are unchanged.
"""

import logging
from typing import Any, ClassVar, Dict, List, Optional

import pandas as pd

from ..production._inputs import parse_label, parse_quantity

logger = logging.getLogger(__name__)

# Unit of each quantity column (see the module docstring for the EIA source).
COUNTRY_UNITS: Dict[str, str] = {"production_kbd": "thousand bbl/d"}

# Status of a value, as AGENTS.md defines it.
VALUE_STATUSES = ("published", "inferred", "unknown")

# Provenance of every built-in estimate. The module has always named EIA
# International Energy Statistics, but no revision, retrieval date or table
# was recorded, so the numbers cannot be traced to a published release.
_UNCONFIRMED_ESTIMATE: Dict[str, str] = {
    "unit": COUNTRY_UNITS["production_kbd"],
    "source": "unknown",
    "source_revision": "unknown",
    "retrieved": "unknown",
    "value_status": "unknown",
    "note": (
        "Approximate 2023 estimate shipped as test data. The module names "
        "EIA International Energy Statistics, but no source table, revision "
        "or retrieval date was recorded; not confirmed against a published "
        "value."
    ),
}


# Top crude + condensate producers (kbd, approximate 2023 estimates)
# Named source: EIA International Energy Statistics (revision not recorded)
TOP_PRODUCERS: List[str] = [
    "United States",
    "Saudi Arabia",
    "Russia",
    "Canada",
    "Iraq",
    "China",
    "UAE",
    "Brazil",
    "Iran",
    "Kuwait",
    "Norway",
    "Mexico",
    "Kazakhstan",
    "Libya",
    "Nigeria",
    "Venezuela",
    "Algeria",
    "Angola",
    "Oman",
    "UK",
]

# Built-in mock data for 25 countries (2023 annual, kbd). Provenance unknown:
# see _UNCONFIRMED_ESTIMATE.
MOCK_COUNTRY_PRODUCTION: List[Dict[str, Any]] = [
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "United States",
        "year": 2023,
        "production_kbd": 12900,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Saudi Arabia",
        "year": 2023,
        "production_kbd": 11900,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Russia",
        "year": 2023,
        "production_kbd": 10800,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Canada",
        "year": 2023,
        "production_kbd": 5600,
    },
    {**_UNCONFIRMED_ESTIMATE, "country": "Iraq", "year": 2023, "production_kbd": 4400},
    {**_UNCONFIRMED_ESTIMATE, "country": "China", "year": 2023, "production_kbd": 4200},
    {**_UNCONFIRMED_ESTIMATE, "country": "UAE", "year": 2023, "production_kbd": 4000},
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Brazil",
        "year": 2023,
        "production_kbd": 3700,
    },
    {**_UNCONFIRMED_ESTIMATE, "country": "Iran", "year": 2023, "production_kbd": 3400},
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Kuwait",
        "year": 2023,
        "production_kbd": 2700,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Norway",
        "year": 2023,
        "production_kbd": 1900,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Mexico",
        "year": 2023,
        "production_kbd": 1900,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Kazakhstan",
        "year": 2023,
        "production_kbd": 1900,
    },
    {**_UNCONFIRMED_ESTIMATE, "country": "Libya", "year": 2023, "production_kbd": 1200},
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Nigeria",
        "year": 2023,
        "production_kbd": 1200,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Venezuela",
        "year": 2023,
        "production_kbd": 800,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Algeria",
        "year": 2023,
        "production_kbd": 1000,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Angola",
        "year": 2023,
        "production_kbd": 1100,
    },
    {**_UNCONFIRMED_ESTIMATE, "country": "Oman", "year": 2023, "production_kbd": 1000},
    {**_UNCONFIRMED_ESTIMATE, "country": "UK", "year": 2023, "production_kbd": 700},
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Ecuador",
        "year": 2023,
        "production_kbd": 480,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Malaysia",
        "year": 2023,
        "production_kbd": 560,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Argentina",
        "year": 2023,
        "production_kbd": 640,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Colombia",
        "year": 2023,
        "production_kbd": 750,
    },
    {
        **_UNCONFIRMED_ESTIMATE,
        "country": "Azerbaijan",
        "year": 2023,
        "production_kbd": 680,
    },
]


class CountryProductionLoader:
    """Load and query EIA international country production data."""

    _REQUIRED_COLS = ["country", "year", "production_kbd"]
    UNITS: ClassVar[Dict[str, str]] = COUNTRY_UNITS

    def load(self, records: List[Dict[str, Any]]) -> pd.DataFrame:
        """Convert country production records to normalised DataFrame.

        Args:
            records: List of dicts with 'country', 'year',
                     'production_kbd' keys.

        Returns:
            DataFrame with columns: country, year, production_kbd. The unit
            is in ``attrs["units"]`` (``COUNTRY_UNITS``), and the distinct
            ``value_status`` labels the records supply, sorted, are in
            ``attrs["value_status"]`` (empty when none is supplied).
            Empty DataFrame (same columns) if records is empty. A production
            figure that is absent or null stays unknown (NaN), not zero.

        Raises:
            ValueError: A country or year is missing, or the production is
                negative, infinite or not a number.
        """
        rows = []
        for rec in records:
            year = rec.get("year")
            if year is None:
                raise ValueError("Invalid year None: expected a calendar year")
            rows.append(
                {
                    "country": parse_label(rec, "country"),
                    "year": int(year),
                    "production_kbd": parse_quantity(rec, "production_kbd"),
                }
            )

        frame = pd.DataFrame(rows, columns=self._REQUIRED_COLS)
        frame.attrs["units"] = dict(self.UNITS)
        frame.attrs["value_status"] = sorted(
            {rec["value_status"] for rec in records if rec.get("value_status")}
        )
        return frame

    def filter_country(self, df: pd.DataFrame, country: str) -> pd.DataFrame:
        """Return rows for a specific country (exact match)."""
        return df[df["country"] == country].copy()

    def filter_year(self, df: pd.DataFrame, year: int) -> pd.DataFrame:
        """Return rows for a specific year."""
        return df[df["year"] == year].copy()

    def top_producers(
        self,
        df: pd.DataFrame,
        n: int = 10,
        year: Optional[int] = None,
    ) -> pd.DataFrame:
        """Return top N producing countries sorted by production_kbd descending.

        Args:
            df: Normalised production DataFrame.
            n: Number of top producers to return.
            year: If given, filter to that year first.

        Returns:
            DataFrame with top N rows, sorted descending by production_kbd.
        """
        if df.empty:
            return df.copy()

        filtered = df if year is None else self.filter_year(df, year)
        # Take per-country max if multiple years present
        aggregated = (
            filtered.groupby("country")["production_kbd"]
            .max()
            .reset_index()
            .sort_values("production_kbd", ascending=False)
            .head(n)
            .reset_index(drop=True)
        )
        return aggregated
