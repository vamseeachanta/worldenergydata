# AI and large data center campuses

The [campus table](megaprojects_data_center_campuses.csv) contains 104 site records in 21 countries and four multi-site programmes. Of the 85 campuses with a capacity, 27 state IT load, 23 give facility demand or supply, and nine give generation capacity. The basis of the other 26 is not established. The [source register](megaprojects_data_center_campuses_sources.csv) holds 388 source lines (383 opened and five unavailable) from public releases, filings, county and utility records, and secondary reporting.

## 1. Coverage on 30 December 2026

**Table 1. Stage at the latest cited milestone**

| Stage | Campus records | Programmes | Stated capacity, MW (records with a figure) |
|---|---:|---:|---:|
| pre_fid | 39 | 4 | 88,550 (30) |
| sanctioned | 8 | 0 | 20,517 (6) |
| under_construction | 40 | 0 | 30,979 (34) |
| partially_operating | 9 | 0 | 8,228 (8) |
| operating | 3 | 0 | 1,768 (3) |
| paused | 4 | 0 | 232 (3) |
| cancelled | 1 | 0 | 1,000 (1) |

The export rounds stage totals to whole MW. They mix IT load, facility supply, generation and capacity of unknown basis. The IT column alone sums to 32,816 MW across several stages, including proposals.

Data centers have no formal final investment decision, so the stage follows an evidence test recorded in `STAGE_EVIDENCE`:

- `pre_fid`: announced or proposed, with no binding owner commitment. MoU, letter of intent, land option, rezoning, power request or incentive vote; also a campus whose only works are on its power plant or site.
- `sanctioned`: a binding commitment (signed long-term lease, financing closed, contractor award or definitive owner decision) before construction of the data halls is reported.
- `under_construction`: groundbreaking or building works on the data center reported by the owner, a utility, a county or reliable press.
- `partially_operating`, `operating`, `paused`, `cancelled`.

`VERIFIED` is `true` only when every figure in the row has at least one opened source that holds it. All ten exceptions from 17 December were checked again on 20 December (Section 3b). A verified announcement can still lack a capacity basis or a confirmed opening date. Coordinates are for the named town, county seat or nearest town (`LOCATION_PRECISION`), taken from the US Census Bureau Gazetteer or the town's Wikipedia page (`COORD_SOURCE`); they do not locate the site. Programmes have no coordinates.

The series tracks named AI infrastructure announcements and large comparison sites since 2020. It is a public sample. An announcement can remain in the table after a target date passes. Check `STATUS_AS_OF` before relying on it.

Site records can combine buildings or closely grouped campuses when the developer gives only combined numbers. AirTrunk JHB3 and JHB4 share a single disclosed budget and capacity. The Anthropic and Fluidstack programme is excluded from the site export. The two Abilene developments serve different customers. Stargate aliases of Vantage Frontier and Project Jupiter are each counted once. The 1 GW Stargate UAE cluster sits inside the 5 GW UAE-US AI Campus row and is not counted separately. Terafab (Tesla, SpaceX and Intel) is a chip fab, not a data center, and is not in the table.

## 2. Schema and interpretation

**Table 2. Input and calculated fields**

