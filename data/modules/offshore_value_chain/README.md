# Offshore value chain: company figures

Sourced 2025 figures for the six roles in the offshore oil and gas supply chain:
operators, drilling contractors, well services, subsea, floating production and
support vessels. See the
[coverage review](../../../docs/data-coverage/offshore-value-chain-2026-12.md)
for what the repository holds in each role and what is missing.

| File | One row is |
| --- | --- |
| `curated/company_metrics.csv` | One figure for one company and one period, with its source |
| `curated/company_financials.csv` | One company, year and reported segment, 2019 to 2025: revenue, orders and backlog |
| `curated/sbm_offshore_fleet.csv` | One floating unit in SBM Offshore's 2025 annual report |
| `curated/offshore_production_by_operator.csv` | One operator, region and year: US Gulf, Brazil and Norway, 2019 to 2025. See [production notes](PRODUCTION.md) |
| `curated/company_reported_production.csv` | One company, year and scope, as the company reports it |
| `curated/world_offshore_production.csv` | One published world offshore total |
| `curated/world_offshore_search_log.csv` | One publisher checked for a world offshore series |
| `curated/fpso_fleet.csv` | One floating unit in the fleets of nine other companies |
| `curated/fpso_fleet_counts.csv` | One published fleet count, and the units it covers |
| `curated/support_vessels.csv` | One offshore support vessel |
| `curated/support_fleet_counts.csv` | One company: the fleet count it reports and the vessels listed here |

- `BASIS` says what the figure covers. Do not rank companies across different
  bases: total-company revenue, a segment and a product line are not comparable.
- `boe` includes gas. `b/d` is liquids only.
- For units under construction, `FIRST_PRODUCTION_YEAR` is the planned year.
- Figures are copied, not estimated. A company without a sourced figure has no row.

## Yearly company financials

`company_financials.csv` covers SLB, Baker Hughes, Halliburton, Weatherford,
TechnipFMC, SLB OneSubsea, Aker Solutions, Subsea7, Saipem, McDermott, Innovex,
and Dril-Quip up to its 2024 merger with Innovex. Amounts are in millions of the
reported currency.

- `company_financials.rank_companies` raises an error rather than rank across
  bases, currencies or kinds of backlog.
- `BACKLOG_MEASURE` separates a company's order backlog from the remaining
  performance obligations in its accounts. They are not the same figure.
- A blank means the figure was not published or not found. `MISSING_REASON`
  says which.
- Baker Hughes reports subsea equipment together with surface pressure
  equipment, so its product line overstates subsea.
- TechnipFMC revenue for 2019 and 2020 is restated without Technip Energies,
  which it spun off in 2021. Its 2019 segment orders and backlog are as first
  reported. `NOTES` records such choices row by row.
- McDermott published no annual report after 2019. SLB OneSubsea began in
  October 2023; its figures come from Aker Solutions, which owns 20%.
- The Saipem and Subsea7 merger had not closed on 18 December 2026. The
  [European Commission review][saipem7] was paused in August, and trade press
  expects [completion in early 2027][saipem7b]. The two stay separate here.

[saipem7]: https://www.offshore-mag.com/business-briefs/company-news/news/55403333/european-commission-suspends-in-depth-review-of-saipemsubsea7-merger
[saipem7b]: https://www.imarinenews.com/41197.html

## Floating production fleets

`fpso_fleet.csv` covers MODEC, BW Offshore, Yinson, Bumi Armada, Bluewater, MISC,
Altera, ExxonMobil Guyana and CNOOC. Load it with
`worldenergydata.offshore_value_chain.fpso_fleet`.

- **`FLEET` is not the owner.** It is the company whose fleet list names the unit.
  MODEC, for example, lists units it only operates. Use `OWNER` and `OWNERSHIP`.
- `OWNERSHIP` is `owned`, `part_owned`, `operated_only`, `built_for_client` or
  `not_stated`. `owned` means the source calls it the company's own unit; a
  partner's share may not be given there.
- **Do not add this table to `sbm_offshore_fleet.csv`.** Liza Destiny, Liza Unity,
  Prosperity, ONE GUYANA and Kikeh are in both. SBM Offshore sold the four Guyana
  units to ExxonMobil Guyana and still operates them.
- For units under construction, the year and capacities are planned values.
- Counts use each company's own date, given in `AS_OF`. MODEC's 18 units
  (December 2024) and 21 units (April 2026) are both its own figures.

Gaps: Petrobras reports 29 owned and 20 leased platforms but names none, so it has
no rows. CNOOC names one unit. Altera gives no status. Most Bumi Armada rows have
no client, field or capacity.

## Support vessels

Load these with `worldenergydata.offshore_value_chain.support_vessels`;
`coverage()` compares the vessels listed with the count each company reports.

- **`FLEET` is the company whose public list names the vessel.** Most lists do not
  say which vessels are owned, chartered in or managed, so `OWNERSHIP` is often
  `not_stated`. SEACOR Marine's filing says it owns every vessel it operates.
  `REGISTERED_OWNER` comes from the DNV class register.
- **`SPEC_BASIS = sister_vessel` marks approximate values.** Deck area, bollard
  pull and DP class then come from a data sheet that shows another vessel and calls
  this one "similar". Year built, flag and IMO number are the vessel's own.
- A blank IMO number means none was found.
- `STATUS` is `not_stated` unless the source says the vessel is being built. The
  lists do not say which vessels are working or laid up.
- Counts and lists have different dates. `GAP_REASON` explains each difference.

Gaps: there are no vessels for Edison Chouest, Harvey Gulf or Rem Offshore. The
Bourbon rows are the vessels named in its data sheets, not its whole fleet.
