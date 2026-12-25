# PRO-142: cash-flow basis, missing values and verdicts left by PRO-123

Issue #2521 (desk decisions on the items PR #2518 left). Branch `pro/PRO-142-cashflow-basis`.
Every test named here was run against `origin/main` first and failed there; the wrong
output on main is quoted.

## 1. Discounting loops checked

Rule: a rate must match the row period. Monthly rows take the monthly equivalent of the
yearly rate, m = (1 + r)^(1/12) - 1, so twelve monthly factors equal one yearly factor.
Search: every `(1 + rate) ** t`, `npf.npv`, `net_present_value`, `discounted_cash_flows`,
`mid_year_npv` and FieldEcon `calculate_npv`/`EconomicsQuery.npv` call in tracked Python files.

| File:function | Row period | Rate basis | Verdict |
|---|---|---|---|
| well_production_dashboard/views_main.py:WellDetailView.create_economic_section | month | 0.10 applied per row (10 % a month) | **Fixed**: monthly equivalent of 10 % a year; rate and period stated beside the NPV; IRR labelled a month with its yearly equivalent |
| well_production_dashboard/well_production.py:WellProductionDashboard.create_economic_metrics (via WellMetrics.calculate_npv) | month (BSEE monthly rows) | 0.10 per row | **Fixed**: monthly equivalent; `npv_basis` states the rate |
| well_production_dashboard/field_aggregation.py:FieldEconomicSummary.generate_summary (via calculate_field_npv) | month (payback counted in months) | 0.10 per row | **Fixed**: monthly equivalent; `npv_basis` added |
| well_production_dashboard/views_financial.py:EconomicMetricsCalculator.calculate_npv, well_production.py:WellMetrics.calculate_npv, field_aggregation.py:calculate_field_npv | any (rate per row) | caller's rate per row | Correct as adapters (docstrings now say the rate must match the row period); the defect was in the callers above |
| production/unified/cross_basin.py:fiscal_sensitivity | month | nominal 0.10 / 12 (10.47 % a year effective) | **Fixed**: (1.10)^(1/12) - 1. Feeds `reports/field_benchmark/` (regenerated, table 3) |
| ukcs/analysis/cross_basin_example.py:CrossBasinComparator._compute | month | nominal r / 12 | **Fixed**: (1 + r)^(1/12) - 1; three tests that pinned 0.12/12 = 1 % now use 1.01^12 - 1 |
| lower_tertiary/npv.py:summarize_field_financials | calendar month from first oil | (1 + r)^(1/12) - 1 | Correct |
| bsee/analysis/financial/cash_flow_calculator.py:calculate_financial_metrics, calculate_npv, MIRR | month | get_monthly_discount_rate = (1 + r)^(1/12) - 1 (finance and reinvest rates likewise) | Correct |
| fieldecon/core/financial.py:calculate_npv, calculate_trimmed_npv, excel_like_mirr, calculate_all_metrics | `period` argument (monthly/annual) | (1 + r)^(1/12) - 1 for monthly | Correct |
| fieldecon/core/cashflow_mcp.py:mcp_tool; fieldecon/api.py:EconomicsQuery; fieldecon/analysis/cashflow.py:calculate_npv; fieldecon/fieldecon.py router | via fieldecon.core.financial with explicit period | as above | Correct |
| bsee/analysis/production_api12.py:calculate_npv / calculate_npv_with_citations; npv_sensitivity_export.py | monthly, period passed to FieldEcon | as above | Correct |
| lower_tertiary/v30_financial_reproducer.py (NPV and MIRR loops) | month | (1 + r)^(1/12) - 1 | Correct |
| lower_tertiary/portfolio_economics.py:analyze_field | year | period="annual" | Correct |
| scripts/all_fields_economics.py, scripts/julia_field_granular_economics.py (npv, mirr) | month | (1 + r)^(1/12) - 1 | Correct |
| scripts/lower_tertiary/run_parametric_economics.py:_npv_at_rates | time in years recovered from the base factor | yearly | Correct |
| sodir/npv_norway.py:_calculate_npv_from_cashflows | year | yearly | Correct |
| economics/dcf.py (NPV, MIRR); economics/carbon.py | year (CashFlowSchedule years) | yearly | Correct |
| economics/field_valuation.py:mid_year_npv; scripts/economics/bp_gulf (via mid_year_npv) | year, mid-year timing | yearly | Correct |
| bsee/reports/comprehensive/templates/economic_tables.py (sensitivity tables, matrix), economic_well_analysis.py:analyze_individual_well_economics, economic_template.py:add_economic_forecast, economic_models.py:NPVAnalysis, comprehensive/models.py:calculate_npv | year (10- or 20-year projections, `years_from_start`) | yearly (npf.npv) | Correct |
| field_development/integrations.py:_rough_npv | year | period="annual" | Correct |
| examples/decline_npv.py, examples/fieldecon_complete_workflow.py, notebooks/quickstart_fieldecon.py, notebooks/lease_npv_walkthrough.py, scripts/gtm/generate_fieldecon_gtm_report.py | year (or monthly passed to FieldEcon with default monthly) | matches | Correct |
| drilling/batch_economics/economics.py:batch_vs_standalone_npv | — | rate accepted and ignored (documented undiscounted cost) | No discounting loop |
| common/finance.py:discounted_cash_flows, net_present_value | any | rate per period (documented) | Correct (authoritative adapter) |
| src/worldenergydata/modules/well_production_dashboard/well_detail_views.py:calculate_npv | month | 0.10 per row (same error) | Unreachable: `worldenergydata.modules.*` redirects to the bsee package copy (fixed above). Not changed |
| _archive/bsee/analysis/legacy/api12_economics.py (npf.npv with discount_rate_annual on monthly flows) | month | yearly rate per month (same error) | Archived, imported by nothing. Not changed |
| .claude/agent-library/.../financial_calculations.py, calculations.py | year | yearly | Agent templates, not package code |