| Columns | Meaning |
|---|---|
| `CAMPUS_ID`, `CAMPUS`, `RECORD_TYPE` | Stable source key, public name and either `campus` or `programme`. |
| `OWNER`, `OPERATOR` | Announced parties and operating or delivery company where identified. A tenant or investor can have a different role. |
| `LOCATION`, `STATE_OR_REGION`, `COUNTRY` | Most specific public geography. A regional disclosure can lack a city. |
| `PLANNED_CAPACITY_MW`, `CAPACITY_BASIS` | Use `IT` for stated IT load, `facility` for site demand or incoming power, and `generation` for generating capacity, including mixed sources. A demand figure alone does not establish a grid connection. `unspecified` means the MW basis is not established. Leave both cells blank when a comparable capacity is unavailable. |
| `IT_MW` | Derived only when the source identifies IT or critical IT load. Never estimate from facility demand, generation capacity or a power usage effectiveness assumption. |
| `POWER_SOURCE_NOTES` | Utility, network connection, on-site supply or energy matching arrangement. A renewable matching commitment alone cannot establish physical supply. |
| `ANNOUNCED_CAPEX_MM`, `CAPEX_CURRENCY`, `CAPEX_MONEY_YEAR` | Investment in millions of nominal reporting currency and reporting year. Revised announcements can replace earlier amounts. |
| `CAPEX_SCOPE`, `CAPEX_IS_ESTIMATE` | Inclusions and caveats. Estimates include bounds, rounded amounts, sums, third-party figures and summaries. Keep lease revenue, bond limits and financing out of construction costs. |
| `ANNOUNCEMENT_DATE`, `STARTUP_EXPECTED` | Public announcement or milestone used for the record, and forecast initial service or delivery. Notes distinguish subsequent phases and whole-campus completion. Keep year precision where necessary. |
| `STATUS`, `STATUS_AS_OF`, `STAGE_EVIDENCE`, `NOTES` | Stage (Section 1), month or date of the stage evidence, the evidence event itself, and project qualifications. |
| `BUILDER` | General contractor, EPC or construction manager where public, with its role. Blank when not public. |
| `CAPEX_INCLUDES_IT` | `true` when the stated investment includes the IT equipment (accelerators, servers), `false` when the source says it does not, blank when the source does not say. |
| `LATITUDE`, `LONGITUDE`, `LOCATION_PRECISION`, `COORD_SOURCE` | Approximate map point for the named town, county or region, its precision and where it came from. |
| `VERIFIED` | `true` when every figure in the row has an opened source that holds it. |
| `CAPEX_COVERS_CAPACITY` | Use `true` when a source ties the investment to the recorded MW. Use `false` for a different phase, MW figure or power basis, or when the investment has no usable capacity. Leave blank for unreviewed or assumed matches. Record assumptions in `CAPEX_SCOPE`. Set the flag only when both investment and capacity are present. |
| `COST_PER_MW_MM` | Announced millions divided by reported MW, rounded to two decimals. Missing inputs, or `CAPEX_COVERS_CAPACITY` = `false`, leave a blank. |

Before comparing cost per MW, align currency, year, load definition and scope. A total including accelerators or several years of grid spending can dominate a construction comparison. Contracted delivery can differ from installed capacity. Applied Digital reports contracted critical IT load and lease revenues separately [1].

## 3. Review and refresh

The review separated the Microsoft and Stargate sites in Abilene and recovered the earlier expansion announcement. It corrected El Paso to the joint venture development budget [2], the Susquehanna supply ceiling to 1,920 MW [3], and the AirTrunk announcement to April 2026. Milam County has a site-specific 1.2 GW lease and an identified operator [4]. The combined Lordstown and Milam announcement is excluded from individual MW values.

Recheck the operator release, utility agreement and relevant annual filing at groundbreaking, first service, expansion or cancellation. Preserve the stable ID and update status and evidence together. Leave undisclosed fields blank. In the source register, give publisher, URL, publication date if known, access date, supported input names separated by semicolons, optional quotation and `ACCESS_RESULT`. For the 20 December review, a source supports `CAPACITY_BASIS` only where it identifies the kind of power at the recorded scope. Public pages and filings remain subject to the publishers’ terms. A reuse licence for the new source material is not established.

The [loader and schema](../../../../packages/worldenergydata-cost/src/worldenergydata/cost/megaprojects.py) validate all three megaproject tables. Run from the repository root with the cost package available.

```sh
python -m worldenergydata.cost.megaprojects --root . --write
python -m pytest --noconftest tests/unit/cost/test_megaprojects.py
python scripts/cost/export_megaprojects.py "${TMPDIR:-/tmp}/megaprojects"
```

Use `data_center_campuses.csv` for site figures, `data_center_map.csv` for the map points (largest first), `data_center_stages.csv` for the stage totals and `source_review.csv` to locate inaccessible citations by record and field. See the [LNG table](MEGAPROJECTS_LNG_EXPORT_TERMINALS.md) for the other exports.

## 3a. Capacity basis, 19 December 2026

In a first pass, four campuses changed basis, each on a quoted page that was re-read as plain text on 19 December. Crusoe Abilene (Microsoft) is 672 MW IT, as two buildings of 336 MW critical IT each; the 900 MW site figure is not stated as IT. Stargate Michigan is 1,383 MW facility: the Michigan Public Service Commission release of 18 December 2025 (case U-21990) names the 1,383 MW data center in Saline Township as the load DTE contracts to serve. Meta El Paso is 1,000 MW facility: Utility Dive reports Meta says it will consume 1 GW of electricity at peak. Tesla Cortex lost its `IT` label because the source says training compute and never IT load. Campuses with a stated IT load stay at 22 (one added, one removed), before the second pass. Of the 23 cost-per-MW rows in US dollars, 11 now have no basis (13 before). The published cost comparison keeps 19 rows (US dollars, one campus, capex not including IT, four rows left out as not comparable, from the reference-class code in the digitalmodel repository); of those, 9 have no basis (11 before). Most operator pages give a bare "capacity" or "gigawatt" and no basis; those stay `unspecified`.

