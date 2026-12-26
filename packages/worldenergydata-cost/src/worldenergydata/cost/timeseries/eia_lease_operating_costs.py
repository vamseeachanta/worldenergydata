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
* EIA prints dollars for 1976 and 2006-2009 only; 1994-2009 are given as an
  index (1976=100). The index cells hold the full value (the sheet displays
  them rounded to whole numbers); ``TABLE5_INDEX`` holds them to 4 decimals.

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
* 1994-2005 dollars are derived: 1976 dollars x index / 100, to the nearest
  100 dollars. For 2006-2009, where Table 5 prints both, this gives the
  printed dollars on every platform. The derived rows carry MEDIUM
  confidence and say in NOTES that they are computed, not printed.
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
    "INDEX_YEARS",
    "PLATFORMS",
    "TABLE5_DOLLARS",
    "TABLE5_INDEX",
    "build_eia_platform_opex_observations",
    "dollars_from_index",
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


#: Years for which Table 5 prints the index only; their dollars are derived.
INDEX_YEARS: tuple[int, ...] = tuple(range(1994, 2006))

#: Table 5 index (1976=100), cell values to 4 decimals, by platform and year.
TABLE5_INDEX: dict[tuple[int, int], dict[int, float]] = {
    (12, 100): {
        1994: 252.5134,
        1995: 259.4111,
        1996: 261.9977,
        1997: 331.5764,
        1998: 337.2539,
        1999: 323.9629,
        2000: 331.129,
        2001: 359.5738,
        2002: 388.0673,
        2003: 439.9463,
        2004: 487.6037,
        2005: 546.2827,
        2006: 666.3088,
        2007: 670.3189,
        2008: 718.5131,
        2009: 705.1895,
    },
    (12, 300): {
        1994: 247.6473,
        1995: 254.3475,
        1996: 255.6342,
        1997: 322.1715,
        1998: 328.4833,
        1999: 314.6414,
        2000: 322.6587,
        2001: 350.1903,
        2002: 377.7372,
        2003: 427.9427,
        2004: 473.7095,
        2005: 531.1786,
        2006: 645.5611,
        2007: 646.7717,
        2008: 692.9953,
        2009: 681.1558,
    },
    (18, 100): {
        1994: 244.5328,
        1995: 252.538,
        1996: 253.0618,
        1997: 320.957,
        1998: 328.7811,
        1999: 313.676,
        2000: 321.7265,
        2001: 347.9793,
        2002: 375.4413,
        2003: 424.1966,
        2004: 469.764,
        2005: 528.5419,
        2006: 650.9602,
        2007: 641.9269,
        2008: 682.4895,
        2009: 650.1067,
    },
    (18, 300): {
        1994: 242.7182,
        1995: 250.7202,
        1996: 250.4617,
        1997: 317.0073,
        1998: 325.5632,
        1999: 309.7809,
        2000: 318.5892,
        2001: 344.3432,
        2002: 370.9221,
        2003: 418.6446,
        2004: 463.0678,
        2005: 522.0054,
        2006: 640.8962,
        2007: 629.3795,
        2008: 669.0693,
        2009: 638.7111,
    },
    (18, 600): {
        1994: 234.0866,
        1995: 241.2399,
        1996: 236.3627,
        1997: 293.8601,
        1998: 300.1355,
        1999: 287.5522,
        2000: 297.0574,
        2001: 320.3544,
        2002: 349.1519,
        2003: 395.7514,
        2004: 438.6008,
        2005: 489.4164,
        2006: 596.3366,
        2007: 583.3306,
        2008: 618.642,
        2009: 592.0284,
    },
}

_DERIVED_NOTE = (
    " Derived, not printed: 1976 dollars x index / 100, to the nearest 100 "
    "dollars (Table 5 prints only the index for this year)."
)


def dollars_from_index(platform: tuple[int, int], year: int) -> int:
    """Return 1976 dollars x Table 5 index / 100, to the nearest 100 dollars."""
    base = TABLE5_DOLLARS[platform][1976]
    return int(round(base * TABLE5_INDEX[platform][year] / 100.0, -2))


def _held_dollars(platform: tuple[int, int]) -> dict[int, int]:
    held = dict(TABLE5_DOLLARS[platform])
    for year in INDEX_YEARS:
        held[year] = dollars_from_index(platform, year)
    return held


def build_eia_platform_opex_observations() -> list[CostObservation]:
    """Return one ``opex_fixed`` row per model platform and year (1976, 1994-2009)."""
    rows: list[CostObservation] = []
    for slots, depth_ft in PLATFORMS:
        platform = (slots, depth_ft)
        for year, dollars in sorted(_held_dollars(platform).items()):
            derived = year in INDEX_YEARS
            if derived:
                index = TABLE5_INDEX[platform][year]
                base = TABLE5_DOLLARS[platform][1976]
                page_reference = (
                    f"coststudy.xls, sheet 'Table 5', {slots}-Slot Platforms, "
                    f"row '{depth_ft} Foot', column 1976 (Dollars, Current) and "
                    f"column {year} (Index (1976=100))"
                )
                quoted_text = (
                    f"Table 5, {slots}-Slot Platforms, {depth_ft} Foot: "
                    f"1976 = {base:,}; {year} index = {index}"
                )
            else:
                page_reference = (
                    f"coststudy.xls, sheet 'Table 5', {slots}-Slot Platforms, "
                    f"row '{depth_ft} Foot', column {year} (Dollars, Current)"
                )
                quoted_text = (
                    f"Table 5, {slots}-Slot Platforms, {depth_ft} Foot: "
                    f"{year} = {dollars:,}"
                )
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
                    page_reference=page_reference,
                    quoted_text=quoted_text,
                    accessed_date=ACCESSED,
                    confidence=(
                        DisclosureConfidence.MEDIUM
                        if derived
                        else DisclosureConfidence.HIGH
                    ),
                    source_priority=SourcePriority.REGULATOR_DOCUMENT,
                    notes=_NOTES + (_DERIVED_NOTE if derived else ""),
                )
            )
    return rows
