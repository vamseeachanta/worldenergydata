# AI and large data center campuses

The [campus table](megaprojects_data_center_campuses.csv) contains 46 site records and one multi-site investment programme. Twelve records identify IT load explicitly. The [source register](megaprojects_data_center_campuses_sources.csv) links the observations to public releases, filings and secondary reporting.

## 1. Coverage on 16 December 2026

**Table 1. Status at the latest cited milestone**

| Status | Campus records | Programmes |
|---|---:|---:|
| announced | 17 | 1 |
| under_construction | 21 | 0 |
| partially_operating | 7 | 0 |
| paused | 1 | 0 |

The series tracks named AI infrastructure announcements and large comparison sites since 2020. It is a public sample. Across 47 records, 40 identify an operator, 34 give MW, 25 report investment, 25 describe power arrangements and 22 give a start or delivery target. An announcement can remain in the table after a target date passes. Check `STATUS_AS_OF` before relying on it.

Site records can combine buildings or closely grouped campuses when the developer gives only combined numbers. AirTrunk JHB3 and JHB4 share a single disclosed budget and capacity. The Anthropic and Fluidstack programme is excluded from the site export. The two Abilene developments serve different customers. Stargate aliases of Vantage Frontier and Project Jupiter are each counted once.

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
| `STATUS`, `STATUS_AS_OF`, `NOTES` | The schema also allows `operating` and `cancelled`. Month or date of the status evidence and project qualifications. |
| `COST_PER_MW_MM` | Announced millions divided by reported MW, rounded to two decimals. Missing inputs leave a blank. |

Before comparing cost per MW, align currency, year, load definition and scope. A total including accelerators or several years of grid spending can dominate a construction comparison. Contracted delivery can differ from installed capacity. Applied Digital reports contracted critical IT load and lease revenues separately [1].

## 3. Review and refresh

The review separated the Microsoft and Stargate sites in Abilene and recovered the earlier expansion announcement. It corrected El Paso to the joint venture development budget [2], the Susquehanna supply ceiling to 1,920 MW [3], and the AirTrunk announcement to April 2026. Milam County has a site-specific 1.2 GW lease and an identified operator [4]. The combined Lordstown and Milam announcement is excluded from individual MW values.

Recheck the operator release, utility agreement and relevant annual filing at groundbreaking, first service, expansion or cancellation. Preserve the stable ID and update status and evidence together. Leave undisclosed fields blank. In the source register, give publisher, URL, publication date if known, access date, supported input names separated by semicolons, optional quotation and `ACCESS_RESULT`. Of 81 citations, 15 were unavailable during review. An opened page can still leave particular figures unresolved.

The [loader and schema](../../../../packages/worldenergydata-cost/src/worldenergydata/cost/megaprojects.py) validate both tables. Run from the repository root with the cost package available.

```sh
python -m worldenergydata.cost.megaprojects --root . --write
python -m pytest --noconftest tests/unit/cost/test_megaprojects.py
python scripts/cost/export_megaprojects.py /tmp/megaprojects
```

Use `data_center_campuses.csv` for site figures and `source_review.csv` to locate inaccessible citations by record and field. See the [LNG table](MEGAPROJECTS_LNG_EXPORT_TERMINALS.md) for the other exports.

## 4. References

1. [Applied Digital, fiscal 2026 annual report](https://www.sec.gov/Archives/edgar/data/1144879/000114487926000048/apld-20260531.htm), accessed 16 December 2026.
2. [Meta, El Paso joint venture](https://about.fb.com/news/2026/07/meta-announces-new-venture-with-blackrock-to-develop-data-center-in-el-paso/amp/), accessed 16 December 2026.
3. [Talen Energy, first quarter 2026 filing](https://ir.talenenergy.com/static-files/bf394f2d-59cb-4396-9d59-f3cc6215eb8f#page=40), accessed 16 December 2026.
4. [OpenAI, SB Energy partnership](https://openai.com/index/stargate-sb-energy-partnership/), accessed 16 December 2026.
