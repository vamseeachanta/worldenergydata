# Offshore wind: cost basis, 2025 cost series, limits and capacity check

Datasets in `data/modules/wind/`, all read on 19 December 2026. Each has a JSON
file of the same name with source addresses, licence or terms, row counts and the
SHA-256 of every file read. Tests are in `tests/unit/wind/test_offshore_data_2431.py`.

## 1. Cost basis: `offshore_wind_cost_basis_2024usd.csv`

NREL (2023 USD), BVG (2024 GBP) and IRENA (2024 USD) on one basis:
**USD, 2024 prices, construction capex before the lease price, construction financing
and the decommissioning provision.** `worldenergydata.wind.cost_basis` computes every
row from `offshore_wind_cost_basis_inputs.json`; no result is typed in.

| Figure | Source value | On the common basis (USD per kW, 2024) |
| --- | --- | --- |
| NREL fixed-bottom reference | 5,411 USD/kW, 2023 USD | 5,002.3 |
| BVG UK reference farm | 3,470,000 GBP/MW, 2024 GBP | 4,431.7 |
| IRENA global average, 2024 | 2,852 USD/kW, 2024 USD | 2,852 (no scope step could be sourced) |

Steps, in order: scope items (NREL slide 37: lease 167, construction financing 240,
decommissioning 145, all 2023 USD per kW); per MW to per kW; price index (US CPI-U
annual average, BLS, 304.702 for 2023 and 313.689 for 2024); exchange rate (IRS yearly
average, 0.783 GBP per USD for 2024).

- BVG: finance and decommissioning are outside its CAPEX total by its own definition
  (no step). Its table has no lease line; the row says the lease is unsourced and
  the figure is left as published.
- IRENA: no lease, financing, decommissioning or transmission line is given, and IRENA
  says transmission inside total installed cost depends on the country. Each is left
  unadjusted and marked so. The IRENA figure is a world average of projects built in
  2024, not a reference farm, so it does not compare like for like with the other two.
- CPI-U is a general price index, not an index of offshore wind costs. It is a stated
  choice.

## 2. IRENA yearly series: `irena_offshore_installed_cost_2010_2025_usd2025.csv`

IRENA published *Renewable power generation costs in 2025* in July 2026. Offshore
wind: 2,931 USD/kW in 2025. The edition restates every year in 2025 USD, so this is a
new file. Do not mix it with `usd_per_kw_2024` in the 2010 to 2024 file (for example 2024
is 2,852 there and 2,921 here). Values are the printed labels of Figure 4.3 (page 81).
The text says the 2024 to 2025 change is a fall of 0.3%; the labels give a rise of 0.34%.
Both are recorded as published. IRENA web pages answered HTTP 403 to automated requests
and were not used; the PDF address served the file.

## 3. Limits: `offshore_wind_limits_2026.csv`

Latest public figure for each of the five limits in Part 1D, dated after
19 December 2025. Four have a like-for-like or partly comparable source. Ports have none:
the only port figure found is for Europe (WindEurope, 16 November 2026), and the US
figure in Part 1D (USD 22 billion) has no source dated after 19 December 2025. Trade-press rows
are marked `secondary`.

## 4. US capacity: `us_wind_capacity_eia_vs_doe_2000_2026.csv`

EIA year-end capacity (Form EIA-860M inventory, October 2026 file, onshore plus offshore,
nameplate MW, 50 states) against the cumulative US wind capacity in the DOE and Berkeley
Lab *Land-Based Wind Energy Technology Update: 2026 Edition* data file (sheet
Wind Capacity Growth, CC BY 4.0). 26 of the 27 years have both values; 2026 has no DOE
total. Seven years differ by more than 1%, all with EIA below DOE. Section 5 gives the cause.

## 5. Cause of the capacity gaps: `us_wind_capacity_gap_by_year.csv`, `us_wind_capacity_gap_projects.csv`

**The main cause is the date each source gives a project.** EIA dates a unit from the start of
commercial operation. The US Wind Turbine Database (USWTDB) gives the year a project "became
operational and began providing power", and says that in some cases this is the year the turbine
was erected. A project finished in December can therefore be a year or more later in EIA.

| Year-end | Gap, MW | Projects EIA dates later | Their MW | Left, MW | Left, % of DOE | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2000 | 98.4 | 0 | 0.0 | 98.4 | 3.93 | not established |
| 2001 | 274.7 | 3 | 215.0 | 59.7 | 1.42 | partly explained |
| 2005 | 289.9 | 3 | 192.6 | 97.3 | 1.08 | partly explained |
| 2020 | 3,247.9 | 13 | 3,064.2 | 183.7 | 0.15 | explained to within 1 % |
| 2021 | 3,124.8 | 8 | 2,384.4 | 740.4 | 0.54 | explained to within 1 % |
| 2022 | 2,240.9 | 5 | 1,454.2 | 786.7 | 0.55 | explained to within 1 % |
| 2023 | 2,084.1 | 8 | 1,526.3 | 557.8 | 0.37 | explained to within 1 % |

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
  than today's file; the other 54.7 MW has no source.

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

Rebuild with `python -m worldenergydata.wind.capacity_gap EIA_DIR data/modules/wind`, where `EIA_DIR`
holds the EIA files named in the JSON record.
