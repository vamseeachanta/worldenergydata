# AI and large data center campuses

The [campus table](megaprojects_data_center_campuses.csv) contains 104 site records in 21 countries and four multi-site programmes. Twenty-four records identify IT load explicitly. The [source register](megaprojects_data_center_campuses_sources.csv) holds 357 source lines: public releases, filings, county and utility records, and secondary reporting.

## 1. Coverage on 17 December 2026

**Table 1. Stage at the latest cited milestone**

| Stage | Campus records | Programmes | Stated capacity, MW (records with a figure) |
|---|---:|---:|---:|
| pre_fid | 39 | 4 | 87,110 (30) |
| sanctioned | 8 | 0 | 19,904 (5) |
| under_construction | 39 | 0 | 29,619 (32) |
| partially_operating | 9 | 0 | 8,228 (8) |
| operating | 3 | 0 | 1,768 (3) |
| paused | 5 | 0 | 1,932 (3) |
| cancelled | 1 | 0 | 1,000 (1) |

Capacity sums mix IT load, facility or grid supply, generation and unstated bases. Read them as an order of magnitude, not an IT total.

Data centers have no formal final investment decision, so the stage follows an evidence test recorded in `STAGE_EVIDENCE`:

- `pre_fid`: announced or proposed, with no binding owner commitment. MoU, letter of intent, land option, rezoning, power request or incentive vote; also a campus whose only works are on its power plant or site.
- `sanctioned`: a binding commitment (signed long-term lease, financing closed, contractor award or definitive owner decision) before construction of the data halls is reported.
- `under_construction`: groundbreaking or building works on the data center reported by the owner, a utility, a county or reliable press.
- `partially_operating`, `operating`, `paused`, `cancelled`.

`VERIFIED` is `true` only when every figure in the row has at least one opened source that holds it. No row is `false` on 19 December 2026. Ten were `false` on 17 December: five now have an opened source for every figure, and for five the figure that no opened source held was withdrawn (blanked, or removed from `NOTES`). A withdrawn figure is not a confirmed one. Coordinates are for the named town, county seat or nearest town (`LOCATION_PRECISION`), taken from the US Census Bureau Gazetteer or the town's Wikipedia page (`COORD_SOURCE`); they do not locate the site. Programmes have no coordinates.

The series tracks named AI infrastructure announcements and large comparison sites since 2020. It is a public sample. An announcement can remain in the table after a target date passes. Check `STATUS_AS_OF` before relying on it.

Site records can combine buildings or closely grouped campuses when the developer gives only combined numbers. AirTrunk JHB3 and JHB4 share a single disclosed budget and capacity. The Anthropic and Fluidstack programme is excluded from the site export. The two Abilene developments serve different customers. Stargate aliases of Vantage Frontier and Project Jupiter are each counted once. The 1 GW Stargate UAE cluster sits inside the 5 GW UAE-US AI Campus row and is not counted separately. Terafab (Tesla, SpaceX and Intel) is a chip fab, not a data center, and is not in the table.

## 2. Schema and interpretation

**Table 2. Input and calculated fields**

| Columns | Meaning |
|---|---|
| `CAMPUS_ID`, `CAMPUS`, `RECORD_TYPE` | Stable source key, public name and either `campus` or `programme`. |
| `OWNER`, `OPERATOR` | Announced parties and operating or delivery company where identified. A tenant or investor can have a different role. |
| `LOCATION`, `STATE_OR_REGION`, `COUNTRY` | Most specific public geography. A regional disclosure can lack a city. |
| `PLANNED_CAPACITY_MW`, `CAPACITY_BASIS` | Reported MW on an `IT`, `facility` or `unspecified` basis. Facility includes utility supply limits. Notes flag partial phases, floors and ceilings. |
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
| `COST_PER_MW_MM` | Announced millions divided by reported MW, rounded to two decimals. Missing inputs leave a blank. |

Before comparing cost per MW, align currency, year, load definition and scope. A total including accelerators or several years of grid spending can dominate a construction comparison. Contracted delivery can differ from installed capacity. Applied Digital reports contracted critical IT load and lease revenues separately [1].

## 3. Review and refresh

