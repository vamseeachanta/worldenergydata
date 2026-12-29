# COST_COMPONENT_TIMESERIES — provenance

**Dataset:** `data/modules/cost/curated/cost_component_timeseries.csv`
**Issue:** [#844](https://github.com/vamseeachanta/worldenergydata/issues/844)
**Contract:** every row validates against `worldenergydata.cost.timeseries.schema.CostObservation`
**Accessed:** EIA well costs and platform operating costs 2026-12-26, unit rates 2026-12-22, earlier research rows 2026-07-14; FRED reference rows 2026-12-18 (see `reference_series.manifest.json`)

`year × cost-component × band`, with full provenance on every row.

## Composition (678 rows)

| Component | Rows | Span | Primary source |
|---|---|---|---|
| `rig_day_rate_drillship` | 24 | 2000–2026 | Transocean & Valaris fleet status reports; Rigzone |
| `rig_day_rate_semi` | 28 | 2004–2026 | Transocean & Valaris fleet status reports |
| `rig_day_rate_jackup` | 18 | 2004–2026 | Valaris FSRs; Rigzone fixture averages |
| `vessel_day_rate_osv_psv` | 48 | 2000–2025 | Tidewater & GulfMark 10-Ks; Bourbon; Seabrokers |
| `vessel_day_rate_ahts` | 20 | 2000–2025 | Tidewater 10-Ks; Seabrokers (GBP) |
| `vessel_day_rate_msv` | 8 | 2012–2019 | Bourbon Subsea Services — the only public MSV series |
| `surf_cost` (lump-sum awards) | 5 | 2023–2024 | Saipem, McDermott, Subsea7 award releases |
| `index_ucci` / `index_uoci` | 24 | 2006–2020 | Oil & Gas Journal, Offshore Magazine (IHS/S&P quotes) |
| `index_cpi`, `index_ppi_*`, `oil_price_*` | 232 | 1998–2026 | FRED (BLS, EIA) — fetched, not typed; includes `index_ppi_steel_mill` and `index_ppi_steel_pipe` |
| `steel_plate` | 6 | 2017–2022 | [USITC 5455, Table I-6](https://www.usitc.gov/publications/701_731/pub5455.pdf#page=87) |
| `line_pipe_welded` | 5 | 2019–2023 | [USITC 5598, Table I-5](https://www.usitc.gov/publications/701_731/pub5598.pdf#page=59) |
| `installation_per_km` | 10 | 2010–2024 | Project awards with stated lengths |
| `subsea_package_per_tree` | 10 | 2010–2015 | FMC and Aker packages with tree counts |
| `floating_production_unit` | 1 | 2013 | Moho Nord FPU award and published mass |
| `well_cost_drill` | 152 | 1970–2007 | [EIA, Costs of Crude Oil and Natural Gas Wells Drilled](https://www.eia.gov/dnav/ng/ng_enr_wellcost_s1_a.htm) (API Joint Association Survey): four US series, nominal and real (chained 2000 dollars), per well and per foot |
| `opex_fixed` | 85 | 1976, 1994–2009 (1994–2005 derived from the index) | [EIA, Oil and Gas Lease Equipment and Operating Costs 1994 Through 2009](https://www.eia.gov/naturalgas/archive/cost_indices_equipment_production/current/coststudy.html), workbook Table 5: direct annual operating cost per Gulf of Mexico model platform (12 or 18 slots, 100–600 ft water depth), current dollars |
| `vessel_day_rate_heavy_lift`, `vessel_day_rate_pipelay` | 2 | 2011, 2015 | Blank `todo` rows pending filed rates |

## Using the EIA well-cost rows

The four series are US averages over all exploratory and development oil,
gas and dry wells, onshore and offshore together; EIA publishes no
water-depth split, so they are not a deepwater well cost. EIA's average
includes drilling, equipping and surface-producing facilities, which is
wider than `well_cost_drill` alone. Per-well values are in thousand dollars
(`usd_thousand_per_well`). `real` rows are in chained (2000) dollars from
GDP price deflators (EIA notes), so the 2000 real and nominal values match.
EIA prints 1960–2007; the rows hold 1970–2007 because the schema starts at
1970. The series end in 2007. The values and their page locators live in
`worldenergydata.cost.timeseries.eia_well_costs`.

Reuse: EIA's [Copyrights and Reuse](https://www.eia.gov/about/copyrights_reuse.php)
page (read 2026-12-26) places EIA publications in the public domain and asks
for an acknowledgment with the publication date: "Source: U.S. Energy
Information Administration (Nov 2026)", the history pages' release date. The
same page excludes protected material contributed by private organizations.
The tables derive from the API Joint Association Survey and no API reuse
terms were read, so redistribution beyond EIA's terms is unconfirmed.

## Using the EIA platform operating-cost rows

The 85 `opex_fixed` rows are EIA's direct annual operating costs for five
representative Gulf of Mexico shelf platforms (12 slots at 100 and 300 ft,
18 slots at 100, 300 and 600 ft water depth, 10,500 ft TVD wells), in current
dollars per platform-year (`usd_per_platform_year`). They are engineering
model costs, not survey averages, and they are not a deepwater cost. EIA
gives one direct operating cost per platform and does not split fixed and
variable cost; `opex_fixed` is the nearest component. EIA prints dollars for
1976 and 2006–2009 only; 1994–2009 appear as an index (1976 = 100). The 60
rows for 1994–2005 are derived: 1976 dollars × index / 100, to the nearest
100 dollars, using the index cell values (the sheet displays them rounded to
whole numbers). For 2006–2009 the same arithmetic gives the printed dollars on
all five platforms. The derived rows carry `medium` confidence, and their
NOTES say they are computed, not printed.

The workbook's detailed Table G1 (12-slot, 100 ft) prints a 2006–2008 total
row that differs from its own component lines (for 2006, 9,341,300 against a
line sum of 8,191,600). Table 5 and the G1 index agree with the line sum, so
the rows hold Table 5. The values and locators live in
`worldenergydata.cost.timeseries.eia_lease_operating_costs`. Reuse: EIA
publications are in the public domain; acknowledge "Source: U.S. Energy
Information Administration (Sep 2010)".

## Using the unit rates

The two USITC series give US import unit values across all origins. Divide
dollars per short ton by 0.90718474 for dollars per metric tonne
([NIST Handbook 44, Appendix C](https://www.nist.gov/system/files/documents/2024/01/14/NIST%20HB%2044%202024%20Appendix%20C%20General%20Tables%20of%20Units%20of%20Measurement.pdf#page=20)).
These annual averages reflect the import mix. The welded pipe codes can
include goods outside the review scope. Neither series specifies a project
grade or delivery basis.

Each `single_fixture` divides the entire nominal award by the length, tree
count or mass in the cited disclosure. The source supplies the inputs.
We infer the ratio and round it to two decimal places. Precision is limited
by the published inputs. Read `NOTES` for the denominator and other work
included in each package. For example, the Knarr denominator covers only
the bundle while the award also covers a separate line. Tree packages may
include controls and manifolds. Keep unlike scopes, currencies and figure
types separate. Svalin and Johan Sverdrup retain NOK.

Several awards also appear in [unit_rates.csv](unit_rates.csv). Count each
award once. For Mariner this series uses the contractor's rounded 39 km,
while the other register uses a secondary source's 38.6 km. The day-rate
gaps record the announcements checked. Dividing the total by contract days
would assign the full scope to the vessel.

The USITC and NIST tables are US federal works. The award observations use
public facts and short attributed excerpts for verification. Publishers
retain rights to their releases and articles. Each row records the URL
and access date. No source documents are distributed here.

## Read this before using the day-rate series

### 1. `FIGURE_TYPE` is not decoration — it is the most important column

* **`fleet_average`** — a contractor's "Estimated Average Contract Dayrate" (Transocean),
  "Average Day Rates" (Valaris), "Average Rate Per Day Worked" (Tidewater/GulfMark/Bourbon).
  These are **backlog-weighted averages of units already under contract**. They **lag the
  market** and are **survivorship-biased upward**: stacked rigs are excluded from the
  average, and expensive legacy contracts persist for years after the market has moved.
* **`single_fixture`** — an actual contract award. The market-clearing price.
* **`market_average`** — a third-party average of *awards* (Rigzone, Esgian).

> Transocean's ultra-deepwater fleet average read **$484,000 in Q1-2016** while its own new
> fixtures were being signed at **$170,000** (Transocean Arctic, Det Norske).

**Never average across figure types.** The analysis code (`series.annual_means`) refuses to,
by default. Doing so manufactures a cost history that never happened.

### 2. Currency

Mostly USD. The **Seabrokers North Sea spot rates are GBP** and are stored **unconverted** —
no source states an FX rate and inventing one would inject exactly the kind of unsourced
number this dataset exists to avoid. **Filter on `CURRENCY` before aggregating.**

### 3. Region

Regional and global series are different series. The AHTS series contains one Gulf-of-Mexico
row (a point-in-time March-2000 figure at a regional trough); left unfiltered it anchors a
26-year growth rate to a non-comparable endpoint. `series.annual_means` filters to
`region="global"` by default.

### 4. Splice hazards

* **Tidewater pre-2017** tables are by vessel class on *active* vessels (fiscal years ending
  31 March). **Tidewater 2018-onward** is a whole-fleet average *including stacked vessels*
  (calendar years). **Not splice-compatible.**
* **Calendar-2017 has no clean Tidewater figure at all** — the year is split by a Chapter 11
  Predecessor/Successor accounting boundary. Bourbon covers 2017 instead.
* **Rigzone's mid-2000s deepwater figures pool semis and drillships** into one category and
  cannot be split by class (`confidence=medium`).

## Deliberate exclusions — what we refused to record

| Excluded | Why |
|---|---|
| An entire trade-press day-rate "tracker" domain | Two research passes hit it independently; one assessed it as thin AI-generated SEO content with an unpopulated fixture log and no primary attribution — and one of its figures **contradicted the Seabrokers broker data**. Its numbers were plausible. That is not a reason to trust them. |
| IHS Petrodata 2013 jackup figures (487, 599) | These are **index values, not dollars**. Real and sourced, but mixing them into a $/day series would corrupt it. |
| "$130,000 drillship average, 2000" | The source states a *band* ($120k–$140k across mid-2000 to mid-2004). The midpoint is a derivation, not a printed figure. The band endpoints are recorded; the midpoint is not. |
| Heavy-lift and pipelay day rates | **They do not exist publicly, for any year.** These vessels are not chartered on a published market — they are deployed inside lump-sum EPCI contracts by vertically-integrated owners, and Allseas and Heerema are private and disclose nothing. Any "heavy-lift day rate" in circulation is a broker's model output, not an observed transaction. The honest substitute is the `surf_cost` lump-sum award rows, which carry disclosed km scope and yield a defensible $/km. |
| Well-intervention day rates | Helix discloses utilisation and rate *direction* every quarter, but never a dollar day rate. |

## Known gaps (see the report's §8)

* **Rig day rates 2009–2013** — the largest hole; covers the post-GFC dip and the 2011–12
  re-tightening. Transocean FSRs from that era were not at fetchable URLs.
* **Jackup day rates 2016–2021** — thin through the crash and COVID.
* **UCCI/UOCI 2014–2018** — a **hard gap**. IHS stopped publishing free index levels after
  2013; OGJ resumed printing them in 2019. This is precisely the window containing the 2014
  peak and the 2016 crash. The deflator **refuses to interpolate across it** (see
  `normalization.MAX_INTERPOLATION_SPAN`) — a straight line from 229 to 183 would erase both
  events while looking entirely plausible.
* **MSV 2020–2026** — Bourbon was restructured and stopped publishing; no comparable
  successor series is public.

## Highest-value next sources

1. **SEC EDGAR** — `bp.com`, `chevron.com` and `woodside.com` return HTTP 403 to fetchers,
   but their SEC filings are fetchable and carry the same figures.
2. **Noble Corp fleet status reports** — disclose per-rig rates for *both* floaters and
   jackups; the best route to closing the 2016–2021 jackup gap.
3. **Transocean FSR archive** (2009–2013) — would close the largest rig gap in one pass.
4. **Asmar & Patel (2025), SSRN** — an academic reconstruction of the UCCI series; would
   close the 2014–2018 blackout. Behind Cloudflare.
5. **EIA "Trends in U.S. Oil and Natural Gas Upstream Costs" (March 2016)** — its appendix
   *is* a commissioned IHS study with a dedicated deepwater GOM chapter. Public and free.