Separate evidence, not model inputs: compute rental prices and data center leases ([ai_compute_contracts.csv](ai_compute_contracts.csv), [sources](ai_compute_contracts_sources.csv)); rack prices by chip generation ([ai_it_equipment_prices.csv](ai_it_equipment_prices.csv), [sources](ai_it_equipment_prices_sources.csv)); and 2026 lead times ([ai_data_center_lead_times.csv](ai_data_center_lead_times.csv), [sources](ai_data_center_lead_times_sources.csv)). Each source line has the URL, publisher, date, date read, a quote that was checked against the page text, and the licence or terms (none stated on any page).

### Second pass, 19 December 2026

| Measure | Before | After |
|---|---:|---:|
| Campuses with a stated IT load, of 104 | 22 | 24 |
| Campuses with a stated facility or grid supply | 12 | 19 |
| Campuses with a capacity but no basis | 48 | 39 |
| Cost comparison (19 campuses): no basis | 9 | 7 |
| Cost comparison: lower quarter, median, upper quarter, USD million per MW | 9.2, 11.1, 14.5 | 10.0, 11.6, 15.8 |

- **IT load, two campuses.** Vantage NV1 (224 MW, from its architect) and NEXTDC S7 (550 MW or more, from the operator).
- **Facility or grid supply, seven campuses and one programme.** Tract Buckeye, Nebius Independence, Nebius Schuylkill, Project Sail, SoftBank Tomakomai, Nscale Narvik, Nscale Loughton; and the AWS Northern Indiana programme.
- **One capacity corrected.** CoreWeave Kenilworth goes from 250 to 40 MW. The state's USD 1.76 billion is for one building, and CoreWeave gives that building a planned 40 MW load. Its cost per MW goes from USD 7.04 to 44.00 million. This alone moves the comparison in the table above. CoreWeave does not say whether the budget includes the IT equipment or whether 40 MW is IT load.
- **Comparison on IT load only.** Six of the 19 campuses now state IT load. Their median is USD 15.0 million per MW (6.7 to 40.8).
- **Still no basis, seven of the 19.** Google Visakhapatnam, Meta Lebanon, CoreWeave Kenilworth, Prometheus Evanston, UAE-US AI Campus, Digital Connexion Visakhapatnam and Stargate Argentina. Their owners say "capacity" or "gigawatt" and no more.

[data_center_load_statements.csv](data_center_load_statements.csv) holds ten more statements that do not fit one row of the campus table: part of a site, a figure whose scope differs from the budget, a compute figure that the source does not call IT load, or a lease that has ended. Each has the address, the date read and the quoted words. IT load is never worked out from facility supply.

## 3b. Review on 20 December 2026

The draft supplied evidence for ten campuses with MW and one programme. All 75 other campuses with MW now have a source quotation read on 20 December. Of the 39 campuses without a basis after the second pass, Kenilworth retains the draft’s review. Fifteen of the other 38 could be classified. A bare campus size, compute target, or power figure for another phase leaves the basis **not established**.

- **IT load increased by 4,360 MW.** AdaniConneX gives a potential 1,000 MW at Google's Visakhapatnam hub. TECfusions gives 3,000 MW at Keystone Connect. Firmus gives 360 MW at Batam. These figures describe planned capacity.
- **Facility power** covers the network load at Strängnäs, incoming power at Ulsan and reported electricity demand at Sturgeon County and Evanston. The latter two rely on secondary reporting.
- **Generation** covers Cheyenne, Matador, Homer City, GW Ranch, both Wonder Valley sites, Millard and San Marcos. Hubbard adds a ninth site. Some figures describe proposed plants or permit limits. Cheyenne and Matador include multiple energy sources.

