# Offshore value chain: company figures

Sourced 2025 figures for the six roles in the offshore oil and gas supply chain:
operators, drilling contractors, well services, subsea, floating production and
support vessels. See the
[coverage review](../../../docs/data-coverage/offshore-value-chain-2026-12.md)
for what the repository holds in each role and what is missing.

| File | One row is |
| --- | --- |
| `curated/company_metrics.csv` | One figure for one company and one period, with its source |
| `curated/sbm_offshore_fleet.csv` | One floating unit in SBM Offshore's 2025 annual report |
| `curated/support_vessels.csv` | One offshore support vessel |
| `curated/support_fleet_counts.csv` | One company: the fleet count it reports and the vessels listed here |

- `BASIS` says what the figure covers. Do not rank companies across different
  bases: total-company revenue, a segment and a product line are not comparable.
- `boe` includes gas. `b/d` is liquids only.
- For units under construction, `FIRST_PRODUCTION_YEAR` is the planned year.
- Figures are copied, not estimated. A company without a sourced figure has no row.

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
