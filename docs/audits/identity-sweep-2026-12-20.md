# Identity sweep · 20 December 2026

**Five identities failed on synthetic inputs and are corrected; six further findings and eight unit-constant differences are listed below.**
The checks hold for any valid input: present value at 0 % is the plain sum, the internal rate gives zero present value, a delay of one year gives one year of discounting, cumulative production is the sum of the rates, and EUR is never negative (issue #2502, job PRO-97).

## Corrected

| Function | Identity | Main | Corrected |
|---|---|---|---|
| `fieldecon.analysis.cashflow.CashflowEngine.generate_monthly_cashflow` | host CAPEX rows add up to the deck's 300 million USD | 300 (million-USD figures added as USD) | 3.0e8 USD |
| `sodir.npv_norway.NorwayNPVCalculator` (`_build_capex_dataframe`) | a CAPEX schedule in million USD lowers the USD present value | 1,700 million USD moved NPV by 874 USD | converted to USD; `summary()["npv_mmusd"]` is now in million USD |
| `NorwayNPVCalculator._calculate_profitability_index` | each benefit is discounted in its own year | 1.04247 (positive flows re-indexed from year 0) | 0.86154 |
| `sodir.forecasting.ProductionForecaster.calculate_eur` | history is counted once | 10,286.5 for a 5,516.6 case | forecast starts after the fitted history |
| `DeclineCurveAnalyzer.calculate_eur` (bsee package and `modules` copy) | EUR is the rate integral to the limit and never negative | 365²/12 times too large; negative for qi below the limit or b ≥ 1 | Arps integral in the monthly volume unit; 0 below the limit; refused when no finite EUR exists |

Table 1. Corrected identities. The magnitudes are from the tests named PRO-97.

The UKCS reference report keeps its scale-defect notice when its committed facts carry the unconverted host CAPEX. Those facts came from a live NSTA run, which this change cannot repeat offline. New runs report the converted value.

## Open

PRO-106 closes the items below; see `identity-leftovers-2026-12-20.md`.

- `fieldecon` cashflow: `fixed_opex_usd` and `facilities_capex_usd` are written as 0.0, although `FIXED_OPEX_MM_PER_YEAR` and `SURF_PER_WELL_MM` are read. The applied basis needs an owner decision.
- `production.forecast.decline.ArpsDeclineCurve.simulate`: `cumulative_bbl` runs over the whole horizon and can exceed `eur_bbl` (9,508 against 5,000 for qi 1,000, Di 0.1, limit 500). The docstring states this; one object still reports both numbers.
- `brazil_anp` concession royalty: a band rate applies to all revenue, so net income falls by 2.7 % between 5,000 and 5,001 bpd. The bands are flagged as illustrative.
- `sodir` Norwegian tax: the special tax is applied to income × (1 − 0.22), which gives 65.68 %; the code comment expects about 78 %. The applicable rule and rate are not established here, because the tax act was not consulted.
- `fieldecon.core.financial`: an annual internal rate above 100 % cannot be fed back into `calculate_npv`, which refuses rates outside −1 to 1.
- `bsee.reports.comprehensive.models.EconomicMetrics.calculate_npv` raises `IndexError` on every call.

## Unit constants

The canonical boe factor is `MCF_TO_BOE` = 1036 × 1000 / 5.8e6 = 0.178621 per Mcf (5.598 Mcf/boe), from `common/constants.py`.

| Location | Value | Canonical | Relative difference |
|---|---:|---:|---:|
| Gas ÷ 6 to boe: `production/unified/cross_basin.py`, 15 bsee sites (`lower_tertiary/npv.py`, comprehensive report templates and models, `hierarchical_aggregator.py`, `report_builder.py`), 11 sodir sites (`npv_norway.py`, `field_concept.py`, `visualization.py`, `cross_regional.py`, `analysis.py`) | 0.166667 | 0.178621 | −6.69 % |
| Gas ÷ 6000: bsee `high_performance.py`, sodir `datasets.py` (gas unit not declared) | 0.000167 | 0.178621 per Mcf | −6.69 % and a factor of 1e-3 if the gas is in Mcf |
| texas_rrc `production_processor.py` `mcf_to_boe` | 0.1714 | 0.178621 | −4.04 % |
| sodir `npv_norway.py` BCF to billion Sm³ | 0.0283 | 0.0283169 | −5.9e-4 |
| sodir `field_processor.py`, `discovery_processor.py` `BILLION_SM3_TO_BCF` | 35.3 | 35.3147 | −4.2e-4 |
| sodir `field_processor.py`, `discovery_processor.py` `SM3_TO_BARRELS` | 6.29 | 6.2898 | +3.2e-5 |
| bsee `field_revenue.py` `MCF_TO_MMBTU` | 1.037 | 1.036 | +9.7e-4 |
| spain `cores_loader.py`, production `spain_cores_adapter.py` GWh to Mcf | 3290 | 3,412,142 / 1036 = 3293.6 | −1.1e-3 |

Table 2. Unit constants that differ from `common/units.py` and `common/constants.py`. Fifteen other constants agree within 1e-5.

The 6 Mcf/boe convention is a different energy-equivalence basis, not a rounding of the canonical factor. Which basis each report uses needs an owner decision before the call sites change.

## Checks that held

Present value at 0 % equals the sum for every NPV function tested: common, economics (DCF and mid-year), fieldecon (monthly, annual and trimmed), bsee and sodir. Feeding each internal rate back in gives a present value within 1e-12, apart from the fieldecon domain limit above. Prepending a zero year divides the present value by (1 + r). Present value does not fall with price in the DCF schedule, the fieldecon engine or sodir. In the decline functions, `annual_average_rates`, `programme_rate` and the fieldecon cumulative match independent sums.
