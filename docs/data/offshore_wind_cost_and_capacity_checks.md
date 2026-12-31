# Offshore wind cost, policy and capacity checks

Reviewed 20 December 2026 for [issue 2431](https://github.com/vamseeachanta/worldenergydata/issues/2431).
All three capital costs can be expressed in **2024 USD per installed kW**.
Only NREL discloses enough to verify every scope adjustment. All five Part 1D
limits have a 2026 source. DOE covers 26 completed years out of 27 rows.

[Article impact and before/after figures](offshore_wind_article_impact.md) are separate
from these datasets. The files live in [data/modules/wind](../../data/modules/wind).
Their JSON records give the individual retrieval dates, terms and source links.

## 1. Cost basis

Use project capital through commissioning, including development, equipment,
installation, project-borne grid assets, contingency and insurance. Exclude
operations and remove separately identified lease acquisition, construction
financing and decommissioning. Keep embedded amounts when the source gives no
split. The last column asks the stricter question of whether all exclusions
can be verified. Do not use the three reporting totals to rank engineering costs.

| Source and original basis | Scope calculation in original units | Unit, year and currency multipliers | Reported after identifiable adjustments, 2024 USD/kW | Fully adjusted, 2024 USD/kW |
| --- | --- | --- | ---: | ---: |
| [NREL fixed-bottom, slides 7 and 37](https://www.osti.gov/servlets/purl/2479271), 5,411 USD/kW in 2023 | 5,411 − 167 lease − 240 finance − 145 decommissioning = 4,859 | 1 × [313.689 / 304.702, BLS CPI-U](https://api.bls.gov/publicAPI/v2/timeseries/data/CUUR0000SA0?startyear=2022&endyear=2025&annualaverage=true) × 1 | 5,002.3 | 5,002.3 |
| [BVG UK, CAPEX and cost table](https://guidetoanoffshorewindfarm.com/wind-farm-costs/), 3,470,000 GBP/MW in 2024 | Finance and end of life already separate. Lease amount not established | 0.001 (1 MW = 1,000 kW) × 1 × [1 / 0.783, IRS UK annual GBP per USD](https://www.irs.gov/individuals/international-taxpayers/yearly-average-currency-exchange-rates) | 4,431.7 | not established |
| [IRENA global average, Table S1 and p. 118](https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2025/Jul/IRENA_TEC_RPGC_in_2024_2025.pdf), 2,852 USD/kW in 2024 | No separable deductions established | 1 × 1 × 1 per Table S1 | 2,852.0 | not established |

CPI-U series CUUR0000SA0 uses annual averages. It measures general purchasing
power. BVG calculated the model in 2025, but its table explicitly uses 2024 pounds.
Its development line does not identify seabed rights. IRENA includes fixed
financing in its installed-cost definition (Annex I, p. 196), without a
construction-finance amount for this cohort. Lease and end-of-life amounts
are not established. Transmission ownership varies by country (p. 118).
The breakdown in the 2025 edition, Figure 4.5, averages selected studies.
Applying those shares to the 2024 build mix would invent a split.

Run `python -m worldenergydata.wind.cost_basis data/modules/wind` to regenerate
`offshore_wind_cost_basis_2024usd.csv`. Each factor acts on the preceding
subtotal. For deductions it is the ratio after/before, calculated from the
cited line amount. A factor of 1 means the source already meets that step.
An unknown deduction keeps the previous subtotal in `value_after` and leaves
`strict_scope_usd_per_kw` as `not established` on the final row. Only the
final row reports the strict result. Round after all calculations.

The strict result requires a named step for lease price, construction financing
and decommissioning. IRENA also requires transmission evidence. The converter
compares the figure identifier and every step name after Unicode NFKC
normalization, ignoring case and keeping only letters and digits, so spaces,
tabs, hyphens and underscores never make two names differ. It rejects names
with unprintable characters or without any letter or digit. Omitting a step
leaves the strict result unresolved. An unsourced step with a missing, null,
NaN or blank label appears as `not established` and keeps the subtotal.
Every other step needs a usable name. A name that starts with `lease`,
`constructionfinanc`, `decommission` or `transmission` after that
normalization counts as that scope category, because NREL names the same
fixed-bottom costs "Construction financing" and "Decommissioning" on slide 37
and "Construction finance" and "Decommissioning bond" on slide 65 (240 and
145 USD/kW on both). The converter rejects a second step in the same category,
such as `LeasePrice` after `Lease price` or `Construction finance` after
`Construction financing`, before applying the adjustment, and stops before
writing the CSV.

## 2. IRENA yearly series: `irena_offshore_installed_cost_2010_2025_usd2025.csv`

IRENA published *Renewable power generation costs in 2025* in July 2026. Offshore
wind: 2,931 USD/kW in 2025. The edition restates every year in 2025 USD, so this is a
new file. Do not mix it with `usd_per_kw_2024` in the 2010 to 2024 file (for example 2024
is 2,852 there and 2,921 here). Values are the printed labels of Figure 4.3 (page 81).
The text says the 2024 to 2025 change is a fall of 0.3%; the labels give a rise of 0.34%.
Both are recorded as published. IRENA web pages answered HTTP 403 to automated requests
and were not used; the PDF address served the file.

## 3. Policy and supply constraints

The [policy timeline](offshore_wind_charts.md) now includes the German hearing
and revised auction deadline, the Danish cancellation and the UK application
update. The two US complaints are distinct. The new entries fill gaps in the
18 December selection. No later ruling or award was established through 20 December.

The five measures in Part 1D differ from the longer list in Appendix B.
All five sources below were published or updated after 20 December 2025.
The permit dates describe one historical project.

| Limit | Earlier measure | 2026 source and finding | Interpretation |
| --- | --- | --- | --- |
| Grid | Up to 9 years for connection approval | [WindEurope, 30 June](https://windeurope.org/news/europe-needs-faster-permits-and-stronger-grids-to-be-competitive/) reports over 500 GW waiting in Europe | Queue size gives no revised duration. Change in years not established |
| Transformers | About 150 weeks, power and generator step-up units | [Wood Mackenzie, 30 October](https://www.woodmac.com/blogs/the-edge/speed-to-power-solutions-us-data-centres-challenges/) gives 162 weeks for US transformers serving data centres | Numerically 12 weeks higher. Product mix differs, so the like-for-like change is not established |
| Installation vessels | US build above USD 600 million, projected global shortage peak in 2029 | [GAO, 26 March, note 41](https://files.gao.gov/reports/GAO-26-107769/index.html) gives about USD 715 million for Charybdis | About 115 million above the quoted threshold. Actual increase and new peak year not established |
| Turbine maker | FY2024 loss about EUR 1.8 billion on EUR 10.0 billion, margin −17.8% | [Siemens Energy, 11 November, full-year table](https://assets.siemens-energy.com/dam/51f29849-97c1-4490-8c14-b4fe01556b26/Press-Release-English-pdf_Original%20file.pdf) reports FY2026 profit before special items EUR 8 million on EUR 10,562 million, margin +0.1% | Profit up about EUR 1.81 billion, revenue up about EUR 0.56 billion and margin up 17.9 percentage points |
| Permits | About 3.5 years for Vineyard Wind 1 | [PNNL Tethys, updated 29 July](https://tethys.pnnl.gov/wind-project-sites/vineyard-wind-1) gives December 2017 to May 2021 | 4 × 12 + 5 − 12 = 41 calendar months, about 3.4 years. One month below the rounded estimate, same decision |

Ports remain in `offshore_wind_limits_2026.csv` for Appendix B only.
The older US investment estimate includes vessels and factories. A comparable update
is not established. The European ports estimate has a different region and scope.

## 4. US capacity

Rebuilt the 50-state wind series from the [October 2026 EIA-860M workbook](https://www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx)
on 20 December. In Operating and Retired, sum onshore and offshore nameplate MW with
operating year ≤ Y and retirement year blank or > Y. All 27 totals agree with
`us_wind_capacity_eia_vs_doe_2000_2026.csv`. No EIA number changes.

For the second source use DOE and Berkeley Lab, *Wind Capacity Growth*, column B
(cumulative GW × 1,000). The [2026 edition](https://eta-publications.lbl.gov/sites/default/files/2026-08/data_file_land-based_wind_energy_technology_update_2026_edition_public_0.xlsx)
covers 2000–2025 in rows 31–56. The [2024 edition](https://eta-publications.lbl.gov/sites/default/files/2024-12/land-based_wind_market_report_2024_edition_data_file.xlsx)
confirms all 24 early values in rows 31–54. Both use ACP. The two editions check
for revisions, while EIA and DOE provide the independent comparison.
The tests preserve the earlier workbook values in GW.

Use 100 × (EIA − DOE) / DOE before rounding. EIA is lower in all seven
years outside ±1%. Section 5 shows the positive shortfalls. The October 2026
observation of 168,020.5 MW is partial. The DOE year-end figure and difference
are **not established**, so the numeric fields stay empty.

### Check against the original 2000 returns

The archive predates the combined Form 860. On the **Existing Generators** tab
of each workbook, select prime mover WT, exclude retired status RE and sum
nameplate kW. Include non-retired standby units for this inventory check.

| Return | Workbook and field | kW by status | Total kW |
| --- | --- | --- | ---: |
| [860A utility](https://www.eia.gov/electricity/data/eia860/eia860a/eia860a2000.zip) | ExistingGenerators2000.xls, EXISTING_NAMEPLATE | OP 70,627 + SB 200 + SD 150 | 70,977 |
| [860B nonutility](https://www.eia.gov/electricity/data/eia860/eia860b/eia860b2000.zip) | generator.xls, NMPLATERTG | OP 2,273,992 + CS 15,510 + SB 23,400 + OS 9,800 | 2,322,702 |

Together these give 2,393.679 MW, **9.921 MW below** today's reconstruction
and **108.321 MW below** DOE. Using those returns would widen the gap.
The later 2001 inventory moves the estimate in the opposite direction.
Neither vintage identifies the missing projects.

## 5. Project dates and remaining capacity gaps

**Project dates account for most of the gap in 2020–2023.** EIA dates a unit from the start of
commercial operation. The US Wind Turbine Database (USWTDB) gives the year a project "became
operational and began providing power", and says that in some cases this is the year the turbine
was erected. A project finished in December can therefore be a year or more later in EIA.

| Year-end | Gap, MW | Projects EIA dates later | Their MW | Left, MW | Left, % of DOE | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2000 | 98.4 | 0 | 0.0 | 98.4 | 3.93 | not established |
| 2001 | 274.7 | 3 | 215.0 | 59.7 | 1.42 | partly explained |
| 2005 | 289.9 | 3 | 192.6 | 97.3 | 1.08 | partly explained |
| 2020 | 3,247.9 | 13 | 3,064.1 | 183.8 | 0.15 | explained to within 1 % |
| 2021 | 3,124.8 | 8 | 2,384.4 | 740.4 | 0.54 | explained to within 1 % |
| 2022 | 2,240.9 | 5 | 1,454.2 | 786.7 | 0.55 | explained to within 1 % |
| 2023 | 2,084.1 | 8 | 1,526.2 | 557.9 | 0.37 | explained to within 1 % |

- **EIA's own files show it.** All 13 projects of 2020 were on the Planned tab of EIA's December 2020
  file, three of them as "construction complete, but not yet in commercial operation". Of the 21
  project rows for 2021 to 2023, 15 were on the Planned tab of their December file, three were on the
  Operating tab with a date EIA has since moved later (High Lonesome, from July 2021 to July 2023, in
  two years; Azure Sky, from April 2023 to August 2024), and three had no wind unit in the file.
- **2005.** Three projects were planned for December 2005 and entered commercial operation in February
  to April 2006. EIA's 2005 file lists two of them as built but not yet commercial.
- **2000 and 2001.** An earlier version of the table gave the units retired before 2002, which EIA does
  not list, as the cause. EIA's 2001 file was made before that cut-off and gives 3,918.3 MW for 2001,
  against 3,920.3 MW today, so this does not explain 2001. For 2000 the 2001 file holds 43.7 MW more
  than today's file. The cause of the remaining 54.7 MW is not established.

Other causes checked:

| Cause | Result |
| --- | --- |
| Retirements | Wrong direction. From 2011 to 2020 EIA retired 1,118 MW; the DOE additions less the change in the DOE total give 1,552 MW removed |
| Partial repowering | DOE counts 280 MW added by partial repowering up to 2020 and 536 MW up to 2023. How much of it EIA holds is not established. It could be part of what is left |
| Small turbines | EIA leaves out plants below 1 MW. USWTDB projects below 1 MW with no EIA code total 54 MW |
| AC or DC rating | Not a cause: the DC capacity column is blank for every wind unit |
| Retired in EIA, still standing in USWTDB | 49 MW in 2020, 344 MW in 2023. Could be part of what is left |
| Offshore, Puerto Rico | Offshore is in both totals. Puerto Rico is left out of the EIA series |

Limits: the DOE file gives totals, not projects, so the project dates come from USWTDB, which uses the
same industry source (American Clean Power) for part of its data. USWTDB lists only turbines standing
today, so for 2001 and 2005 the projects were read from the EIA-860 annual files. The opposite case,
projects EIA dates earlier, cannot be counted reliably, because a full rebuild changes the USWTDB year.
The same rule leaves less than 1 % in every year from 2014 to 2025.

Rebuild `us_wind_capacity_gap_by_year.csv` and `us_wind_capacity_gap_projects.csv`
with `python -m worldenergydata.wind.capacity_gap EIA_DIR data/modules/wind`, where `EIA_DIR`
holds the EIA files named in the JSON record.

## Continual improvement

Revisit the unresolved costs when BVG publishes a lease breakdown or IRENA
publishes separate scope amounts for the same group of projects.
