# Other large energy and industry projects

The [project table](megaprojects_energy_industry_projects.csv) holds 63 projects approved in 2000 or later. They span seven kinds and 27 countries or cross-border pairs, which name 29 countries. Table 1 counts each country of a cross-border pair. Every row has a size and unit, an approval date, a start year, a cost at approval and a latest or final cost, each with currency and money year. The [source register](megaprojects_energy_industry_projects_sources.csv) has 334 references. It records 299 opened on 29 December 2026 and 33 on 30 December 2026. The other two could not be opened, and each figure they support also has an opened source.

## 1. Coverage on 30 December 2026

**Table 1. Projects by kind**

| Kind | Projects | Countries | Final cost published | Median cost growth, % | Range, % | Comparable schedules |
|---|---:|---:|---:|---:|---|---:|
| carbon_storage | 4 | 3 | 2 | 10.5 | -9.6 to 43.4 | 4 |
| hv_power_link | 13 | 11 | 6 | 11.2 | -25.7 to 74.5 | 8 |
| hydro_power | 11 | 7 | 4 | 51.3 | -11.5 to 378.4 | 6 |
| hydrogen_ammonia | 8 | 5 | 1 | 28.7 | 0.0 to 58.5 | 3 |
| nuclear_power | 8 | 6 | 2 | 63.7 | -1.2 to 300.0 | 4 |
| offshore_wind | 9 | 6 | 1 | 0.0 | -3.8 to 48.0 | 6 |
| refinery_petrochemical | 10 | 9 | 0 | 46.9 | 0.0 to 110.2 | 6 |

Cost growth is the latest or final cost against the cost at approval, in the same currency. It is not inflation adjusted. Medians and ranges use the stored one-decimal `COST_GROWTH_PCT`; for an even count we average the middle two and round half up to one decimal. The hydro median uses ten comparable projects. The middle values are 47.1 and 55.4, giving 51.25 before rounding. Under status, 48 projects are operating, 6 are partially operating and 9 are under construction. For 12 projects the latest published figure repeats the approval budget, so growth of 0 % means the budget was restated, not that a final account was audited. Sources report final, actual or completion costs for 16 projects (`LATEST_COST_IS_FINAL`). Of those, 15 have same-currency growth. Punatsangchhu-II has no growth comparison. The remaining 47 projects have `provisional` growth.

The table is a public sample, not a census. It favours projects whose owners, regulators, audit offices or lenders publish both figures. World Bank completion reports, the UK National Audit Office, the French Cour des comptes, Canadian provincial regulators and auditors, Indian cabinet releases and SEC filings supply many of them. Projects whose only later figures are one partner's share, a financing package or an unattributed press estimate were left out. Examples are Vogtle 3 and 4, Viking Link, Vineyard Wind 1 and the Grand Ethiopian Renaissance Dam. Carbon storage has only four rows for this reason.

## 2. Schema and rules

**Table 2. Input fields**

| Columns | Meaning |
|---|---|
| `MEGAPROJECT_ID`, `MEGAPROJECT`, `KIND`, `COUNTRY`, `OWNER` | Stable key, public name, one of the seven kinds, host country (a cross-border link names both, e.g. `France and Ireland`) and owner or sponsors. |
| `SIZE`, `SIZE_UNIT` | `MW` for generation, link transfer capacity or electrolyser input; `bbl/d` for refinery crude throughput; `ktpa` for product capacity (ethylene, polymers, ammonia, urea, hydrogen); `MtCO2/yr` for capture or injection capacity. |
| `APPROVAL_DATE`, `APPROVAL_YEAR`, `APPROVAL_EVENT` | Date and year of the final investment decision or binding approval, and what the event was (owner decision, cabinet sanction, regulator approval, lender board approval). |
| `STARTUP_PLANNED`, `STARTUP_ACTUAL`, `STARTUP_EXPECTED` | Planned and actual dates must describe the same milestone, such as first power, operation, full commissioning or delivery. Record the latest expected milestone for unfinished projects. One of actual or expected is required. When the plan gives completion and only first power has happened, the plan goes in `NOTES` (Coastal Virginia and He Dreiht). An actual start may not lie after today, and none may lie before approval. |
| `ANNOUNCED_COST_*` | Cost at approval: millions of the stated currency, ISO currency code, money year and whether the figure is approximate. |
| `LATEST_COST_*`, `LATEST_COST_DATE`, `LATEST_COST_IS_FINAL` | Latest published or final cost, with the date it was published. Final is allowed only for an operating project whose source states a final, actual or completion cost. The cost date may not lie before the approval date (compared at the shorter precision) or after today. |
| `COST_SCOPE`, `COST_SCOPE_CLASS` | Describe what both figures cover and choose `whole_project` or `construction_only`. Keep contributions, portions, partner shares, debt, equity and financing amounts in `NOTES`. The validator checks for these even without a named partner, and rejects any percentage other than 100 % (including `pct` and `pct.`). State the total immediately before its treatment of financing, as in "Total project cost including interest during construction" or "Whole plant excluding financing costs". A total may also include or exclude a grant, a debt service reserve or an allowance for funds used during construction (AFUDC). Each fails as a standalone cost, as do financing and interest during construction (IDC). Named exclusions such as "Cost excluding the federal loan guarantee" leave the rest of the scope subject to validation. The checks treat straight and curly apostrophes alike and read hyphens and repeated whitespace as spaces. Check the wording against the source before using the figure. |
| `FINANCING_COSTS` | Use `included` or `excluded` only when the evidence establishes the same treatment of interest during construction for both costs. The flag must agree with each explicit financing, interest or AFUDC clause in `COST_SCOPE`. If treatment differs or is uncertain, use `not_stated` and record the basis of each observation in `NOTES`. A grant alone does not establish interest treatment. |
| `STATUS`, `NOTES` | `operating`, `partially_operating`, `under_construction`, `suspended` or `cancelled`, and qualifications such as differing price bases. |

