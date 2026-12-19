# Offshore wind: cost basis, 2025 cost series, limits and capacity check

Four datasets in `data/modules/wind/`, all read on 19 December 2026. Each has a JSON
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
total. Seven years differ by more than 1%, all with EIA below DOE: 2000 and 2001 are
explained in direction only (EIA's Retired tab starts in 2002), and 2005 and 2020 to 2023
are marked "not explained".