The review separated the Microsoft and Stargate sites in Abilene and recovered the earlier expansion announcement. It corrected El Paso to the joint venture development budget [2], the Susquehanna supply ceiling to 1,920 MW [3], and the AirTrunk announcement to April 2026. Milam County has a site-specific 1.2 GW lease and an identified operator [4]. The combined Lordstown and Milam announcement is excluded from individual MW values.

Recheck the operator release, utility agreement and relevant annual filing at groundbreaking, first service, expansion or cancellation. Preserve the stable ID and update status and evidence together. Leave undisclosed fields blank. In the source register, give publisher, URL, publication date if known, access date, supported input names separated by semicolons, optional quotation and `ACCESS_RESULT`. Of 357 source lines, 17 were unavailable on 19 December 2026. On 17 December, 25 of 336 were unavailable; eight opened on the retry and the rest were refused again (403, 429) or returned another page, and none was worked around. Fifteen headline figures were rechecked by a second, independent reader on the same day; the corrections are in the stage evidence and notes. An opened page can still leave particular figures unresolved.

The [loader and schema](../../../../packages/worldenergydata-cost/src/worldenergydata/cost/megaprojects.py) validate both tables. Run from the repository root with the cost package available.

```sh
python -m worldenergydata.cost.megaprojects --root . --write
python -m pytest --noconftest tests/unit/cost/test_megaprojects.py
python scripts/cost/export_megaprojects.py /tmp/megaprojects
```

Use `data_center_campuses.csv` for site figures, `data_center_map.csv` for the map points (largest first), `data_center_stages.csv` for the stage totals and `source_review.csv` to locate inaccessible citations by record and field. See the [LNG table](MEGAPROJECTS_LNG_EXPORT_TERMINALS.md) for the other exports.

## 3a. Capacity basis, 19 December 2026

In a first pass, four campuses changed basis, each on a quoted page that was re-read as plain text on 19 December. Crusoe Abilene (Microsoft) is 672 MW IT, as two buildings of 336 MW critical IT each; the 900 MW site figure is not stated as IT. Stargate Michigan is 1,383 MW facility: the Michigan Public Service Commission release of 18 December 2025 (case U-21990) names the 1,383 MW data center in Saline Township as the load DTE contracts to serve. Meta El Paso is 1,000 MW facility: Utility Dive reports Meta says it will consume 1 GW of electricity at peak. Tesla Cortex lost its `IT` label because the source says training compute and never IT load. Campuses with a stated IT load stay at 22 (one added, one removed), so the aim of more than 22 is not met. Of the 23 cost-per-MW rows in US dollars, 11 now have no basis (13 before). The published cost comparison keeps 19 rows (US dollars, one campus, capex not including IT, four rows left out as not comparable, from the reference-class code in the digitalmodel repository); of those, 9 have no basis (11 before). Most operator pages give a bare "capacity" or "gigawatt" and no basis; those stay `unspecified`.

Separate evidence, not model inputs: compute rental prices and data center leases ([ai_compute_contracts.csv](ai_compute_contracts.csv), [sources](ai_compute_contracts_sources.csv)); rack prices by chip generation ([ai_it_equipment_prices.csv](ai_it_equipment_prices.csv), [sources](ai_it_equipment_prices_sources.csv)); and 2026 lead times ([ai_data_center_lead_times.csv](ai_data_center_lead_times.csv), [sources](ai_data_center_lead_times_sources.csv)). Each source line has the URL, publisher, date, date read (19 December 2026), a quote that was checked against the page text, and the licence or terms (none stated on any page).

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

## 4. References

1. [Applied Digital, fiscal 2026 annual report](https://www.sec.gov/Archives/edgar/data/1144879/000114487926000048/apld-20260531.htm), accessed 16 December 2026.
2. [Meta, El Paso joint venture](https://about.fb.com/news/2026/07/meta-announces-new-venture-with-blackrock-to-develop-data-center-in-el-paso/amp/), accessed 16 December 2026.
3. [Talen Energy, first quarter 2026 filing](https://ir.talenenergy.com/static-files/bf394f2d-59cb-4396-9d59-f3cc6215eb8f#page=40), accessed 16 December 2026.
4. [OpenAI, SB Energy partnership](https://openai.com/index/stargate-sb-energy-partnership/), accessed 16 December 2026.