The IT count includes third-party estimates where the source explicitly calls them IT power. Epoch AI supplies the figures for Fairwater Wisconsin, Fairwater Atlanta and New Carlisle. Data Center Fact Check identifies the two operating Colossus 2 clusters as IT load. SpaceX describes compute power. The [Frontier data sheet](https://vantage-dc.com/wp-content/uploads/2025/08/VDC_DataSheet_Frontier.pdf#page=1) was readable in the indexed PDF on 20 December, though the live URL also redirected to the location directory.

### Ten exceptions from 17 December

The [source register](megaprojects_data_center_campuses_sources.csv) gives the publisher, URL, quotation and date read for each campus ID. The 19 December review had confirmed five rows and removed unsupported figures in five. The following checks cover all ten original IDs.

| Campus | What the public record supports |
|---|---|
| Reliance Jamnagar | W.Media reports 1,000 MW. Restored as a secondary figure. The smaller commissioning target is a phase. |
| Microsoft and G42 Olkaria | DatacenterDynamics confirms 100 MW initially. The possible expansion to 1 GW is excluded. |
| Lordstown | Business Journal Daily reports a 42 MW demonstration. The larger two-site announcement stays separate. |
| Stargate UK | OpenAI announced GPU counts on 16 September 2025. MW not established. |
| Tesla Cortex | The 400 MW figure is a training compute target. IT load not established. |
| Microsoft Pecos | Microsoft gives about 2,000 MW of data center capacity. Chevron gives 2,670 MW for the separate power plant. |
| GW Ranch | Pacifico reports an air permit for 7,650 MW of gas generation. |
| Matrix Sulphur Springs | The construction report confirms a scheduled March 2026 delivery. Actual opening is not established. The developer's larger plan in [load statements](data_center_load_statements.csv) does not match the budget scope. |
| Nexus Hubbard | The Texas filing gives 30 × 20.431 = 612.93 MW of gas generation. The building registration is for HB1 only. Campus cost and IT load are not established. |
| Firmus Batam | The operator reports 360 MW of critical IT load and construction of building 2. The site moves from pre-FID to under construction. |

Of 25 inaccessible lines on 17 December, eight opened on 19 December and 13 more on 20 December. Four remain unavailable at the recorded URLs (Vantage Lighthouse, Northumberland council, Fluidstack France and Crusoe Wyoming). On 20 December the register had 368 opened lines and four unavailable. A landing page alone does not count as opened.

### Numbers to check before an article update

The columns distinguish the 17 December issue snapshot, main after the first review, and the combined draft before this review. Changes in the last column are relative to the draft. Campus counts exclude programmes. Source counts include them. The comparison uses the [published filter](https://github.com/vamseeachanta/digitalmodel/blob/main/src/digitalmodel/power/datacenter/campus_cost.py) with the same exclusions as the [comparison test](../../../../tests/unit/cost/test_ai_compute_contracts.py).

| Measure | 17 Dec | Main | Draft #2462 | 20 Dec | Change |
|---|---:|---:|---:|---:|---:|
| Campuses with MW | 84 | 82 | 82 | 85 | +3 |
| Stated IT load, campuses | 22 | 22 | 24 | 27 | +3 |
| Stated IT load, MW | 27,410 | 27,682 | 28,456 | 32,816 | +4,360 |
| Facility demand or supply | 10 | 12 | 19 | 23 | +4 |
| Generation | 0 | 0 | 0 | 9 | +9 |
| MW basis not established | 52 | 48 | 39 | 26 | −13 |
| Unverified rows | 10 | 0 | 0 | 0 | 0 |
| Source lines | 336 | 345 | 357 | 372 | +15 |
| Opened lines | 311 | 328 | 340 | 368 | +28 |
| Unavailable source lines | 25 | 17 | 17 | 4 | −13 |
| Comparison, IT out of 19 | 5 | 5 | 6 | 7 | +1 |
| Comparison, facility out of 19 | 3 | 5 | 6 | 7 | +1 |
| Comparison, unknown out of 19 | 11 | 9 | 7 | 5 | −2 |
| Lower quartile, USD million per MW | 9.2 | 9.2 | 10.0 | 10.0 | 0 |
| Median, USD million per MW | 11.1 | 11.1 | 11.6 | 11.6 | 0 |
| Upper quartile, USD million per MW | 15.5 | 14.5 | 15.8 | 15.8 | 0 |
| IT-only median, USD million per MW | 16.6 | 16.6 | 15.0 | 15.0 | 0 |
| Compute operators with evidence, including IREN | 1 | 3 | 3 | 4 | +1 |

Of the 19, the five without a basis are Meta Lebanon, CoreWeave Kenilworth, the UAE-US AI Campus, Digital Connexion Visakhapatnam and Stargate Argentina. Google's investment includes energy and connectivity even though the developer gives an IT load. The new rates in [rental evidence](AI_CAMPUS_ECONOMICS.md) leave the model inputs and returns unchanged.

Of all 23 USD rows with cost per MW, six now lack a basis, down from eight in the draft and eleven on main. The extra row is Lancaster, whose budget may include equipment.

The stage changes from the draft are −360 MW before commitment, +612.93 MW sanctioned, +1,360 MW under construction and +100 MW paused. The net change across mixed bases is +1,712.93 MW. Batam accounts for the transfer of one site between stages.

## 3c. Cost gap search, 29 and 30 December 2026

Of 108 records, 58 now have an investment figure, up from 50. These include 54 individual campuses and four programmes. Cost per MW is available for 38 records, up from 34. The number in USD rose from 23 to 27. Sections 3a and 3b describe earlier snapshots.

Six campuses have a `CAPEX_INCLUDES_IT` flag. Four include IT equipment and two exclude it. The two new flags cover SoftBank Tomakomai, where the subsidy covers servers, and Start Campus Sines, where the chief executive described more than EUR 8.5 billion in construction alone. Of the eight new investment figures, only Tomakomai has a flag. A blank leaves the scope unknown.

**Table 3. Cost per MW for four new investments with assumed capacity matches**

Each rate assumes the investment covers exactly the MW shown. The sources report the amounts and capacities without confirming that match. Delta Forge 1 uses initial IT load, Delta Forge 2 uses leased IT load, Nebius uses full buildout capacity and Project Sail uses estimated site demand.

| Campus | Investment, USD million | MW | USD million per MW |
|---|---:|---:|---:|
| Delta Forge 1 | 3,600 | 300 | 12.00 |
| Delta Forge 2 | 3,286.5 | 210 | 15.65 |
| Nebius Schuylkill County | 13,000 (low end of 13,000 to 15,000) | 1,200 | 10.83 |
| Project Sail | 17,000 | 900 | 18.89 |

Google Armstrong County has a USD 29 billion investment but no reported MW in the table. Three other new figures have `CAPEX_COVERS_CAPACITY=false`. All four leave cost per MW blank.

- **SoftBank Tomakomai.** Dempa Shimbun reported more than JPY 65 billion for the build planned for completion in FY2026. Eligible costs included land development, buildings and servers. Dempa gave 10 MW of initial receiving capacity. SoftBank's FY2026 target of 50 MW refers to the building maximum. In November 2026 SoftBank forecast initial revenue from 10 MW in FY2027. Neither figure represents the eventual expansion beyond 300 MW recorded in the table.
- **Polaris Forge 2.** Applied Digital announced USD 3 billion for a 280 MW design without defining the power basis. Its annual filing gives 200 MW of contracted critical IT load. The figures cannot be compared on a common basis from these disclosures.
- **Cheyenne.** POWER reported likely campus spending above USD 50 billion and USD 7 billion for energy infrastructure including the 2.7 GW gas hub. It did not specify whether the campus estimate includes that infrastructure or tie it to the original 1,800 MW generation proposal.

Crusoe said it paused its own work. Black Hills said the project continued, and Cowboy State Daily reported Crusoe's exit. We classify Cheyenne as `pre_fid` under Section 1 because the June evidence covers site work and power procurement without establishing a binding data hall commitment or construction. This moves one campus and 1,800 MW from paused to pre-FID in Table 1.

Figures found but not used: a first-phase-only figure for Narvik, an unattributed figure for Indosat Batang, and a county figure for CloudBurst whose link to the San Marcos campus rests only on trackers. Also left out are lease and GPU contract values, lifetime ceilings (Project Jupiter), per-building permits and company-wide or statewide totals.

## 4. References

1. [Applied Digital, fiscal 2026 annual report](https://www.sec.gov/Archives/edgar/data/1144879/000114487926000048/apld-20260531.htm), accessed 16 December 2026.
2. [Meta, El Paso joint venture](https://about.fb.com/news/2026/07/meta-announces-new-venture-with-blackrock-to-develop-data-center-in-el-paso/amp/), accessed 16 December 2026.
3. [Talen Energy, first quarter 2026 filing](https://ir.talenenergy.com/static-files/bf394f2d-59cb-4396-9d59-f3cc6215eb8f#page=40), accessed 16 December 2026.
4. [OpenAI, SB Energy partnership](https://openai.com/index/stargate-sb-energy-partnership/), accessed 16 December 2026.

## Continual improvement

Recheck the cost and capacity of each phase together when owners publish revised budgets or commissioning figures. Record whether each budget includes servers and on-site power.
