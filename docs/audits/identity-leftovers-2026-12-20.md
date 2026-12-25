# Identity sweep leftovers (PRO-106)

This note closes the open items in `identity-sweep-2026-12-20.md` (job PRO-106, issue #2502). Each correction has at least one test in `tests/unit/audit/test_identity_leftovers_pro106.py`. All 12 tests fail against main's source and pass on this branch.

## Corrections and their effect on net present value

| Item | Before | After | Effect on NPV |
|---|---|---|---|
| fieldecon fixed operating cost | `fixed_opex_usd` written as 0.0 | `FIXED_OPEX_MM_PER_YEAR` / 12 in every month from the first to the last producing month (oil or gas), including a month with no production row | NPV falls by the present value of the fixed cost. For 10 years of production at 10 %: dry 64.726, subsea15 161.814 and subsea20 258.902 million USD. |
| fieldecon facilities CAPEX | `facilities_capex_usd` written as 0.0 | `SURF_PER_WELL_MM` × wells when the timeline supplies `completions_monthly`. Without it the cost is left out, and `engine.cost_notes`, the convenience frame's `attrs["cost_notes"]` and each reference chain's `cost_notes` say so. | NPV falls by the present value of the SURF cost when wells are supplied. No shipped caller supplies wells yet, so the note is recorded and the value is unchanged. |
| `ArpsDeclineCurve.simulate` | `cumulative_bbl` summed rates below the economic limit: 9,508 bbl against an EUR of 5,000 bbl | Only months at or above the limit are counted: 4,289.9 bbl for the same case. `rate_bbl` is unchanged. | None. `simulate` returns no NPV, and EUR is unchanged. |
| `brazil_anp` concession royalty | One band rate applied to all revenue, so the royalty rose from 5 % to 7.5 % between 5,000 and 5,001 bpd | Bands are applied to slices of the rate and the royalty uses the blended rate, which is continuous | At or below 5,000 bpd there is no change. Above that the royalty is lower: at 20,000 bpd it is 7.5 % instead of 10 %. Net income on 100 million gross rises by 2.5 million × (1 − 0.34) = 1.65 million when special participation does not change. The bands remain illustrative. |
| `fieldecon.core.financial.calculate_npv` | Refused annual rates above 1.0 | Accepts any finite rate at or above −1.0 | None for rates up to 100 %. Feeding back an internal rate above 100 % now gives zero present value instead of an error. |
| `bsee EconomicMetrics.calculate_npv` | `IndexError` on every call (`npf.npv` returns a scalar) | Returns the NPV of `net_income` at the end of each year for `years_from_start` years | A value now exists where none could be computed: 173.554 for 100 a year over 2 years at 10 %. |
| `sodir NorwayNPVCalculator.calculate_taxes` | 56 % special tax on income × (1 − 0.22): total 65.68 % | 56 % on the same base as the 22 % CIT: total 78 % | After-tax cash falls by 12.32 % of positive taxable income in each year. NPV falls by 12.32 % of the present value of that income. |
| bsee `high_performance.py` `BOE_TOTAL` | `GAS_VOLUME / 6000` with gas in Mcf | `GAS_VOLUME / 6` | None. The column feeds no NPV and no committed output. |

Table 1. Corrections, their inputs and their present-value effect. Fixed-cost present values use `calculate_npv` with monthly discounting from month 0.

## Barrels of oil equivalent

The desk decision keeps two bases. `common/units.py` now names both:

- `MCF_PER_BOE_REPORTING` = 6.0 is the reporting convention of companies and reserves statements. It is also Bcf per MMboe.
- `MCF_TO_BOE_ENERGY` = 0.178621 boe/Mcf (5.598 Mcf/boe) is the heat-content basis.

`BOE_BASIS_REPORTING` and `BOE_BASIS_ENERGY` are the labels a result carries.

Every ÷ 6 site now uses `MCF_PER_BOE_REPORTING`, and no published number changes. The sweep counted 27 sites. A search for gas divided by 6 finds 26:

| Package | File | Sites |
|---|---|---:|
| bsee | `reports/comprehensive/hierarchical_aggregator.py` | 4 |
| bsee | `reports/comprehensive/templates/economic_models.py` | 3 |
| bsee | `reports/comprehensive/templates/economic_goby.py` | 2 |
| bsee | `reports/comprehensive/templates/economic_calculations.py` | 1 |
| bsee | `reports/comprehensive/templates/economic_well_analysis.py` | 1 |
| bsee | `reports/comprehensive/report_builder.py` | 1 |
| bsee | `lower_tertiary/npv.py` | 2 |
| sodir | `analysis.py` | 5 |
| sodir | `cross_regional.py` | 2 |
| sodir | `visualization.py` | 2 |
| sodir | `npv_norway.py` | 1 |
| sodir | `field_concept.py` (`_GAS_BCF_PER_MMBOE`) | 1 |
| production | `unified/cross_basin.py` | 1 |

Table 2. Sites on the reporting basis.

The DataFrames from `cross_basin.compare_cumulative_eur`, `lower_tertiary.npv` (monthly) and `high_performance.process_production_chunk` carry `attrs["boe_basis"]`. The other sites return dicts or table rows whose keys feed published reports. Their basis is fixed by the named constant, but no new key was added, because a new key would change those report schemas.

### Places where two bases meet

No comparison in the code combines an energy-basis boe with a reporting-basis boe:

- The only energy-basis user is `bsee.pipeline.adapters.units.gas_mcf_to_boe`, and no module calls it.
- `cross_regional.py` and `visualization.py` compare SODIR and BSEE values, and both sides use 6:1.

Three places use a factor from neither basis or have an unconfirmed unit. They are listed here and not changed:

- texas_rrc `production_processor.py` `mcf_to_boe` = 0.1714 (5.834 Mcf/boe). It feeds `production_atlas.atlas` boe. It is a third basis with no recorded source.
- sodir `datasets.py` `boe_production` = oil + gas / 6000. The gas unit is not declared, so the factor is not confirmed.
- `lower_tertiary/npv.py` charges `opex_per_boe` on a 6:1 boe. The basis of the cost input is not recorded.

## Norwegian tax rate

- The repository records one source: `fieldecon/fiscal/decks/norway.yml`. Its `source_url` is the norskpetroleum.no petroleum-tax page, `effective_date` is 2026-07-03, and the note reads "78% marginal regime (22% CIT + 56% special petroleum tax)".
- `npv_norway.py` gave 65.68 %, which disagrees with that record. It now gives 78 %, which equals the deck's `marginal_rate`. The test compares the calculator with the deck.
- The record is a summary page. The petroleum tax act was not consulted, so the deck's three rates are confirmed only against that page.

These Norwegian rates have no recorded source and are not confirmed:

- ukcs `analysis/cross_basin_example.py` `NCS_UPLIFT_RATE` = 0.718. The comment calls it an uplift allowance.
- `production/unified/cross_basin.py` `tax_rate` = 0.78. Its comment matches the deck, but it cites no source.

## Not changed

- An fieldecon `sliding_scale` royalty deck still applies one band rate to all revenue. No shipped deck uses it, and `test_deck_parity` now checks that rule directly.
- Facilities CAPEX for shipped reference chains is still left out, because they have no well count. Each result now says so.
