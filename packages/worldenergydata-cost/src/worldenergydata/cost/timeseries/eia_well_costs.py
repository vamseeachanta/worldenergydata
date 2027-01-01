"""
ABOUTME: EIA "Costs of Crude Oil and Natural Gas Wells Drilled" as #844 drilling-cost rows.
ABOUTME: Four annual US series, 1970-2007, held as printed on the EIA history pages.

Source and definitions (EIA, fetched 26 Dec 2026)
-------------------------------------------------
* Summary table: https://www.eia.gov/dnav/ng/ng_enr_wellcost_s1_a.htm
* Notes: https://www.eia.gov/dnav/ng/TblDefs/ng_enr_wellcost_tbldef2.asp
* Underlying survey (per EIA): American Petroleum Institute, "Joint
  Association Survey on Drilling Costs".
* Published definitions (EIA notes, paraphrased): average cost is the
  arithmetic mean and includes all costs for drilling and equipping wells and
  for surface-producing facilities; wells drilled include exploratory and
  development wells and exclude service wells, stratigraphic tests and core
  tests; real costs are in chained (2000) dollars, calculated with gross
  domestic product price deflators. The series end in 2007.

Reuse terms
-----------
* EIA, "Copyrights and Reuse" (https://www.eia.gov/about/copyrights_reuse.php,
  read 26 Dec 2026): U.S. government publications are in the public domain;
  reuse should carry an acknowledgment with the publication date. The
  history pages show release date 11/30/2026, so the acknowledgment is
  "Source: U.S. Energy Information Administration (Nov 2026)".
* The same page excludes protected material that private organizations
  contribute or license. The tables derive from the API Joint Association
  Survey, and no API reuse terms were read. Whether API claims rights in the
  derived EIA tables is not established, so redistribution beyond the EIA
  terms is unconfirmed.

Our interpretation (inference, not EIA's words)
-----------------------------------------------
* The rows go under ``well_cost_drill``. The EIA scope is wider than drilling
  alone (it adds equipping and surface-producing facilities), so the rows are
  not a drilling-only cost; the NOTES column says so on every row.
* The series cover all US wells, onshore and offshore together. They carry no
  water-depth split, so the band is ``n/a`` and they are not an offshore or
  deepwater cost.
* 1960-1969 are printed by EIA but not held: the row schema accepts years from
  1970, and EIA notes that 1965 and earlier are not strictly comparable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    CostObservation,
    DevelopmentSystemBand,
    DisclosureConfidence,
    FigureType,
    PriceBasis,
    Provenance,
    SourcePriority,
)

__all__ = [
    "ACCESSED",
    "CHAINED_DOLLAR_YEAR",
    "EiaWellCostSeries",
    "EIA_WELL_COST_SERIES",
    "build_eia_well_cost_observations",
]

#: Date the four EIA history pages were fetched.
ACCESSED = date(2026, 12, 26)

#: EIA notes: "Real costs are in chained (2000) dollars".
CHAINED_DOLLAR_YEAR = 2000

_HIST_URL = "https://www.eia.gov/dnav/ng/hist/{}.htm"

_NOTES = (
    "API Joint Association Survey via EIA. Arithmetic mean over US exploratory "
    "and development oil, gas and dry wells, onshore and offshore together; "
    "includes drilling, equipping and surface-producing facilities, so wider "
    "than drilling alone. No water-depth split."
)


@dataclass(frozen=True)
class EiaWellCostSeries:
    """One EIA history table, values as printed (thousands separators kept)."""

    series_id: str
    title: str
    unit: str
    price_basis: PriceBasis
    published: dict[int, str]

    @property
    def url(self) -> str:
        return _HIST_URL.format(self.series_id.lower())


EIA_WELL_COST_SERIES: tuple[EiaWellCostSeries, ...] = (
    EiaWellCostSeries(
        series_id="E_ERTW0_XWWN_NUS_MDWA",
        title="U.S. Nominal Cost per Crude Oil, Natural Gas, and Dry Well Drilled (Thousand Dollars per Well)",
        unit="usd_thousand_per_well",
        price_basis=PriceBasis.NOMINAL,
        published={
            1970: "94.9",
            1971: "94.7",
            1972: "106.4",
            1973: "117.2",
            1974: "138.7",
            1975: "177.8",
            1976: "191.6",
            1977: "227.2",
            1978: "280.0",
            1979: "331.4",
            1980: "367.7",
            1981: "453.7",
            1982: "514.4",
            1983: "371.7",
            1984: "326.5",
            1985: "349.4",
            1986: "364.6",
            1987: "279.6",
            1988: "354.7",
            1989: "362.2",
            1990: "383.6",
            1991: "421.5",
            1992: "382.6",
            1993: "426.8",
            1994: "483.2",
            1995: "513.4",
            1996: "496.1",
            1997: "603.9",
            1998: "769.1",
            1999: "856.1",
            2000: "754.6",
            2001: "943.2",
            2002: "1,054.2",
            2003: "1,199.5",
            2004: "1,673.1",
            2005: "1,720.7",
            2006: "2,101.7",
            2007: "4,171.7",
        },
    ),
    EiaWellCostSeries(
        series_id="E_ERTW0_XWWR_NUS_MDWA",
        title="U.S. Real Cost per Crude Oil, Natural Gas, and Dry Well Drilled (Thousand Dollars per Well)",
        unit="usd_thousand_per_well",
        price_basis=PriceBasis.REAL,
        published={
            1970: "344.6",
            1971: "327.6",
            1972: "352.8",
            1973: "367.8",
            1974: "399.5",
            1975: "467.9",
            1976: "476.7",
            1977: "531.4",
            1978: "611.8",
            1979: "668.8",
            1980: "680.4",
            1981: "767.4",
            1982: "820.0",
            1983: "570.1",
            1984: "482.5",
            1985: "501.2",
            1986: "511.7",
            1987: "382.0",
            1988: "468.6",
            1989: "461.1",
            1990: "470.2",
            1991: "499.1",
            1992: "442.9",
            1993: "482.9",
            1994: "535.4",
            1995: "557.4",
            1996: "528.6",
            1997: "632.9",
            1998: "797.2",
            1999: "874.8",
            2000: "754.6",
            2001: "921.1",
            2002: "1,011.9",
            2003: "1,127.4",
            2004: "1,528.5",
            2005: "1,522.3",
            2006: "1,801.3",
            2007: "3,481.8",
        },
    ),
    EiaWellCostSeries(
        series_id="E_ERTW0_XWPN_NUS_DFA",
        title="U.S. Nominal Cost per Foot of Crude Oil, Natural Gas, and Dry Wells Drilled (Dollars per Foot)",
        unit="usd_per_ft",
        price_basis=PriceBasis.NOMINAL,
        published={
            1970: "18.84",
            1971: "19.03",
            1972: "20.76",
            1973: "22.50",
            1974: "28.93",
            1975: "36.99",
            1976: "40.46",
            1977: "46.81",
            1978: "56.63",
            1979: "67.70",
            1980: "77.02",
            1981: "94.30",
            1982: "108.73",
            1983: "83.34",
            1984: "71.90",
            1985: "75.35",
            1986: "76.88",
            1987: "58.71",
            1988: "70.23",
            1989: "73.55",
            1990: "76.07",
            1991: "82.64",
            1992: "70.27",
            1993: "75.30",
            1994: "79.49",
            1995: "87.22",
            1996: "88.92",
            1997: "107.83",
            1998: "128.97",
            1999: "152.02",
            2000: "142.16",
            2001: "181.94",
            2002: "195.31",
            2003: "216.27",
            2004: "292.57",
            2005: "306.50",
            2006: "378.03",
            2007: "688.30",
        },
    ),
    EiaWellCostSeries(
        series_id="E_ERTW0_XWPR_NUS_DFA",
        title="U.S. Real Cost per Foot of Crude Oil, Natural Gas, and Dry Wells Drilled (Dollars per Foot)",
        unit="usd_per_ft",
        price_basis=PriceBasis.REAL,
        published={
            1970: "68.42",
            1971: "65.82",
            1972: "68.82",
            1973: "70.65",
            1974: "83.31",
            1975: "97.34",
            1976: "100.66",
            1977: "109.49",
            1978: "123.76",
            1979: "136.64",
            1980: "142.52",
            1981: "159.51",
            1982: "173.34",
            1983: "127.81",
            1984: "106.27",
            1985: "108.09",
            1986: "107.90",
            1987: "80.21",
            1988: "92.78",
            1989: "93.63",
            1990: "93.23",
            1991: "97.86",
            1992: "81.35",
            1993: "85.20",
            1994: "88.07",
            1995: "94.70",
            1996: "94.74",
            1997: "113.01",
            1998: "133.69",
            1999: "155.33",
            2000: "142.16",
            2001: "177.68",
            2002: "187.46",
            2003: "203.25",
            2004: "267.28",
            2005: "271.16",
            2006: "324.00",
            2007: "574.46",
        },
    ),
)


def build_eia_well_cost_observations() -> list[CostObservation]:
    """Return one SOURCED ``well_cost_drill`` row per series and year."""
    rows: list[CostObservation] = []
    for series in EIA_WELL_COST_SERIES:
        real = series.price_basis is PriceBasis.REAL
        for year, printed in sorted(series.published.items()):
            rows.append(
                CostObservation(
                    year=year,
                    component=CostComponent.WELL_COST_DRILL,
                    band=DevelopmentSystemBand.NOT_APPLICABLE,
                    value=float(printed.replace(",", "")),
                    unit=series.unit,
                    currency="USD",
                    price_basis=series.price_basis,
                    basis_year=CHAINED_DOLLAR_YEAR if real else None,
                    figure_type=FigureType.MARKET_AVERAGE,
                    segment="us_oil_gas_dry_wells",
                    region="US",
                    provenance=Provenance.SOURCED,
                    source_title=f"EIA, {series.title}",
                    source_url=series.url,
                    page_reference=(
                        f"EIA series {series.series_id}, annual history table, "
                        f"row {year // 10 * 10}'s, column Year-{year % 10}"
                    ),
                    quoted_text=f"{series.title}: {year} = {printed}",
                    accessed_date=ACCESSED,
                    confidence=DisclosureConfidence.HIGH,
                    source_priority=SourcePriority.REGULATOR_DOCUMENT,
                    notes=_NOTES,
                )
            )
    return rows