## 2. Missing values read as zero (desk item 3)

Decision rule from the desk: a missing value is zero only when the source says so; otherwise
the result is not evaluated and names the missing rows.

| Site (#2518) | Missing value | Decision | Test (hand-worked) |
|---|---|---|---|
| lower_tertiary/npv.py:summarize_field_financials `operating_cash_flow.fillna(0)` | month row without operating cash flow; or no cash-flow column | Not evaluated: NPV Operations, NPV Project, PI, Op Cash Flow NaN; `NPV Status` names the months. A stated 0 stays 0 | tests/unit/lower_tertiary/test_pro142_missing_months.py (main: blank month filled, NPV 49.212 printed) |
| bsee/reports/field_deepdive.py:build_field_timeline volume `fillna(0.0)` and skipped years | blank/unparseable OGOR-A volume; year without rows | Year total NaN, rows named in `attrs["not_evaluated"]`; the chart draws absent and not-evaluated years as gaps with a note | tests/unit/bsee/reports/test_pro142_field_timeline.py (main: oil 1.0 MMBBL with one row blank) |
| bsee/analysis/financial/analyzer.py:_calculate_summary_metrics | development without npv / oil / revenue / capex (failed or NaN) | Totals and average None; `not_evaluated` names the developments; CLI prints them | tests/unit/bsee/analysis/financial/test_pro142_summary_totals.py (main: total NPV 100 over 2 developments, one failed) |
| safety_analysis/analysis/correlation.py:compute, compute_rolling | NaN correlation (0/0) | Stays NaN; peak over defined lags; with none, peak NaN and lag None; report draws no peak line | tests/unit/safety_analysis/test_pro142_correlation_undefined.py (main: peak r 0.000 at lag -2) |
| safety_analysis/analysis/correlation.py:extract_asset_rates `fillna(0)` | day without an incident record | **Kept 0**: the series is a count of records in an event log; a day without a record is a reported count of 0 for that log | — |
| safety_analysis/risk_index/scorer.py:_safe_float | missing raw metric | None (was 0.0); subscore keeps the configured `default_missing_score` 5.5 (config/analysis/risk_index/risk_config.yaml, recorded in metadata) and is listed in `DimensionScore.imputed`; risk matrix leaves the activity out and says so | tests/unit/safety_analysis/risk_index/test_pro142_missing_raw_metric.py (main: tri_carcinogen_lbs 0.0) |
| metocean/statistics/weather_windows.py:operability, monthly_operability | no window; empty series; backend exception; month without data; NaN steps | Mean window NaN; operability NaN; `total_windows` None with `windows_status` naming the exception; month NaN ("not evaluated" in the heatmap); NaN steps excluded from the fraction and counted (`missing_steps`). No step below the threshold is established as 0 windows without the backend (metocean-stats raises IndexError there) | tests/unit/metocean/statistics/test_pro142_weather_windows_missing.py (main: mean 0.0 h, 0.0 % months, 0 windows on failure) |
| bsee/analysis/intervention/comprehensive_analyzer.py | mean/median/max over no well; ratio x/0; completion rate over no status | None (group ratio NaN); insight text says the ratio is not defined | tests/unit/bsee/analysis/intervention/test_pro142_undefined_means.py (main: ratio 0.0, "ratio of 0.0") |
| hse/incident_review.py:_count | blank person-count cell | **Kept 0**: the source says so. The newer workbooks close with a totals row that must equal the recount with blanks read as none (hse/incident_statistics.py:count_workbook), and recounted injuries equal BSEE's published totals for 2019 to 2024 (data/modules/hse/incident_statistics/annual_counts.csv: 2024 223/223, 2023 203/203, 2022 199/199, 2021 164/164). For FY2013 to FY2017 the recounts differ from the published totals (2015: 206 against 290); the cause is not established, so the blank convention for those releases is not confirmed by this evidence | — |
| texas_rrc/production_atlas/atlas.py:_share, _numeric_values, _condensate_values | 0/0 share; blank oil/gas/condensate cell | Share NaN; a blank cell in a column the extract carries is NaN and leaves cumulative, monthly, peak and BOE totals not evaluated (both build paths). A column the extract does not carry still contributes 0 (an oil-lease cycle has no condensate column) | tests/unit/texas_rrc/test_pro142_atlas_missing.py (main: share 0.0, cumulative oil 100 with a blank month) |
| sodir/npv_norway.py:_calculate_profitability_index, _calculate_breakeven_price | CAPEX 0; no oil or no oil column | None (was 0) | tests/unit/sodir/test_pro142_pi_breakeven.py (main: 0, 0) |
| drilling break-even returning 1 | — | Desk item 5, below | — |

## 3. Numbers that change

### Committed outputs

`reports/field_benchmark/_facts.json` and `index.html` (regenerated:
`python -m worldenergydata.production.unified.benchmark_report`, offline, 1.7 s), column
`disc_posttax_cf_usd` (discounted historical post-tax cash flow, 10 % a year). Main used
0.10 / 12 a month, which discounts harder than 10 % a year, so every old value is lower:
**main was the pessimistic side; the new values are higher.**

| Region | Field | Old (USD) | New (USD) | Change |
|---|---|---:|---:|---:|
| brazil | Lula | 17,955,236,080 | 18,315,907,749 | +2.01 % |
| brazil | Búzios | 17,590,416,079 | 17,829,630,583 | +1.36 % |
| brazil | Marlim | 8,091,198,243 | 8,277,683,268 | +2.30 % |
| brazil | Mero | 4,710,751,993 | 4,748,388,639 | +0.80 % |
| canada | Hibernia | 1,026,147,434 | 1,027,038,337 | +0.09 % |
| canada | Terra Nova | 111,407,603 | 111,426,949 | +0.02 % |
| canada | White Rose | 91,494,281 | 91,510,262 | +0.02 % |
| eia_us | Permian | 755,979,590,817 | 776,833,895,078 | +2.76 % |
| eia_us | Bakken | 247,454,594,760 | 254,506,254,524 | +2.85 % |
| eia_us | Eagle Ford | 179,109,877,783 | 183,964,025,989 | +2.71 % |
| gom | Thunder Horse | 27,905,877,559 | 28,434,638,495 | +1.89 % |
| gom | Atlantis | 23,694,967,653 | 24,155,197,306 | +1.94 % |
| gom | Mars-Ursa | 21,796,335,315 | 22,255,126,696 | +2.10 % |
| gom | Na Kika | 11,396,037,518 | 11,626,816,781 | +2.03 % |
| mexico | Ixachi | 2,251,559,749 | 2,277,712,357 | +1.16 % |
| mexico | Zama | 1,464,834,349 | 1,471,891,630 | +0.48 % |
| mexico | Trion | 223,038,925 | 223,616,865 | +0.26 % |
| ncs | Edvard Grieg | 4,883,283,208 | 4,947,440,979 | +1.31 % |
| ncs | Valhall | 4,609,021,790 | 4,718,817,599 | +2.38 % |
| ncs | Ivar Aasen | 1,293,985,916 | 1,309,925,670 | +1.23 % |
| ncs | Solveig | 589,280,943 | 594,619,624 | +0.91 % |
| spain | Ayoluengo | 24,162,163 | 24,183,168 | +0.09 % |
| texas | Wolfcamp | 301,192,228,998 | 309,081,403,513 | +2.62 % |
| texas | Bone Spring | 162,180,431,042 | 166,428,448,090 | +2.62 % |
| ukcs | Forties | 23,910,507,791 | 24,324,831,860 | +1.73 % |
| ukcs | Buzzard | 15,789,680,682 | 16,051,182,717 | +1.66 % |
| ukcs | Clair Ridge | 3,934,324,016 | 3,975,039,709 | +1.03 % |
| ukcs | Mariner | 2,688,774,671 | 2,714,487,242 | +0.96 % |

The same regeneration adds `oil_months` / `oil_months_missing` per row (from PRO-123;
every row has 0 missing months) and a new `generated_utc`.

### Results the code returns (no committed copy)

| Result | Old (main) | New | Optimistic side |
|---|---|---|---|
| Well dashboard NPV, monthly rows, -100 then +121 at month 12 (test) | -61.446 (10 % a month) | 10.000 (10 % a year), basis stated | main pessimistic for invest-then-earn streams; optimistic for streams with late costs (abandonment) |
| cross-basin example NPV, -1.1875 at month 12, 10 % (test) | -1.074 940 | -1.079 545 | main optimistic for a late loss, pessimistic for a late gain |
| FieldEcon payback, [100, 200, 300] | 0 periods, 0.0 years | not applicable | main optimistic (immediate payback) |
| FieldEcon payback, [-1000, 5000, -5000] | 1.0 years | 1.0 years + "falls below zero again at period 2" | main optimistic (omission) |
| FieldEcon payback, [0, -1000, 2000] | period 0 | period 2 | main optimistic |
| Drilling break-even, M = 0, LC = 1 | 1 well | refused (NoBreakEvenError, reason) | main optimistic |
| Hull `validate` with a failed dimension check | exit 0 | exit 1 | main optimistic |
| Buckskin "Avg Water Depth" card | 6,800 ft (constant) | mean WATER_DEPTH of the wellbore table, "(n of m wells)", or "not reported" | not established: the constant had no source |
| SODIR break-even price without oil | 0 USD/bbl | None | main optimistic |
| SODIR PI without CAPEX | 0 | None | main pessimistic |
| Lower Tertiary NPV with a month lacking cash flow | computed with that month 0 | not evaluated, months named | either (depends on the missing month's sign) |
| Financial analyzer total NPV with a failed development | sum with 0 | None, development named | either |
| Correlation peak with no defined lag | 0.000 at the first lag | NaN, lag None | neither (0 read as "no relationship") |
| Risk raw metric missing | 0.0 | None (score unchanged) | main optimistic (zero carcinogen release) |
| Weather mean window with no window; month without data; backend failure | 0.0 h; 0.0 %; 0 windows | NaN; NaN; None + reason | main pessimistic |
| Intervention ratio with no intervention record; means over no well | 0.0 | None | neither |
| Texas top-operator share with 0 BOE; cumulative with a blank cell | 0.0; blank as 0 | NaN; NaN | blank-as-0 understated volumes (pessimistic) |

### Committed outputs not regenerated, or unchanged

- `reports/lower_tertiary/comprehensive_2026.*`: rebuilt offline into a scratch directory;
  the Markdown is identical apart from the generated stamps (annual streams start with CAPEX,
  so the payback definition change does not move them). Not rewritten.
- `reports/gtm/2026-05-04-fieldecon-field-development-economics.html`: scenarios recomputed;
  payback 6.0 / 9.0 / 10.0 / 5.0 years unchanged. Not rewritten.
- Julia life-to-date (`data/economics/julia_life_to_date`): `analyse()` rerun; no month lacks
  cash flow, NPV Status "evaluated", numbers unchanged.
- Field deep-dive pages, Texas atlas outputs, Buckskin report, risk-index and metocean
  reports: their generators need the BSEE binaries, PDQ downloads or live metocean data,
  none of which is in git; no committed copy of these outputs was found under reports/,
  docs/ or data/ except the coverage HTML.
- `hse/incident_review` outputs: unchanged (decision "kept").

## 4. Items 2, 4, 5, 6

- Payback (`fieldecon/core/financial.py`): `payback_analysis` returns the first period at which
  the cumulative cash flow, having been below zero, is back at zero or above; never below
  zero is not applicable (`calculate_payback_period` raises `PaybackNotApplicable`); a later
  dip is stated. Test: tests/unit/fieldecon/test_pro142_payback.py.
- Hull `validate` exits 1 on a dimension FAIL. Test:
  tests/unit/vessel_hull_models/test_pro142_validate_exit.py.
- Drilling `break_even_n_wells` raises `NoBreakEvenError` with the reason. Test:
  tests/unit/drilling/test_pro142_break_even_refusal.py.
- Buckskin card from the wellbore data. Test:
  tests/unit/bsee/analysis/test_pro142_buckskin_water_depth.py. The prose line "an
  exploration well in ultra-deep water (~6,800 ft)" in the Buckskin South section and
  `buckskin_config.water_depth_ft = 6_800` are unsourced and were left unchanged.

## 5. Left open

- The SODIR `_calculate_payback` and the dashboard `FieldEconomicSummary.calculate_payback_period`
  return the first index with cumulative > 0, so a stream with no investment reads 0 or 1;
  the same rule 2 applies but they were not named in #2521.
- The well dashboard assumes monthly rows; it has no row-period parameter.
