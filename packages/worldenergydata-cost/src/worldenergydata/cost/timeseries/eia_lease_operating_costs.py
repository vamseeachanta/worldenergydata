"""
ABOUTME: EIA Gulf of Mexico platform direct annual operating costs as #844 OPEX rows.
ABOUTME: Workbook Table 5 of "Oil and Gas Lease Equipment and Operating Costs 1994 Through 2009".

Source (EIA, fetched 26 Dec 2026)
---------------------------------
* Report page: https://www.eia.gov/naturalgas/archive/cost_indices_equipment_production/current/coststudy.html
  (released 28 Sep 2010; next release: discontinued).
* Workbook: coststudy.xls on the same path (1,803,264 bytes, sha256
  52ae0b40...26f93288 on 26 Dec 2026), sheet "Table 5", "Summary of
  Direct Annual Operating Costs and Composite Indices per Platform - Gulf of
  Mexico (10,500-Foot True Vertical Depth Wells)", dollars (current).
* EIA prints dollars for 1976 and 2006-2009 only; 1994-2005 are given as an
  index (1976=100), which is not held here.

Reuse terms
-----------
* EIA, "Copyrights and Reuse" (https://www.eia.gov/about/copyrights_reuse.php):
  EIA publications are in the public domain; reuse should acknowledge the
  source with the publication date, here "Source: U.S. Energy Information
  Administration (Sep 2010)".

Our interpretation (inference, not EIA's words)
-----------------------------------------------
* The rows go under ``opex_fixed``. EIA gives one direct annual operating
  cost per model platform; it does not split fixed and variable costs. The
  NOTES column says so on every row.
* The values are costs of EIA's representative model platforms (12 or 18
  slots, 100 to 600 ft water depth), not survey averages of real platforms,
  so ``figure_type`` is left blank. They are shelf platforms, not deepwater.
* The workbook's detailed Table G1 (12-slot, 100 ft) prints a total row of
  9,341,300 / 9,007,400 / 9,216,600 dollars for 2006 / 2007 / 2008. Its
  component lines sum to the Table 5 values held here (8,191,600 /
  8,240,900 / 8,833,400), and so does the G1 index (666.3 / 670.3 / 718.5
  on 1976 = 1,229,400). The printed G1 total row is therefore not used.
"""

from __future__ import annotations

from datetime import date

from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    CostObservation,
    DevelopmentSystemBand,
    DisclosureConfidence,
    PriceBasis,
    Provenance,
    SourcePriority,
)

__all__ = [
    "ACCESSED",
    "PLATFORMS",
    "TABLE5_DOLLARS",
    "build_eia_platform_opex_observations",
]

#: Date the EIA report page and workbook were fetched.
ACCESSED = date(2026, 12, 26)

_URL = "https://www.eia.gov/naturalgas/archive/cost_indices_equipment_production/current/coststudy.xls"
_TITLE = (
    "EIA, Oil and Gas Lease Equipment and Operating Costs 1994 Through 2009, "
    "Table 5: Summary of Direct Annual Operating Costs and Composite Indices "
    "per Platform - Gulf of Mexico (10,500-Foot True Vertical Depth Wells)"
)
_NOTES = (
    "EIA representative model platform, Gulf of Mexico shelf, 10,500 ft TVD "
    "wells; direct annual operating cost per platform (labor, transportation, "
    "workover, supplies, administration, insurance), current dollars. EIA does "
    "not split fixed and variable cost. Not a deepwater or survey average."
)

#: (slots, water depth in ft) in Table 5 row order.
PLATFORMS: tuple[tuple[int, int], ...] = (
    (12, 100),
    (12, 300),
    (18, 100),
    (18, 300),
    (18, 600),
)

#: Table 5 dollars (current) as printed, by platform and year.
TABLE5_DOLLARS: dict[tuple[int, int], dict[int, int]] = {
    (12, 100): {
        1976: 1229400,
        2006: 8191600,
        2007: 8240900,
        2008: 8833400,
        2009: 8669600,
    },
    (12, 300): {
        1976: 1313400,
        2006: 8478800,
        2007: 8494700,
        2008: 9101800,
        2009: 8946300,
    },
    (18, 100): {
        1976: 1546500,
        2006: 10067100,
        2007: 9927400,
        2008: 10554700,
        2009: 10053900,
    },
    (18, 300): {
        1976: 1624600,
        2006: 10412000,
        2007: 10224900,
        2008: 10869700,
        2009: 10376500,
    },
    (18, 600): {
        1976: 1845300,
        2006: 11004200,
        2007: 10764200,
        2008: 11415800,
        2009: 10924700,
    },
}


def build_eia_platform_opex_observations() -> list[CostObservation]:
    """Return one SOURCED ``opex_fixed`` row per model platform and year."""
    rows: list[CostObservation] = []
    for slots, depth_ft in PLATFORMS:
        for year, dollars in sorted(TABLE5_DOLLARS[(slots, depth_ft)].items()):
            rows.append(
                CostObservation(
                    year=year,
                    component=CostComponent.OPEX_FIXED,
                    band=DevelopmentSystemBand.NOT_APPLICABLE,
                    value=float(dollars),
                    unit="usd_per_platform_year",
                    currency="USD",
                    price_basis=PriceBasis.NOMINAL,
                    segment=f"gom_platform_{slots}_slot_{depth_ft}ft",
                    region="US Gulf of Mexico",
                    provenance=Provenance.SOURCED,
                    source_title=_TITLE,
                    source_url=_URL,
                    page_reference=(
                        f"coststudy.xls, sheet 'Table 5', {slots}-Slot Platforms, "
                        f"row '{depth_ft} Foot', column {year} (Dollars, Current)"
                    ),
                    quoted_text=(
                        f"Table 5, {slots}-Slot Platforms, {depth_ft} Foot: "
                        f"{year} = {dollars:,}"
                    ),
                    accessed_date=ACCESSED,
                    confidence=DisclosureConfidence.HIGH,
                    source_priority=SourcePriority.REGULATOR_DOCUMENT,
                    notes=_NOTES,
                )
            )
    return rows