**Derived values.** `COST_PER_UNIT` is the latest cost (or the approval cost when no latest exists) in whole currency units per one `SIZE_UNIT`, for example GBP per MW. `COST_GROWTH_PCT` is latest against approval in the same currency, with `COST_GROWTH_BASIS` set to `final_vs_approval` or `provisional`. `SCHEDULE_SLIP_MONTHS` compares planned and actual dates for the same milestone, at month precision when both have a month, otherwise in whole years. No exchange rate or inflation adjustment is applied.

Of the 37 comparable schedules, 10 have month precision and 27 have year precision. A 12-month slip at year precision means the project reached the milestone in the following calendar year.

- **Western HVDC Link** was due for delivery in late 2015. Formal contractor handover on 22 November 2019 gives (2019 - 2015) × 12 = 48 months at year precision. Ofgem classifies one-way operation from October 2018 and two-way operation from June 2019 as early use.
- **Olmeca** had a construction completion target of May 2022. The table records first fuel production in August 2024. The construction target stays in `NOTES` and the schedule comparison is blank.
- **Site C** had a 2024 completion target. We use full operation of all six units in August 2025 as the completion milestone. The first unit began operating in October 2024. Some construction continued after full operation.
- **Fécamp** had a 2023 commissioning target and entered service in May 2024. First generation in July 2023 was an earlier milestone.
- **He Dreiht** produced first power in November 2025. The end-2025 target covered the whole farm. Commissioning was still in progress at the September 2026 inauguration, so there is no comparable slip.
- **Tarbela** uses completion of the last unit for both dates. May 2017 to October 2018 gives 12 + 5 = 17 months.

## 3. Read before comparing

- **Keeyask.** [Manitoba's 18 October 2024 filing, page 38](https://www.sec.gov/Archives/edgar/data/826926/000119312524239626/d832818dex991.htm) lowers the CAD 8,700 million control budget to a forecast of approximately CAD 8,200 million. [Legislative testimony](https://www.gov.mb.ca/legislature/hansard/43rd_1st/cc_03/cc_03.html) also describes this as a forecast. At 695 MW that gives CAD 11,798,561 per MW and 26.2% provisional growth over the CAD 6,500 million approval budget.
- **Western Alberta Transmission Line.** [Table 2 of the report for the Muskrat Falls inquiry, pages 35 and 36](https://www.muskratfallsinquiry.ca/files/P-00528.pdf#page=35), dated 15 October 2018, cites AltaLink's reconciliation application. We use its published December 2015 final total of CAD 1,667.8 million. The displayed line items sum to CAD 1,667.9 million. At 1,000 MW the reported total gives CAD 1,667,800 per MW. Growth of 11.2% uses the CAD 1,500 million estimate at approval in 2012. The table's January 2011 estimate predates approval.
- **Hywind Tampen.** The rate uses the 88 MW system capacity in [Equinor's opening announcement](https://www.equinor.com/news/20230823-hywind-tampen-officially-opened), which also reports the investment forecast.
- **Darlington refurbishment.** [Ontario Power Generation's Q1 update](https://www.opg.com/reporting/darlington-refurbishment-reports/news/darlington-refurbishment-performance-update-q1-2026/) reports a CAD 150 million underrun on a CAD 12,800 million budget. Subtraction gives an estimated CAD 12,650 million, or CAD 3,614,286 per MW over 3,500 MW. Growth is -1.2 %. The source reports the saving, so the inferred amount remains provisional.
- **Punatsangchhu-II.** The [July 2016 revision](https://www.pib.gov.in/newsite/PrintRelease.aspx?lang=2&reg=48&relid=147027) of INR 72,906.2 million used [March 2015 prices](https://eparlib.sansad.in/bitstream/123456789/65275/1/16_External_Affairs_15.pdf#page=68). [Druk Green's January 2026 tariff proposal, pages 3 and 6](https://era.gov.bt/wp-content/uploads/2026/01/PHPA-II-Domestic-Tariff-Proposal.pdf#page=3), gives the generation cost at completion. Hard cost of BTN 90,475.85 million plus BTN 43,500.75 million of construction interest gives BTN 133,976.60 million, or BTN 131,349,608 per MW over 1,020 MW. The transmission line costs another BTN 3,244.70 million and is excluded. The INR approval evidence does not separate transmission or interest. Financing remains `not_stated` for the pair. Growth and its basis are blank because the currencies differ.
- **Coastal Virginia Offshore Wind.** [Dominion’s Q3 2026 filing, Note 10](https://www.sec.gov/Archives/edgar/data/715957/000119312526440697/d-20260930.htm) reports approximately USD 11.7 billion excluding financing. The [earnings call](https://www.tradingkey.com/news/transcripts/262261526-) gives USD 11.65 billion for the same budget. The table uses the filing’s rounded estimate, which gives USD 4,500,000 per MW and 19.4% provisional growth against USD 9.8 billion. The [approval announcement](https://www.offshore-mag.com/renewable-energy/article/14280993/virginia-regulators-approve-10b-plan-for-nations-largest-offshore-wind-farm) leaves financing treatment unspecified, so the pair is `not_stated`. The growth calculation makes no adjustment for that uncertainty.
- **Other uncertain comparisons.** The Hinkley Point C and Talara approval figures lack a stated interest treatment. The evidence for Keeyask and the Shetland HVDC Link leaves it unclear for both figures. All four pairs use `not_stated`.
- **Money years differ.** The money year is the year the figure was stated unless the source names a price base. Hinkley Point C's GBP 18 bn is in 2016 prices and its GBP 35 bn in 2015 prices. Flamanville 3 compares EUR 3.3 bn (2005 euros) with EUR 13.2 bn (2015 euros), both excluding interest. The audit court's EUR 23.7 bn including interest is in the notes only.
- **Check financing for each pair.** Muskrat Falls uses CAD 6.2 bn and CAD 10.18 bn, both excluding financing. The figures including financing are in the notes.
- **Unit changes only.** Indian and Bangladeshi figures are converted from crore (ten million) to millions. CF Industries' expansion size converts 2.1 million short tons of ammonia to 1,905 ktpa. Urea plants are listed under hydrogen and ammonia with their urea output as size.
- **Approval events vary.** World Bank rows (Trung Son, Nam Theun 2, Bujagali, Eastern Electricity Highway) use the Bank Board approval date, because no owner decision date was found. Duqm uses the foundation stone and Ramagundam the project zero date. Longship uses the Norwegian parliament vote. Both Longship figures include ten years of operating costs, so its cost per unit is not a capital cost.
- **Upper and lower bounds.** "More than" or "within" figures (Duqm, Sasol Lake Charles, HURL Sindri) are flagged as estimates and keep the stated bound.

## 4. Validation

`validate` takes a table specification and two lists of CSV row dictionaries, one for projects and one for sources. Supply every input and source column as text. Use an empty string for an optional blank. Costs and sizes must be positive finite numbers without grouping separators. Reporting years have four digits. Planned and actual starts use `YYYY` or `YYYY-MM`.

Run `python -m worldenergydata.cost.megaprojects` to validate all three tables, or add `--write` to recompute the derived columns after editing. `tests/unit/cost/test_megaprojects.py` checks the schema, the required fields, the field-level citations and the derived values. It also checks that the table has at least 60 projects across six kinds and 20 countries.

## Continual improvement

Check revised budgets against the original scope and replace provisional figures when final accounts become public. Track first power and completion separately as more owners publish both dates.
