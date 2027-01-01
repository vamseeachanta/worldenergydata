# Report writers: missing and failed results shown as such (PRO-123, refs #2512)

This audit tracks report, table, chart, dashboard, summary and export writers in `src/` and `packages/`.
The tables below distinguish probes from code review. The cases include
a missing value, a value that is not evaluated, a negative net present value, an internal rate of return that
does not exist, a payback that is never reached and an empty production month. The acceptance criterion is
issue #2512: none of these may read as zero, blank, `nan` or a good result; a total that leaves rows out states
how many; the headline agrees with the table in field, date, currency year and unit.

The original regression tests in `tests/unit/<module>/test_report_verdicts_pro123*.py` were checked
against `0c3fe17`. Tests marked as guards protect behaviour that was already correct.

Shared helpers added:
- `packages/worldenergydata-core/src/worldenergydata/common/result_display.py`: words for missing and undefined
  results ("not evaluated", IRR "does not exist", payback "not reached", "total over k of n ...").
- `packages/worldenergydata-bsee/src/worldenergydata/bsee/reports/_verdicts.py`: the same for the BSEE reports.
- `src/worldenergydata/cli/verdicts.py`: collect, scrape and download commands report pending items instead of
  "completed successfully".

Sentinels follow the existing convention: no IRR is NaN or None, a payback never reached is +inf.

The sweep was done in five module groups. Each section below lists every writer checked in its group.


## PRO-123 audit: bsee-economics

Scope: `bsee/reports/`, `bsee/analysis/financial/`, `bsee/analysis/npv_sensitivity_export.py`,
`bsee/analysis/lower_tertiary/`, `lower_tertiary/` (all under
`packages/worldenergydata-bsee/src/worldenergydata/`).

Shared wording added: `bsee/reports/_verdicts.py`. It covers missing values (`not evaluated`), no IRR (`IRR not established`),
payback never reached (+inf, `not reached`), a None/NaN payback (`not established`), signed money (`-$1,234`)
and coverage text (`41 of 43 fields; 2 without data`).

Probes: M = missing (None), N = NaN / absent key, NEG = negative NPV, IRR = IRR does not exist,
PB = payback never reached, EMP = empty production month, HL = headline vs table.

| Writer (path:function) | Probes | Result | Correction |
|---|---|---|---|
| bsee/reports/all_fields_report.py:AllFieldsReport.generate_markdown (financial table) | N, NEG, IRR, PB, M | corrected | IRR NaN read `nan`, payback inf/None read `inf`/`None`, now `IRR not established` / `not reached` / `not established`. The 2 of 3 fields without NPV10 were dropped with no count; the table now states the coverage. NEG was already signed (`-250`): correct |
| bsee/reports/all_fields_report.py:generate_markdown (top-fields table) | M, N | corrected | NaN oil/gas read `nan`, missing revenue/depth/decom cells blank; now `no data`. NaN WELL_COUNT raised on `int()`; now `no data` |
| bsee/reports/all_fields_report.py:generate_markdown (executive summary totals) | N, HL | corrected | "across 1 fields" now "across 1 of 3 fields; 2 without priced oil" (gross oil, gas, total revenue, decom, netback). Cumulative oil/gas totals now state the fields left out |
| bsee/reports/all_fields_report.py:get_era_summary / era table | N | left: groupby sum turns an all-NaN era into 0.0; this is an aggregation choice in the calculation, not changed |
| bsee/reports/all_fields_report.py:get_operator_concentration | N | correct | NaN operators dropped, total <= 0 returns None and the section is omitted |
| bsee/reports/all_fields_report.py:generate_csv | N | left: NaN written as an empty CSV field (standard CSV null for a machine-readable export) |
| bsee/reports/all_fields_report.py:generate_html / atlas_charts.py | M (grep only) | left: production charts only, no NPV/IRR/payback; not probed in depth |
| bsee/reports/field_deepdive.py:_metrics_table_html | M, N, NEG | correct | missing metrics are omitted, not shown as 0; a negative netback stays signed |
| bsee/reports/field_deepdive.py:build_field_timeline | EMP | left: unparseable monthly volumes are `fillna(0.0)`, and missing years are skipped, so the line joins across the gap. This happens in the calculation path (see desk items) |
| bsee/analysis/lower_tertiary/report_part2.py:Part2Report._intervention_cost | NEG, M | corrected | `abs()` drew the -1.2 B NPV as a +1,200 M bar, and the label `-$X B` was hard-coded, so a positive NPV was also labelled negative. The bar and label now carry the sign; a missing NPV reads `not evaluated` |
| bsee/analysis/lower_tertiary/report_part2.py:Part2Report._executive_summary | M, NEG | corrected | card read `$NoneB` / `$-1.2B`; now `not evaluated` / `-$1.2B` |
| bsee/analysis/lower_tertiary/report_executive.py:ExecutiveReport._scorecard | NEG, M | corrected | `$-1.2B` now `-$1.2B`; missing reads `not evaluated` |
| bsee/analysis/lower_tertiary/report_executive.py:ExecutiveReport._investment_implications | NEG | corrected | the annotation "Negative NPV indicates value destruction" was hard-coded; it now follows the sign (or says not evaluated) |
| bsee/analysis/lower_tertiary/report_part1.py (all sections) | grep | correct | no NPV/IRR/payback output |
| bsee/reports/comprehensive/templates/economic_tables.py:generate_sensitivity_analysis_tables | N, NEG, IRR | corrected | NaN NPV printed `$nan` in red, now `not evaluated` with no colour. No IRR printed `N/A`, now `IRR not established`. `$-25,000,000` now `-$25,000,000` |
| bsee/reports/comprehensive/templates/economic_calculations.py:get_economic_kpis | N | corrected | absent npv / irr / payback_period_years returned 0 ("0 years" payback, IRR 0); now None. Documented NaN IRR / inf payback still pass through |
| bsee/reports/comprehensive/templates/economic_well_analysis.py:analyze_individual_well_economics | PB, IRR | corrected (unreachable: only EconomicTemplate calls it, and no caller outside tests constructs EconomicTemplate) | a payback never reached returned the well life (20), which reads as payback in year 20; now +inf. An `npf.irr` exception gave IRR 0.0; now NaN |
| bsee/reports/comprehensive/templates/economic_well_analysis.py:compare_wells_economic_performance / generate_well_investment_recommendations | IRR, PB, N | corrected (unreachable, as above) | average_irr / median_payback / average_npv / median_npv were 0 with no well counted; now None, with `wells_with_irr` / `wells_with_payback` counts. The recommendation says no well has a positive IRR |
| bsee/reports/comprehensive/templates/economic_well_analysis.py:determine_well_investment_grade | IRR, PB | correct | NaN IRR / inf payback fall to "Poor", never a good grade |
| bsee/reports/comprehensive/exporters/pdf_exporter.py:PDFExporter._generate_financial_section | N, M, NEG, IRR, PB | corrected | every number was formatted as currency: `$nan`, `$inf`, `None`, IRR `$0.15`, payback `$3.20`, `$-1,234.00`. Now IRR not established / not reached / not evaluated / `-$1,234.00`; rates and periods are not shown as money |
| bsee/reports/comprehensive/exporters/pdf_exporter.py:_generate_kpi_section | M | left: KPI value defaults to `N/A` and status class to gray; no caller in the group supplies an NPV KPI |
| bsee/reports/comprehensive/exporters/excel_exporter.py:ExcelExporter._create_financial_sheet | N, M, IRR, PB | corrected | NaN and inf were written as numbers in currency style and None as a blank cell; now words, and rate/period keys are not currency-styled |
| bsee/reports/comprehensive/exporters/excel_exporter.py:_format_value (other sheets) | M | left: None becomes "" in the summary/hierarchy sheets; shared by non-economic sheets |
| bsee/reports/comprehensive/visualizations/economic_charts.py:EconomicChart.create_roi_analysis | IRR, PB, N | corrected | NaN IRR and inf payback were passed as gauge values (blank / infinite gauge, red band); now no value, with the title saying `IRR not established` / `not reached`, grey |
| bsee/reports/comprehensive/visualizations/economic_charts.py:create_investment_comparison | M, N, NEG, IRR, PB | corrected | Missing results leave gaps in the radar chart. The table shows signed inputs, units and reasons for gaps. `TestInvestmentComparison` also checks reported zero and the payback limit. This writer has no monthly production input. |
| bsee/reports/comprehensive/visualizations/economic_charts.py:create_sensitivity_tornado / waterfall | NEG | correct | values signed |
| bsee/analysis/financial/report_generator.py:ReportGenerator._format_executive_summary_data | N, IRR(MIRR), M, HL | corrected | MIRR NaN was written as a blank cell; now `MIRR not established: cash flow lacks an outflow or an inflow`. An absent NPV was 0; now `not evaluated`. "Price Model Used" was always `Flat WTI $75/bbl` (no caller sets `price_model`), even under the $60/$90 scenarios or a monthly WTI deck. It is now taken from the cash flow's `WTI_Price`, or reads `Price model not recorded` |
| bsee/analysis/financial/report_generator.py:_format_project_summary_data | M | left: absent capex components default to 0 |
| bsee/analysis/financial/report_generator.py:format_currency/format_number/format_percentage | N | unreachable: no caller in src; NaN returns "" |
| bsee/analysis/financial/cli_interface.py:print_results_summary | M, NEG | corrected | absent total read `Total NPV: $0`, negative read `$-5,000`; now `not evaluated` / `-$5,000`. Total Oil default 0 left |
| bsee/analysis/financial/analyzer.py:_calculate_summary_metrics | N | left: total_npv sums a missing NPV as 0, and the count is not reported (calculation) |
| bsee/analysis/npv_sensitivity_export.py:export_npv_sensitivity | M, N, NEG, EMP | correct | refuses missing/non-finite inputs; NPV written signed; a zero month is a value |
| lower_tertiary/comprehensive_report.py:_compute_executive_summary | NEG, HL | corrected | with every NPV negative the headline read "Strongest economics: **F1** (NPV $-40.0 M ...)". Now "Highest NPV: ... (NPV -$40.0 M ...); no field has a positive NPV at $70.0/bbl". The committed `reports/lower_tertiary/comprehensive_2026.*` is unchanged because its best NPV is positive |
| lower_tertiary/comprehensive_report.py:_format_number/_md_table/_html_table/_report_summary_frame | N, IRR, PB | correct | NaN reads "Not established"; MIRR column NaN by design |
| lower_tertiary/comprehensive_report.py:render_markdown/render_html (per-field payback) | PB | left: a NaN payback reads "Not established years" / "Not established yr". The wording is awkward but not misleading. Not changed (no failing case in the committed data) |
| lower_tertiary/life_to_date.py:summary/methodology_and_results/findings_and_limits | NEG, HL | correct | table and prose both use summary_metrics (USD MM / 1000), labelled USD billion; a negative balance stays signed |
| lower_tertiary/latest_runner.py:compare_against_v30 | M, HL | left: a development absent from the latest data is compared as 0 bbl (-100 %, "Production decline..."), and a zero V30 baseline gives delta 0.0 %. The consumer `scripts/lower_tertiary/regenerate_latest_baseline.py` is outside this group and writes a baseline YAML |
| lower_tertiary/npv.py:summarize_field_financials | EMP | left: NaN operating cash flow is `fillna(0.0)`, and "Months" counts rows including empty months (calculation) |
| lower_tertiary/portfolio_economics.py:FieldEconomicsResult / to_summary_frame | IRR, PB | correct | None IRR/payback become NaN, not 0 |
| lower_tertiary/v30_financial_reproducer.py, v30_reproducer.py, well_benchmark.py, portfolio_analytics.py, wti_prices.py, ops_timeline.py | grep | left: calculation/reproducer modules; MIRR NaN preserved; text writers not probed in depth |

### Corrections (test, wrong output on main, seen failing before the fix)

All tests are in `tests/unit/bsee/test_report_verdicts_pro123_economics.py` unless marked LT
(`tests/unit/lower_tertiary/test_report_verdicts_pro123_economics.py`).

1. `test_all_fields_financial_irr_not_printed_as_nan`: `| Bravo | -250 | nan | inf |`
2. `test_all_fields_financial_payback_never_reached`: payback `inf`
3. `test_all_fields_financial_states_fields_left_out`: 2 fields without NPV10 dropped with no count
4. `test_all_fields_top_table_missing_oil_not_nan`: `| Charlie | Lower Tertiary | nan | nan | 2 |  |  |`
5. `test_all_fields_top_table_missing_revenue_not_blank`: `|  |` cells
6. `test_all_fields_headline_total_says_rows_left_out`: "$500 MM across 1 fields", and the oil total had no coverage
7. `test_part2_negative_npv_bar_not_drawn_positive`: bar y = +1200 for NPV -1.2 B
8. `test_part2_positive_npv_not_labelled_negative`: label `-$0.8B` for +0.8 B
9. `test_part2_card_missing_npv_not_printed_none`: `$NoneB`
10. `test_executive_card_negative_npv_sign_before_currency`: `$-1.2B`
11. `test_executive_annotation_follows_npv_sign`: "Negative NPV indicates value destruction" for +0.8 B
12. `test_sensitivity_table_missing_input_not_nan`: `$nan` (red)
13. `test_sensitivity_table_no_irr_and_negative_npv`: `N/A`, `$-...`
14. `test_economic_kpis_absent_payback_irr_npv_not_zero`: payback 0, IRR 0, NPV 0
15. `test_well_payback_never_reached_is_not_well_life`: payback 20 (well life)
16. `test_well_portfolio_stats_without_irr_or_payback_not_zero`: average_irr 0, median_payback 0
17. `test_pdf_financial_section_undefined_results`: `$nan`, `$inf`, `None`, `$-1,234.00`
18. `test_excel_financial_sheet_undefined_results`: NaN written as a numeric cell
19. `test_roi_gauges_undefined_irr_and_payback`: gauge values NaN / inf
20. `test_v20_exec_summary_mirr_undefined_not_blank`: MIRR NaN (blank cell)
21. `test_v20_exec_summary_missing_npv_not_zero`: NPV 0
22. `test_v20_exec_summary_price_model_matches_cash_flow`: `Flat WTI $75/bbl` with a $60 deck
23. `test_cli_summary_missing_and_negative_npv`: `Total NPV: $0`
24. LT `test_all_negative_npv_headline_not_strongest_economics`: "Strongest economics: **F1** (NPV $-40.0 M ...)"

The following tests passed on main and are kept as guards, not as corrections: `test_verdict_wording_for_undefined_results` (new helper),
`test_all_fields_financial_negative_npv_keeps_sign`, and LT `test_positive_best_npv_headline_unchanged`.

### Items left for the desk

- Invented inputs: `economic_tables.generate_sensitivity_analysis_tables` fills absent `annual_oil_bbl`, `initial_capex` and similar keys
  with hard-coded defaults (100,000 bbl, $10 MM, ...) and prints the results as sensitivities.
- Calculations that turn missing into zero (not changed, per the brief):
  - `lower_tertiary/npv.py` `operating_cash_flow.fillna(0.0)`;
  - `field_deepdive.build_field_timeline` volume `fillna(0.0)` and skipped years;
  - `financial/analyzer._calculate_summary_metrics` total_npv sum with missing as 0;
  - `economic_well_analysis.compare_wells_economic_performance` payback filter `< 20` also drops a payback reached exactly in year 20.
- `latest_runner.compare_against_v30`: a missing development is compared as 0 bbl, and a 0 baseline gives 0.0 %.
  The fix changes `delta_oil_pct` to None and alters the baseline YAML written by `scripts/lower_tertiary/regenerate_latest_baseline.py`, which is outside this group.
- `comprehensive_report` per-field "Not established years" wording.
- The test-session guard `tests/conftest.py` "Repository tree preservation failed" fires because five agents edit the shared tree concurrently.
  Without `--allow-existing-tree-changes` the session exits 1 even when every test passes; with the flag the 27 PRO-123 tests exit 0.
- `tests/unit/bsee/test_series_kit.py` (2 tests) fails in this environment: `git show origin/intake/ledger:...` in a local fleet-ops clone returns "invalid object name". This is unrelated to this change.

## PRO-123 audit: bsee-other (bsee/ excluding reports/, analysis/financial/, npv_sensitivity_export.py, lower_tertiary/; plus hse/)

Probe legend: N = None, NaN = not evaluated / absent column / not computed, E = empty month or year (zero or gap),
T = total that drops rows, H = headline vs table. NPV/IRR/payback probes do not apply to these writers
(none of them renders NPV, IRR or payback, except the API12 revenue table that feeds NPV, see row 1).
"probed" = exercised by a test in this sweep; "read" = reviewed by reading the code path only.

| Writer (path:function) | Probes | Result | Correction |
|---|---|---|---|
| bsee/analysis/production_api12.py:_generate_revenue_table_from_wti | N, E, T (probed) | corrected | Unreported month volume/revenue printed `0.0` / `$0.00`; total covered all months silently. Now `not reported` and total row states `total over 2 of 3 months; 1 without reported volume`. NPV number unchanged (missing month still contributes 0). |
| bsee/analysis/production_api12.py:calculate_npv / _currency_to_float | NaN (probed) | correct | Parses the new `not reported` label as 0 so the NPV value is unchanged (invariance test). |
| bsee/analysis/production_api12.py:save_analysis_results (prod_summ JSON totals) | T (read) | left: totals sum only completions with oil rate > 0; zero-production wells add 0, so the oil total is unaffected; NaN volumes are skipped by `sum()` without a count. Needs a months-without-volume field; calculation-side change. |
| bsee/analysis/intervention/brief_generator.py:_fmt_share/_fmt_int/_fmt_num/_fmt_ratio/_fmt_usd_m | NaN (probed) | corrected | Printed `nan%`, `nan`, `nan`, `nanx`, `$nanM`; now `n/a`. |
| bsee/analysis/intervention/brief_generator.py:_section_planned | N, T (probed) | corrected | Projects without a well count were added as 0 to the headline total and year rows; now `over 1 of 3 developments; 2 without a well count`, year cell `not reported` / `4 (1 project without a well count)`. Committed docs/intervention-db/intervention-stats-brief.generated.md regenerates byte-identical. |
| bsee/analysis/intervention/brief_generator.py:other sections | N (read) | correct | Use the formatters above; None already `n/a`. |
| bsee/analysis/intervention/drilling_report.py:_se_duration | N, NaN (probed) | corrected | Not-computed duration printed `0.0 days ... Wells: 0`; NaN printed `nan`. Now `not established; no wells with both SPUD and TD dates`, NaN -> `not established`. |
| bsee/analysis/intervention/drilling_report.py:_se_depth | N, NaN (probed) | corrected | Not-computed depth printed `0 ft`; now `not established; no BH_TOTAL_MD`. |
| bsee/analysis/intervention/drilling_report.py:_s4 (YoY table) | E (probed) | corrected | Year gap compared non-adjacent years (2018 -> 2020 printed `+100.0%` as YoY); now `N/A (no records in 2019)`. |
| bsee/analysis/intervention/drilling_report.py:_s1,_s2,_s3,_s5,_s6,_s7,_s8,_s9 | N, E (read) | correct | Empty frames return "No data"; water-depth coverage stated (`x of y records`). |
| bsee/analysis/intervention/dashboard.py:_s1 | NaN (probed) | corrected | No classified activity printed `Intervention = 0%`; now `not established`. |
| bsee/analysis/intervention/dashboard.py:_s8 | E, H (probed) | corrected | Annual mean ran over years with records only, unstated; now `mean over the 2 of 11 years in 2015-2025 with intervention records`. |
| bsee/analysis/intervention/dashboard.py:_s9 (9.1-9.4) | NaN, E (probed) | corrected | No operator column printed decom share `0.0%`; no intervention records printed `0%`, `0 wells / 0 leases`. Now `not evaluated; operator names are absent` / `not established; no intervention records in 2015-2025`. |
| bsee/analysis/intervention/dashboard.py:_s2.._s7,_s10 | E (read) | correct | Empty guards present. |
| bsee/analysis/intervention/intervention_detail_report.py:_s2 | NaN (probed) | corrected | No operator column printed `Operators: 0`; now `not reported`. |
| bsee/analysis/intervention/intervention_detail_report.py:_s3 | NaN, E (probed) | corrected | Empty service type printed `0` campaign days and `0` operators without operator column; now `not computed` / `not reported` (records and wells stay true 0). |
| bsee/analysis/intervention/intervention_detail_report.py:_s7 | E (probed) | corrected | Empty service type printed `0 0 0` median/mean/max days; now `not computed`. |
| bsee/analysis/intervention/intervention_detail_report.py:_yoy | E (probed) | corrected | Year gap printed `+100.0%`; now `N/A (no records in 2019)`. |
| bsee/analysis/intervention/intervention_detail_report.py:_s8 | E (read) | correct | `0.0%` branch unreachable (years taken from data). |
| bsee/analysis/completion_intervention/report.py:format_value (shared table/summary renderer) | NaN (probed) | corrected | NaN printed `nan`; now `not established` (None already was). |
| bsee/pipeline/field_report.py:_dataframe_to_html (shared table renderer) | N, NaN (probed) | corrected | Printed `nan` / `None`; now `not reported`. |
| bsee/pipeline/field_report.py:_production_chart | H (probed) | corrected | Chart showed row 0 only beside a multi-row table without saying so; title now names the field and `row 1 of N in the table`. |
| bsee/pipeline/field_report.py:_summary_cards,_casing_section,_activity_section | N (read) | correct | `N/A` for missing area code; empty sections say so. |
| bsee/analysis/buckskin/analyzer.py:production_summary (+ report _production_section, _executive_summary) | NaN, E (probed) | corrected | Absent gas/water column or no production frame rendered `0.00 BCF/MMBBL`, `0.000` per block and `~0 bopd`; analyzer now returns None for unreported volumes and the report prints `not reported`. |
| bsee/analysis/buckskin/report.py:_wellbore_table | NaN (probed) | corrected | Absent WATER_DEPTH column printed depth `0`; now `N/A`. |
| bsee/analysis/buckskin/report.py:_production_chart_html/_fallback_prod_table/_plotly_div | NaN (probed) | corrected | Absent gas/water column drawn and tabled as 0; now `not reported` in the table and the trace is omitted from the chart. |
| bsee/analysis/buckskin/report.py:_executive_summary "Avg Water Depth" | H (read) | left: constant `_WATER_DEPTH_FT = 6,800` labelled "Avg" is not derived from the wellbore table it sits above; needs a source/label decision. |
| bsee/analysis/buckskin/report.py:_decline_curve_section | NaN (read) | left: NaN R^2/EUR would print `nan`; inputs come from fitted models (no NaN path found); low priority. |
| bsee/analysis/well_data_verification/reports.py:_format_summary | E (probed) | corrected | Zero wells printed `Verification Rate: 0.0%`, `Quality Score: 0.0%`; now `not established (no wells supplied)`. |
| bsee/analysis/well_data_verification/reports.py:_format_quality_report | NaN (probed) | corrected | NaN score printed `nan%` and graded `F`; now `not evaluated` / `not graded`. |
| bsee/analysis/well_data_verification/reports.py:_format_audit_report | N (read) | left: no start/end time prints `Duration: 0.0 hours`, `Actions per Hour: 0.0`; module is reached only from its own CLI; low priority. |
| bsee/analysis/cost/report.py:generate_cost_report (plotly) | NaN (read) | correct | NaN bars are gaps; outlier colour only from boolean flag. |
| bsee/analysis/well_access_calibration/report.py:render_html | N (read) | correct | `NOT_EVALUATED` for missing availability; bands with no exposure omitted and counted in diagnostics. |
| bsee/analysis/forecasting/monthly_dca_plots.py:recovery_text/_limit_text/build_dca_figure | N, E (read) | correct | `EUR not established`, `Limit not reached within`, missing months flagged. |
| bsee/analysis/forecasting/decline_plots.py | NaN (read) | correct | Plotly hover only. |
| bsee/series/charts.py (render/interactive/write_figures) | N, NaN, E (read) | correct | None/NaN -> `unavailable`, coverage notes. |
| bsee/yearly_trend.py, bsee/half_decade.py | E (read) | correct | Covered by existing pinned tests. |
| bsee/analysis/field_revenue.py:build_field_*_revenue | T (read) | correct | Dropped unpriced rows counted in log; NaN not fabricated. |
| bsee/analysis/field_decom.py:build_field_decom_liability/apply_field_decom | T, N (read) | correct | Unmapped leases counted in log; NaN for no estimate. |
| bsee/analysis/uptime.py:compute_well_uptime | E (read) | correct | missing_days_months column + low_confidence flag; producing_days counts missing as 0 but is disclosed beside it. |
| bsee/analysis/intervention/insight_generator.py | N (read) | correct | Findings guarded by `if total > 0`. |
| hse/grounding.py:ground / Grounding.render_card | N (probed) | corrected | Missing incident corpus reported `BSEE=0`; now `not available (incident corpus file not found)`; empty lists render `(no incident records)`. |
| hse/grounding_demand.py:ground_and_log | N (probed) | corrected | Missing corpus logged reason `thin_corpus`; now `corpus_unavailable`. |
| hse/grounding_demand.py:rollup/render_rollup_md | N (probed) | corrected | Unread corpus shown as `thin | 0`; now `corpus unavailable | not available`. |
| hse/grounding_card.py:render_html | N (read) | correct | Location falls back to `GoM (unspecified)` upstream. |
| hse/offshore_review.py:collection_readiness | N (read) | correct | `NOT_EVALUATED` status when gates absent. |
| hse/annual_statistics.py, incidence_rate.py, peer_quartiles.py | N, E (read) | correct | Empty input / missing exposure raise or are labelled. |
| hse/incident_review.py:_count/annual_table | N (read) | left: blank person-count cell read as 0 (spreadsheet convention); source grain decision for the desk. |

### Corrections (test in tests/unit/bsee/test_report_verdicts_pro123_other.py unless noted; each seen failing on main before the fix)

1. test_revenue_table_marks_unreported_month_and_counts_total: unreported month printed `0.0` volume / `$0.00` revenue; total row had no coverage note.
   (test_revenue_table_npv_unchanged_by_missing_month_label is an invariance guard; it passes on main and after.)
2. test_brief_formatters_render_nan_as_na[5 params]: `nan%`, `nan`, `nan`, `nanx`, `$nanM`.
3. test_brief_planned_total_states_projects_without_well_count: projects without wells summed as 0, year row `| 2027 | 0 |`.
4. test_drilling_duration_not_computed_is_not_zero_days: `0.0</strong> days`.
5. test_drilling_duration_nan_is_not_printed: `Actual mean: nan days`.
6. test_drilling_depth_not_computed_is_not_zero_feet: `Mean total MD: 0 ft`.
7. test_drilling_yoy_not_computed_across_an_empty_year: `+100.0%` across 2018->2020.
8. test_dashboard_share_without_classified_activity_is_not_zero_percent: `Intervention = 0%`.
9. test_dashboard_decom_share_without_operator_column_is_not_evaluated: `Decom operators = 0.0%`.
10. test_dashboard_services_without_intervention_records_are_not_zero: `Wireline = 0%`, `0 wells / 0 leases`.
11. test_dashboard_annual_average_states_years_covered: mean over present years, unstated.
12. test_detail_operators_without_operator_column_not_zero: `Operators: 0`.
13. test_detail_comparison_empty_service_not_zero_days: 4 zero cells (campaign days and operators not computed).
14. test_detail_duration_table_empty_service_not_zero_days: `0 0 0` days.
15. test_detail_yoy_not_computed_across_an_empty_year: `+100.0%`.
16. test_completion_report_format_value_nan_not_printed: `nan`.
17. test_field_report_table_renders_missing_cells_as_not_reported: `nan`, `None` cells.
18. test_field_report_chart_names_row_when_table_has_several_fields: chart title did not identify the row.
19. test_buckskin_wellbore_table_without_depth_column_not_zero: depth `0`.
20. test_buckskin_annual_table_without_gas_column_not_zero: gas/water `0`.
21. test_buckskin_summary_without_gas_column_not_zero: `0.00 BCF`, `0.000` per block.
22. test_buckskin_summary_without_production_not_zero: `0.00 MMBBL`, `~0 bopd`.
23. test_verification_summary_without_wells_not_zero_percent: `0.0%` rates.
24. test_quality_report_nan_score_not_printed_or_graded: `nan%`, grade `F`.
25. tests/unit/hse/test_report_verdicts_pro123.py::test_missing_corpus_is_not_reported_as_zero_incidents: `BSEE=0`.
26. tests/unit/hse/test_report_verdicts_pro123.py::test_missing_corpus_logs_unavailable_not_thin: reason `thin_corpus`.
27. tests/unit/hse/test_report_verdicts_pro123.py::test_rollup_of_unread_corpus_is_not_zero_incidents: `| thin | 0 |` (confirmed against the HEAD version of grounding_demand.py).

### Behaviour notes

- production_api12: `_royalty_adjusted_revenue` already rejects missing rows; on main a missing month became 0.0 and passed that guard; with the label it now raises `revenue and production must be finite`. This enforces the function's documented "complete rows" contract.
- buckskin analyzer production_summary returns None (not 0.0) for volumes whose column is absent and for an empty production frame; only BuckskinReport consumes it.
- comprehensive_analyzer (`_analyze_drilling_efficiency`, `_analyze_well_depth`) still returns 0.0 for not computable means (calculation-side sentinel, unchanged); the report now checks the count instead.

### Left for the desk

- Buckskin executive card "Avg Water Depth 6,800 ft" is a constant, not derived from the wellbore table; source or relabel needed.
- prod_summ JSON totals (production_api12.save_analysis_results) lack a count of wells/months without reported volume.
- comprehensive_analyzer returns 0.0 for undefined means; insight_generator guards it, but other consumers would read 0.0. Returning None is a calculation-contract change.
- incident_review._count reads blank person-count cells as 0; whether blank means zero in the source workbook is a data-grain decision.
- well_data_verification audit summary prints `0.0 hours` when no times recorded (low priority, CLI-only).
- Pre-existing unrelated failures: tests/unit/bsee/test_series_kit.py (2 tests need git ref origin/intake/ledger in a local fleet-ops clone); tests/modules/.../test_report_generation.py (stale import worldenergydata.modules.analysis); tests/modules/bsee/analysis/legacy/test_quickfire.py (missing yml).
- Coverage: ~305 Python files in the group; 48 writer rows above were checked (25 exercised by tests, the rest by reading; 24 corrected). Data loaders, scrapers and refresh scripts (no rendered report output) were not audited.

## PRO-123 audit: economics-dashboards group

Probe set: None, NaN / absent key, negative NPV, no IRR (no sign change), payback never reached,
empty or missing production month; plus headline/table agreement (discount rate, unit, coverage).
Shared helper added: `packages/worldenergydata-core/src/worldenergydata/common/result_display.py`
(`format_amount`, `format_rate`, `format_irr`, `format_payback`, `metric_status`, `coverage_note`,
`is_missing`). Sentinels follow the existing convention: no IRR = NaN/None, payback never reached = +inf.

| Writer (path:function) | Probes | Result | Correction |
|---|---|---|---|
| fdas/reports/excel_generator.py:ExcelReportGenerator.create_project_summary_sheet | None, NaN, absent key, -NPV, no IRR, inf payback, 2.5 y payback, 8 % rate | corrected | IRR/MIRR/payback written as words ("does not exist: ...", "not defined: ...", "not reached", "not evaluated: not supplied"); NPV label carries the evaluated discount rate; payback format 0.0 |
| fdas/reports/excel_generator.py:create_cashflow_detail_sheet | NaN month | corrected | missing cell reads "not evaluated" |
| fdas/reports/excel_generator.py:create_production_summary_sheet | NaN month | corrected | missing cell reads "not evaluated" |
| fdas/reports/excel_generator.py:create_capex_summary_sheet | None amount | corrected | missing row "not evaluated"; total label "total over 2 of 3 categories; 1 without data" |
| fdas/reports/excel_generator.py:CURRENCY_FORMAT | exact zero | corrected | zero section prints 0, not the accounting dash |
| fdas/reports/excel_generator.py:format_financial_summary | None IRR, NaN MIRR, inf payback, -NPV | corrected | words instead of TypeError / "nan%" / "inf"; NPV keeps "-$" |
| fdas/reports/excel_generator.py:FDASReportBuilder.build_complete_report | via the sheets above | corrected | (inherits) |
| fdas/fdas.py:FDAS._run_field_npv (metrics CSV + summary JSON) | no IRR, NaN MIRR, inf payback | corrected | `npv/irr/mirr/payback_status` columns; `metric_status` in JSON (payback null no longer silent) |
| fdas/fdas.py:FDAS._run_npv_sensitivity (matrix CSV) | losing case | corrected | `irr_status`, `payback_status` columns |
| fdas/reports/v50_workbook.py:write_v50_workbook | None, NaN, inf | correct | refuses non-finite; NotApplicable needs a reason |
| fdas/core/cashflow_mcp.py:cashflow_metrics JSON | no IRR, inf payback | correct | null + `undefined` reason per field |
| fdas/__init__.py, fdas/api.py, core/financial.py docstring prints | - | unreachable | docstring examples only |
| fdas/adapters/bsee_adapter.py to_csv exports | - | left: input-data export, not a result report; not probed |
| well_production_dashboard/views_main.py:WellDetailView.create_economic_section | no IRR, never payback, NaN month, -NPV | corrected | IRR "does not exist (...)", payback "not reached within N months", NaN month "not evaluated: k of n periods without data", NPV "-$" |
| well_production_dashboard/views_financial.py:EconomicMetricsCalculator.calculate_irr / calculate_payback_period | no sign change, never payback, NaN | corrected | NaN instead of 0.0; +inf instead of series length; NaN for missing flow |
| well_production_dashboard/views_financial.py:create_waterfall_chart | - | left: calculation (taxes fixed at 25 % of revenue even for a loss) |
| well_production_dashboard/views_main.py:create_verification_section + views_verification.py:VerificationStatusBadge.create | absent score, NaN score | corrected | score None (not 0.0); tooltip "Quality: not evaluated" |
| well_production_dashboard/field_aggregation.py:FieldAggregationDashboard.create_field_rollup | well without production | corrected | `coverage`, `wells_with_data`; per-well average over reporting wells |
| well_production_dashboard/field_aggregation.py:_calculate_economic_rollup | no revenue, well without economics | corrected | field_npv/profit_margin None (not 0); `coverage` |
| well_production_dashboard/field_aggregation.py:FieldComparator.compare_economics | missing NPV vs -NPV | corrected | missing NPV unranked, listed in `npv_not_evaluated` |
| well_production_dashboard/field_aggregation.py:FieldComparator.generate_comparison_matrix | missing NPV | corrected (npv only) | NaN npv, unranked; other columns left (see desk) |
| well_production_dashboard/field_aggregation.py:FieldEconomicSummary.calculate_irr / generate_summary | no sign change | corrected | NaN instead of 0.0 |
| well_production_dashboard/field_aggregation.py:FieldEconomicSummary.apply_quality_scores | - | left: invented default scores, NPV x quality (calculation) |
| well_production_dashboard/field_aggregation.py:FieldComparator.compare_production / compare_efficiency | missing oil_total | left: default 0 (see desk) |
| well_production_dashboard/well_production.py:WellProductionDashboard.create_economic_metrics | no capex supplied | corrected | payback/roi None with `not_evaluated` reason (were 0.0 from assumed CAPEX 0) |
| well_production_dashboard/cli.py:analyze | unknown well | corrected | "NPV: not evaluated" etc. instead of "$0.00", "0.00%"; quality score likewise |
| well_production_dashboard/api_enhanced.py:EnhancedDashboardAPI.get_real_time_metrics | NaN rate, absent column, one record | corrected | hard-coded anomaly "normal"/0.95 -> "not evaluated"/None; missing rate None; trend "not evaluated" |
| well_production_dashboard/export_manager.py:WellDashboardExportManager._create_summary | no data, NaN rows | corrected | None totals; `coverage` per column |
| well_production_dashboard/components_orchestrator.py:display_click_data | absent value | left: prints "Value: 0.00"; inside a Dash callback closure, no test harness |
| src/worldenergydata/modules/well_production_dashboard/* (well_detail_views.create_economic_section, export_manager, api, interactive_components) | import check | unreachable | `worldenergydata.modules.well_production_dashboard.*` redirects to the bsee package copy |
| src/worldenergydata/modules/{bsee,hse,marine_safety,state_regulators} | - | unreachable | redirect shims / no writers |
| reporting/export.py:_write_html_report | NaN cell, NaN/None summary, -value | corrected | `na_rep="not evaluated"`; summary values named |
| reporting/export.py:_write_xlsx | NaN/None summary | corrected (summary sheet) | data sheet left numeric (round-trip contract) |
| reporting/export.py:_write_csv/_write_parquet/_write_json | NaN | left: machine formats; empty/null is the missing marker |
| reporting/templates/plotly_report_template.py:add_summary_stat/generate_html | None, NaN, "" | corrected | "not evaluated", unit dropped (shared by safety_analysis reports) |
| reporting/chart_bundle.py:write_chart_bundle | NaN/inf | correct | refuses non-finite |
| dashboard/app.py:update_production_charts | all-NaN month, absent month, bad date | corrected | sum(min_count=1), calendar reindex (gap, not 0 / straight join); title states rows left out |
| dashboard/app.py:update_platform_map | wells without coordinates | corrected | title "2 of 3 wells plotted; 1 without coordinates" |
| dashboard/app.py:update_incident_heatmap | empty cells | correct | fillna(0) on counts is a true zero count |
| field_development/fdp_report.py:_economics_block | num_wells missing, discount rate, -NPV | corrected | "Not evaluated" cards; NPV label "at X% a year"; sign kept (already correct) |
| field_development/fdp_report.py:_cost_comparison_table | missing OPEX | corrected | "Not evaluated" instead of "—" |
| field_development/fdp_report.py:build_fdp_html (architecture) | num_wells missing | corrected | states "well count not stated; 4 wells drawn for illustration" |
| field_development/integrations.py:estimate_economics | missing inputs | correct | None + named note |
| field_development/showcase.py, development_comparison.py, lens_availability.py | read | correct | dashes only for unknown inputs; JSON allow_nan=False |
| production/unified/cross_basin.py:fiscal_sensitivity | zero revenue, NaN month | corrected | govt take NaN (was 0.0 %); `oil_months`, `oil_months_missing` |
| production/unified/benchmark_report.py:render_benchmark_html / build_benchmark | NaN, absent peak, missing months | corrected | "not evaluated" (was "—"/0); "over k of n months; m without data" |
| production/forecast/cli.py, router.py | read only | left: not probed (decline output, outside NPV focus) |
| economics/{dcf,carbon,field_valuation}.py | - | correct | no writers; calculators refuse non-finite |
| analysis/small_operator_screen/report.py, onepager.py | read | see the operator coverage check below |
| analysis/underpressured_screen, us_onshore_readiness, onshore_join_readiness | read only | left: not probed in depth |
| federal_acreage/report.py | read | correct | "unavailable (status: note)" |
| underwriting/diligence.py, evidence_bundle.py | read | correct | allow_nan=False |
| offshore_value_chain/*, esg_carbon/* | read | correct | no money renderers; counts fillna(0) are true zeros |
| core/common/result_display.py (new) | all probes | added | shared formatter |

### Corrections (test, wrong output on main — each test seen failing against the HEAD files)

tests/unit/fdas/test_report_verdicts_pro123.py
- test_summary_sheet_states_undefined_metrics_not_blank — IRR, MIRR, payback-never-reached cells blank.
- test_summary_sheet_missing_key_is_not_zero — absent IRR/MIRR/payback written as 0.0.
- test_summary_sheet_npv_label_uses_the_discount_rate — label "NPV (10% discount)" for an 8 % NPV.
- test_summary_sheet_payback_keeps_its_decimal — format "#,##0" printed 2.5 years as 3.
- test_format_financial_summary_undefined_metrics — TypeError on None IRR ('nan%', 'inf' otherwise).
- test_cashflow_sheet_missing_month_is_not_blank / test_production_sheet_missing_month_is_not_blank — NaN month empty cell.
- test_capex_total_says_how_many_categories_it_covers — TypeError on a None amount.
- test_zero_npv_is_printed_as_zero_not_a_dash — exact zero NPV printed "-".
- test_router_metrics_csv_states_metric_status — empty IRR/MIRR, "inf", no status.
- test_router_summary_json_keeps_payback_not_reached — payback null, nothing said.
- test_router_sensitivity_matrix_states_status — empty IRR, "inf", no status.

tests/unit/well_production_dashboard/test_report_verdicts_pro123.py
- test_economic_section_irr_that_does_not_exist_is_not_zero_percent — IRR "0.0%".
- test_economic_section_payback_never_reached — payback "3.0 months" (series length).
- test_economic_section_negative_npv_keeps_sign_and_missing_month_is_named — NPV "$nan".
- test_calculator_irr_without_sign_change_is_nan_not_zero — 0.0.
- test_field_summary_irr_without_sign_change_is_nan_not_zero — 0.0.
- test_economic_rollup_without_revenue_has_no_zero_npv — field_npv 0.
- test_economic_rollup_says_how_many_wells_it_covers / test_production_rollup_says_how_many_wells_it_covers — no coverage; per-well average divided by wells without data.
- test_compare_economics_missing_npv_is_not_ranked_as_zero — missing NPV ranked 1st above NPV -5.
- test_comparison_matrix_missing_npv_is_nan_not_zero — npv 0, ranked above a loss.
- test_economic_metrics_payback_without_capex_is_not_zero — payback 0.0, ROI 0 from assumed CAPEX 0.
- test_cli_analyze_unknown_well_does_not_print_zero_npv — "NPV: $0.00", "Decline Rate: 0.00%".
- test_real_time_metrics_has_no_hard_coded_normal_badge — status "normal", confidence 0.95 always.
- test_real_time_metrics_missing_rate_is_not_zero_or_a_trend — water 0 for absent column; NaN read as "down".
- test_export_summary_without_data_is_not_zero / test_export_summary_total_states_rows_without_data — totals 0; no coverage.
- test_verification_badge_without_score_is_not_zero_percent — "Quality: 0.00%".
- test_verification_badge_nan_score_is_not_nan_text — "Quality: nan%".

tests/unit/reporting/test_report_verdicts_pro123.py
- test_html_report_names_missing_values — "NaN" in table, "nan"/"None" in summary.
- test_xlsx_summary_sheet_names_missing_values — empty summary cells.
- test_plotly_summary_stat_missing_value_is_named — card "None" / "nan".

tests/unit/dashboard/test_report_verdicts_pro123.py
- test_unreported_month_is_a_gap_not_zero — all-NaN month plotted 0; absent month joined.
- test_production_title_says_rows_without_date — undated row dropped silently.
- test_platform_map_title_says_wells_without_coordinates — wells dropped silently.

tests/unit/field_development/test_report_verdicts_pro123.py
- test_unevaluated_npv_and_capex_cards_say_not_evaluated — bare "—".
- test_npv_card_states_the_discount_rate — no rate on the NPV card.
- test_assumed_well_count_in_the_drawing_is_stated — 4 wells drawn silently.
- test_negative_npv_card_keeps_its_sign — regression guard; passed on main.

tests/unit/production/test_report_verdicts_pro123.py
- test_govt_take_without_revenue_is_not_zero_percent — 0.0 %.
- test_fiscal_table_counts_months_without_data — NaN month skipped silently.
- test_benchmark_cells_name_missing_values — "—", absent peak "0".
- test_benchmark_row_states_months_without_data — no coverage.

tests/unit/common/test_report_verdicts_pro123.py — tests of the new helper (module did not exist on main).

Existing tests changed (old expectation encoded the defect or pinned exact dict):
- tests/unit/well_production_dashboard/test_well_detail_views.py::test_calculate_irr — random stream with no sign change accepted IRR 0.0; now NaN for that case.
- tests/modules/field_development/test_audit_economics.py — pinned "—" for missing OPEX; now "Not evaluated".
- tests/unit/well_production_dashboard/test_hand_calculated_values.py::test_rollup_totals_equal_the_hand_sums — exact dict; two coverage keys added, numbers unchanged.

### Left for the desk
1. well_production_dashboard views_main: NPV discounts at 0.10 per row (monthly rows => 10 %/month) and payback is labelled "months" though it counts periods (calculation/units).
2. FieldEconomicSummary.apply_quality_scores invents default quality scores (0.92/0.88/0.90) and multiplies NPV by quality, which makes a negative NPV look better (calculation).
3. FieldComparator.generate_comparison_matrix / compare_production / compare_economics still default oil_total, revenue, efficiency, profit margin, ROI to 0 when absent.
4. FieldEconomicSummary.calculate_payback_period: pandas cumsum skips NaN months (missing month = zero); returns int idx+1 when reached (calculation).
5. WellMetrics.calculate_decline_rate returns 0.0 for fewer than two points (CLI then prints 0.00 %), calculate_economic_indicators returns roi 0 for capex 0 (calculation).
6. views_financial.create_waterfall_chart: taxes fixed at 25 % of revenue, also for a loss.
7. components_orchestrator.display_click_data prints "Value: 0.00" for an absent value (no test harness for the closure).
8. cross_basin.fiscal_sensitivity discounts by row index, so calendar gaps shorten the discount period (calculation).
9. excel_generator labels NPV/CAPEX "$MM" while calculate_all_metrics returns cash-flow currency units; the builder has no unit parameter.
10. Resolved in the operator coverage check below. The window total now states how many well-months lack oil data.
11. reports/field_benchmark/_facts.json not regenerated: a fresh build (offline, seconds) adds `oil_months`/`oil_months_missing` per row and a new timestamp; index.html differs only in the timestamp (no current row has missing months).
12. Outside the group: docs/modules/fdas/USER-GUIDE.md example prints "NPV (10% discount)" and a "PROFITABLE" badge for npv > 0; src/worldenergydata/cli/commands/fdas.py (fdas CLI printer) is in another group.
13. The new core module routes the PR gate to the full tree. The session plugin reports "Repository tree preservation failed" on every run because other agents edit the shared tree; it does not fail tests.
14. Not probed in depth: production/forecast cli/router, analysis/underpressured_screen, us_onshore_readiness, onshore_join_readiness.

## PRO-123 audit — group `regional-data`

Probe key: N = None, NaN = not evaluated / absent key, NPV- = negative NPV, IRR∅ = no sign change,
PB∞ = payback never reached, PB0 = no investment, EM = empty or missing production month,
TOT = total over rows with missing values, HL = headline vs table agreement.

| Writer (path:function) | Probes | Result | Correction |
|---|---|---|---|
| texas_rrc/reports/html.py:render_index_html (`_index_metrics`, `_top_fields_table`) | N, NaN, TOT, HL | corrected | The Cumulative BOE headline now gives coverage ("total over 1 of 2 fields; 1 without data"). Active Fields counts fields that have no active-well count. Missing table cells read "Not available", not blank. With no data at all the total reads "Not available", not 0. |
| texas_rrc/reports/html.py:render_field_html (subtitle, lease table, definition tables) | N, NaN, pd.NA | corrected | The subtitle and lease cells now use `_cell` ("Not available"). `_fmt`/`_percent` now treat pd.NA as missing ("<NA>" before). |
| texas_rrc/production_atlas/atlas.py:_summary_row/_row (atlas CSV rows) | NaN, EM, 0/0 | left: calculation layer | `top_operator_share` = 0.0 when cumulative BOE = 0. Oil, gas and condensate missing → 0 (only water and well_count carry availability). Both noted for the desk. |
| ukcs/report.py:build_report_facts | N, NaN, EM, HL | corrected | Added `coverage.months_absent_in_span` (the live-cache test case: 4 rows over 2023-01..2024-02, 10 absent months, no gap count before). None measurement → null; before, `float(None)` raised TypeError. |
| ukcs/report.py:render_report_html | N, NaN, NPV- | correct | Already showed None as "Not established" and kept the sign on negative net cashflow. Guard test added. |
| mexico_cnh/chain.py:run_chain/_render_report | N, EM, PASS badge | corrected | The production "PASS" (schema criterion) reason now gives the record count and the number of blank oil/gas volumes. |
| sodir/analysis.py:analyze_portfolio | NaN, TOT | corrected | Added per-total field counts (`recoverable_oil_field_count`, …). Totals themselves are unchanged. |
| sodir/analysis.py:FieldAnalysisResult.summary | absent key | corrected | Missing metrics → None. Before they were 0, e.g. economic_viability 0. |
| sodir/npv_norway.py:CashFlowResult.summary | IRR∅, IRR=0, N | corrected | An IRR of 0 % was reported as None (truthiness). Missing PI → None (was 0). |
| sodir/visualization.py:_create_comparison_chart | absent data | corrected | The `production_rate` chart drew hard-coded placeholder bars (Norway 100/500, US Gulf 80/300) labelled as data. It now shows "not established"; any metric without inputs does the same. |
| sodir/visualization.py:create_field_ranking_chart | NaN, HL | corrected | NaN fields were ranked and labelled " nan", and the title "Top N" did not match the bars drawn. The title now counts fields without data. |
| sodir/visualization.py:create_production_chart | NaN, EM | left: minor | stacked_area: an absent oil/gas column plots as 0. NaN breaks the line, which is acceptable. |
| spain/reports/cores_html.py:render_spain_cores_html (economics panel JS) | NPV-, N | corrected | Every economics result had a green `.ok` panel. The panel is now neutral and states a negative or unknown net cashflow. |
| spain/reports/cores_html.py `fmt`/chart | N, EM | correct | null → "Unknown". Field totals use `min_count=len(group)` (unknown if any month missing). |
| canada/analysis/analysis.py:compare_production | NaN (not computed) | corrected | The placeholder returned aer/bcer/combined totals of 0 for any input. They are now None with status `not_evaluated` and record counts. |
| canada/analysis/analysis.py:_analyze_summary | TOT (failed province) | corrected | Provinces with `error` were dropped silently. They are now listed in `provinces_failed`. |
| canada/analysis/analysis.py:get_top_producers, _analyze_* pending | — | correct | These return [] or `pending_implementation`, which reads as not done. |
| brazil_anp/production/field_production.py:get_field_summary | NaN, EM, TOT | corrected | All-NaN oil gave total 0.0 and now gives NaN. Added `oil_months_reported` and `oil_months_missing`. |
| cli/commands/fdas.py:calculate_all | N, NaN, NPV-, IRR∅, PB∞, PB0 | corrected | PB0 printed "0.0 years" and now reads "Not applicable (no negative cashflow)". When the payback metric errored the row was silently omitted; it is now "Not established (reason)". IRR/MIRR/NPV give the reason, and extra IRR roots are listed. NPV- and PB∞ ("Never") were already correct. |
| cli/commands/fdas.py:analyze | missing data → verdict | corrected | Printed a green "Analysis Ready" and "Analysis completed" with no production, NPV, IRR or payback computed. Now "Not evaluated …". JSON gets `economics: not_evaluated`. |
| cli/commands/fdas.py:calculate_npv / calculate_irr / calculate_mirr | NPV-, IRR∅, NaN | correct | Sign kept. IRR∅ ends in an error with exit 1. MIRR NaN → "Cannot calculate". |
| cli/commands/sodir.py:analyze (portfolio summary, closing line) | N, NaN, TOT, failure | corrected | Missing/NaN totals printed "0.0"/"nan" and now read "Not established". Totals give their coverage. A field that was asked for and not found printed "Analysis completed successfully" and now prints "Analysis incomplete …". |
| cli/commands/sodir.py:collect, status (API table) | pending types; hard-coded badge | corrected | "Data collection completed successfully" printed even with types pending. The API endpoint table showed hard-coded green "Available" without any check and now shows "Not checked". |
| cli/commands/texas_rrc.py:collect; canada.py:collect; mexico_cnh.py:scrape/download | pending types | corrected | Same success line with pending items. Now uses the shared `cli/verdicts.py:completion_line`. |
| cli/commands/bsee.py:data | N, empty | corrected | Not found printed records "0" (JSON count 0); an empty frame printed green "Available"; the closing line always said "completed". Now "Not established"/"Empty"/"incomplete: n of m". |
| cli/commands/bsee.py:stats | hard-coded badge | corrected | "Module Status: Available" was hard-coded. It now depends on the module loading. |
| cli/commands/bsee.py:analyze/report closing lines | failure | left: router result not inspected | They print success after any router return. Whether the run succeeded needs the BSEE router result contract (outside the group). |
| lng_terminals/reports/quality_dashboard.py:generate_report/export_json | N, TOT | correct | Reports `scored_terminals` beside `total_terminals`. |
| scheduler/monitor.py:StatusReporter.build_report | statuses, records 0 | correct | Status is constrained to success/failure/skipped. records_updated is shown per job. |
| decommissioning/abex.py:comparison_report | TOT | correct | Excluded rows are counted by reason. |
| eia/weekly_series.py:snapshot_table | N, EM | correct | A blank CSV cell is the documented "no EIA value" contract. Missing or renamed series stop the export. |
| eia_us/production/drilling_productivity.py:rig_count_summary/net_change_summary | NaN | correct | NaN propagates. |
| energy_mix/irena.py:write_table | NaN | correct | Re-validated by `load_export` (finite required). |
| workflow_api/bsee_pilot.py:render_rolling_report / compute_metrics | NaN, TOT | left: metric keys pinned by registered definitions | NaN oil gives peak `max(0.0, nan)` = 0.0. Selected API12 wells absent from the snapshot are not counted. Adding keys breaks `build_metric_observations`. |
| validators/data_validator.py:generate_report | empty, all-NaN | correct | Empty → FAIL. 100 % missing → FAIL with column percentages. |
| drilling/batch_economics/economics.py:break_even_n_wells | no break-even | left: calculation (documented sentinel) | Returns 1 when no break-even exists within 200 wells. The docstring says so, but callers can read it as "break-even at 1 well". |

### Corrections (test → wrong output on main, observed)

All tests below were run against the HEAD versions of the touched source files; 27 of 30 failed there.
- `tests/unit/texas_rrc/test_report_verdicts_pro123.py`
  - `test_index_cumulative_boe_states_fields_left_out_of_total`: headline "2,025" summed 1 of 2 fields without saying so.
  - `test_index_active_fields_counts_unknown_well_status`: "1"; the unknown field counted as inactive.
  - `test_index_table_missing_cells_read_not_available_not_blank`: `<td></td>` for missing district and maturity.
  - `test_index_total_all_missing_is_not_zero`: "0" for a total with no data.
  - `test_field_subtitle_missing_class_is_not_blank`: subtitle ended "&bull; " (blank).
- `tests/unit/cli/test_report_verdicts_pro123.py`
  - `test_calculate_all_no_investment_payback_is_not_zero_years`: "Payback Period │ 0.0 years".
  - `test_calculate_all_missing_payback_row_is_shown`: payback row omitted (NaN input).
  - `test_calculate_all_irr_without_sign_change_states_reason`: fails on main because `summary_metric_rows` does not exist. The main output in the probe was "N/A" with no reason.
  - `test_fdas_analyze_does_not_report_ready_without_economics`: green "Analysis Ready" / "Analysis completed".
  - `test_sodir_portfolio_total_states_coverage_and_missing_reads_not_zero`: probe of main's inline code gave "0.0 BCF" / "nan%" with no coverage. The test fails on main because the helper is absent.
  - `test_sodir_analyze_missing_field_is_not_success`: "Analysis completed successfully" after a field KeyError. The helper is absent on main.
  - `test_bsee_data_retrieval_missing_is_not_zero_and_empty_is_not_available`: "0" + "Not found"; an empty frame showed "Available".
  - `test_calculate_all_negative_npv_and_never_payback`: regression guard; passes on main.
  - `test_collection_with_pending_types_is_not_success`: tests the new helper; passes on main because the helper file is new. Main's inline line was always "completed successfully".
- `tests/unit/sodir/test_report_verdicts_pro123.py`
  - `test_portfolio_reports_how_many_fields_each_total_covers`: no coverage keys; gas total 0.0 with no count.
  - `test_field_summary_missing_metrics_are_none_not_zero`: economic_viability 0.
  - `test_cashflow_summary_zero_irr_exists_and_missing_pi_is_none`: irr_pct None for IRR 0; PI 0 when missing.
  - `test_production_rate_comparison_does_not_plot_placeholder_values`: 4 placeholder bars.
  - `test_ranking_title_counts_fields_without_data`: "Top 3 Fields" with a NaN bar labelled " nan".
- `tests/unit/spain/test_report_verdicts_pro123_spain.py`
  - `test_economics_panel_has_no_green_ok_badge`: green `.ok` panel.
  - `test_negative_or_unknown_net_cashflow_is_stated`: no statement.
- `tests/unit/canada/test_report_verdicts_pro123.py`
  - `test_compare_production_placeholder_totals_are_not_zero`: totals 0.
  - `test_summary_lists_failed_provinces`: failed province dropped.
- `tests/unit/mexico_cnh/test_report_verdicts_pro123.py`
  - `test_production_pass_reason_counts_blank_volumes`: PASS reason with no blank count.
  - `test_production_reason_without_blanks`: no record count.
- `tests/unit/brazil_anp/test_report_verdicts_pro123.py`
  - `test_total_counts_months_without_oil`: no unreported-month count.
  - `test_total_with_no_reported_month_is_nan_not_zero`: total 0.0.
- `tests/unit/ukcs/test_report_verdicts_pro123.py`
  - `test_absent_month_inside_span_is_counted`: no gap count.
  - `test_none_measurement_is_not_established_not_a_crash`: TypeError on `float(None)`.
  - `test_negative_net_cashflow_keeps_its_sign`: guard; passes on main.

Existing tests updated (exact-dict expectations extended with the new keys; values unchanged):
- `tests/unit/sodir/test_analysis.py::test_summary_missing_metrics`: encoded the defect (missing → 0); now None.
- `tests/unit/brazil_anp/test_field_production.py`: two exact dicts get `oil_months_reported/missing`.
- `tests/unit/ukcs/test_report.py` (two dicts) and `test_report_workflow.py`: these get `months_absent_in_span` (0, None, 10). The value 10 is the gap main did not report.

New helper: `src/worldenergydata/cli/verdicts.py` (`completion_line`).

### Items left for the desk
- Committed byte outputs not regenerated:
  - `reports/field_development/spain_cores.html` needs `--cache-root`, which is not in the repo. It is already stale against main's renderer: the committed page still uses `Number(value || 0)`, which shows null as 0.
  - `reports/ukcs_reference/index.html` and `_facts.json` are an NSTA-live build, so a fixture rebuild would replace live data. They lack `months_absent_in_span`.
- Calculation defects in fdas (outside the group, `fdas/core/financial.py`):
  - `calculate_payback_period` returns 0 for all-positive or first-non-negative flows.
  - It returns the first crossing even when the cumulative later goes negative again: [-1000, 5000, -5000] → 1.0 years.
  - With NaN input the IRR error says "no rate gives NPV zero" rather than naming the non-finite input.
- texas_rrc production atlas: 0/0 share → 0.0; oil, gas and condensate have no availability flag (missing → 0).
- sodir npv_norway: `_calculate_profitability_index` returns 0 at zero capex; `_calculate_breakeven_price` returns 0 when there is no oil.
- drilling `break_even_n_wells` sentinel 1.
- workflow_api bsee_pilot metrics (see table).
- bsee CLI analyze/report success lines (router contract).
- brazil `aggregate` uses `sum(min_count=1)`, so a field-month with one well reporting and one blank is totalled over the reporting well only, without a count.
- Writers not probed in depth (time):
  - texas_rrc dossiers, opportunities and architecture_portfolio HTML; landman; west_africa; australia; kansas_kgs io; reservoir; subsea; well_planning reports; wind; semiconductor; international_sources.
  - testing/performance dashboards (test tooling).
  - Remaining cli commands: hse, lower_tertiary, ndbc, landman, marine_safety.

## PRO-123 audit: safety-cost-marine

Group: worldenergydata-{cost,marine_safety,safety_analysis,pipeline_safety,metocean,vessel_fleet,vessel_hull_models,baker_hughes}.
Probes key: N = None, X = NaN, A = absent key / not computed, E = empty input / zero windows, P = partial coverage (some rows missing), V = verdict badge.
NPV/IRR/payback probes do not apply here: no writer in this group renders NPV, IRR or payback.

| Writer (path:function) | Probes | Result | Correction |
|---|---|---|---|
| cost/reporting/benchmark_report.py:render_html, _number, _bars, write_report | N, X, A, E | correct | Inputs validated finite; None -> NOT_EVALUATED; OPEX/restatement shown NOT_EVALUATED |
| cost/workbook_reconciliation/report.py:render_report, _money, _text | N, small values | correct | None -> NOT_EVALUATED; <0.1 shown with sign |
| cost/benchmarks.py:_html, _figure | N, X | correct | Percentiles validated positive; small positives in sci notation. Comparable metadata cells blank when the source field is blank (left as source text) |
| cost/calibration/capex_estimator.py:render_report.number | N | correct | None -> "Not Evaluated"; NaN unreachable (inputs checked isfinite) |
| cost/timeseries/evidence_pack_render.py:render_html | N (VALUE_MM) | correct | VALUE_MM always populated by evidence_pack; not_public shown |
| cost/timeseries/portfolio_trace.py:render_trace_html, write_trace_outputs | N | correct | low/high None -> "unavailable"; totals NOT_EVALUATED |
| cost/concept_estimate.py:estimate_concept (JSON) | A | correct | OPEX/ABEX NOT_EVALUATED with reason; money year in unit |
| cost/sanctioned_register.py:largest | N | correct | None CAPEX filtered before sort (list, not report) |
| metocean/statistics/reporting.py:add_weather_windows | E, X | corrected | zero windows / NaN |
| metocean/statistics/reporting.py:add_eva | X | corrected | NaN return value |
| metocean/statistics/reporting.py:add_joint, _params_to_html | A | corrected | missing mu/variance |
| metocean/statistics/reporting.py:add_contour, _render_html | A | correct | counts only |
| metocean/unified/dashboard.py:build_summary_stats, build | X, P | corrected | NaN std/mean; excluded rows |
| metocean/cli.py:unified (summary table) | X, A, P | corrected | 'nan' / 0.000 defaults |
| metocean/exporters/csv_exporter.py:export_summary | N, X, P | corrected | blank cells, NaN mean |
| metocean/exporters/csv_exporter.py:export | N | left: raw observation export; blank is CSV NA for a raw record, no aggregate |
| marine_safety/analysis/cause_report.py:_generate_executive_summary | N, A, P | corrected | missing casualties as 0 |
| marine_safety/analysis/cause_report.py:_generate_hatch_analysis | A, P | corrected | casualties as 0; top-10 table without count |
| marine_safety/analysis/cause_report.py:_generate_statistical_findings | E | correct | percentages guarded |
| marine_safety/analysis/cause_report.py:_generate_executive_summary (0 incidents) | E | left: ZeroDivisionError (crash, not a misread) |
| marine_safety/analysis/incidents/hatch_statistics.py:get_consequence_statistics | N, A, P | corrected | missing as 0; None crashed |
| marine_safety/analysis/incidents/hatch_reports.py:generate_summary_report | A | corrected | `.get(..., 0)` defaults |
| marine_safety/analysis/incidents/hatch_reports.py:generate_comprehensive_report, generate_trend_report | A | correct after hatch_statistics fix (uses same consequence stats) |
| marine_safety/analysis/cause_statistics.py:get_cause_summary (DB) | E, N | left: empty set returns fatalities 0 / average_severity 0.0; needs SQLAlchemy session to test |
| marine_safety/reports/quality_dashboard.py:_calculate_quality_score | E | left: calculation (no duplicate links scored as 100 % verification) |
| marine_safety/reports/quality_dashboard.py:print_console, _print_plain | N | correct | counts from SQL; completeness % over total |
| safety_analysis/reports/classification_report.py:from_evaluation | N, X, A | corrected | 0.0% / nan% |
| safety_analysis/reports/classification_report.py:_class_metrics_chart, _model_comparison_chart | A | corrected | missing metric drawn as 0 bar |
| safety_analysis/reports/incident_report.py:from_dataframe | P | corrected | severity cards drop rows silently |
| safety_analysis/reports/correlation_report.py:from_results | X | corrected | NaN peak 'nan' / chosen as strongest (unreachable via compute(): NaN replaced by 0 upstream) |
| safety_analysis/reports/base_report.py:_build_summary_cards | — | correct | renders strings supplied |
| safety_analysis/risk_index/dashboard.py:_create_risk_matrix, _assemble_html | A | left: scorer fills missing raw metrics with 0.0 (_safe_float) and DEFAULT_SCORE before display; display cannot distinguish |
| safety_analysis/risk_index/cli.py:_build_dashboard_html | X | left: same upstream fill; NaN cannot arrive |
| safety_analysis/equipment/report_section.py:render_markdown | A, P | correct | coverage and lower-bound statements present; flag counts are text-detected (see desk) |
| safety_analysis/equipment/table.py:summarise, coverage, write_csv | A | correct | cause coverage counts explicit |
| pipeline_safety/workflow.py:case_study_narrative | V, A | corrected | "Monitor : 0" for a category never evaluated |
| pipeline_safety/workflow.py:verdict_summary | A | left: API dict keeps monitor 0 (existing contract test) |
| pipeline_safety/pipeline_safety.py:_run_ffs (CSV/JSON) | N | left: remaining_life_years None written blank in CSV; existing test (issue 1297) pins blank CSV NA |
| vessel_hull_models/cli.py:validate | V, A | corrected | "File is valid" beside dimension mismatch / unchecked dims |
| vessel_hull_models/cli.py:validate dims `.get(..., 0)` , gdf_info | A | unreachable | get_stats always returns dimensions |
| vessel_hull_models/provenance.py, visualization/plotly_3d.py | — | correct | no numeric verdicts |
| vessel_fleet/quality/merge_readiness.py:assess_merge_readiness | V, E | correct | PASS only when evaluated; NOT_EVALUATED otherwise |
| vessel_fleet/fleet_catalog.py:build_fleet_catalog | P | left: depth range covers rated listings only, count is distinct hulls; committed YAML cannot be regenerated offline (curated CSVs absent) |
| vessel_fleet/storage/csv.py, parquet.py | N | correct | raw record export |
| baker_hughes/report.py:generate_report | E, A, N | correct | incomplete statuses explicit; schema not_evaluated does not mark overall incomplete (documented #1335) |
| baker_hughes/analysis.py:aggregate_rig_counts | E, X | correct | incomplete windows NaN, missing counts rejected |

### Corrections (test file, test name, output on main)

tests/unit/metocean/test_report_verdicts_pro123.py
1. `test_weather_windows_without_any_window_do_not_show_mean_zero_hours` — main printed "Mean window (h): 0.0" with zero windows; now "not established; no window of at least 12 h below the threshold".
2. `test_weather_windows_nan_operability_is_not_printed_nan` — main printed "nan%" / "nan"; now NOT_EVALUATED.
3. `test_eva_return_period_table_nan_is_not_printed_nan` — main return-period table printed "NaN"; now NOT_EVALUATED (na_rep).
4. `test_joint_model_missing_conditional_parameters_are_not_blank` — main left mu_tp / variance_tp cells blank; now NOT_EVALUATED.
5. `test_dashboard_summary_table_shows_missing_values_and_no_nan` — main dashboard table printed "NaN" (std of one value, all-NaN group) and silently excluded NaN rows (no `missing` column); now NOT_EVALUATED and a `missing` column.
6. `test_cli_unified_summary_does_not_print_nan` — main CLI summary printed "nan" for mean/min/max of an all-NaN parameter (and `0.000` default for absent keys); now NOT_EVALUATED plus `missing` column.
7. `test_csv_summary_field_without_values_is_not_blank_and_counts_are_stated` — main wrote "nan" mean when one value was NaN and blank cells for a field without values; now NaN treated as missing, NOT_EVALUATED, and `<field>_n` coverage column.

tests/unit/marine_safety/test_report_verdicts_pro123.py
8. `test_executive_summary_without_casualty_counts_does_not_report_zero` — main: "0 fatalities and 0 injuries reported" when no incident carries a count; now "not reported (0 of 2 incidents report a count)".
9. `test_executive_summary_partial_counts_state_coverage` — main raised TypeError on a None count; now "2 (1 of 3 incidents report a count)".
10. `test_hatch_section_casualties_and_row_limit_are_stated` — main: "Associated Fatalities: 0", and a 10-row table of 12 incidents without a count; now "not reported" and "Showing 10 of 12".
11. `test_consequence_statistics_do_not_add_missing_counts_as_zero` — main raised TypeError on None (and absent counts summed as 0); now totals over reporting incidents, None when none, plus `*_reported_incidents` / `*_not_reported_incidents`.
12. `test_summary_report_without_casualty_counts_is_not_zero` — main: total_fatalities 0 / total_injuries 0; now None with coverage fields.

tests/unit/safety_analysis/test_report_verdicts_pro123.py
13. `test_missing_accuracy_is_not_reported_as_zero_percent` — main: "0.0%"; now NOT_EVALUATED.
14. `test_nan_and_missing_weighted_metrics_are_not_nan_or_zero` — main: "nan%" accuracy, "0.000" precision/recall; now NOT_EVALUATED.
15. `test_missing_per_class_metric_is_not_drawn_as_zero_bar` — main bar y=[0.0]; now gap (None).
16. `test_severity_cards_state_incidents_without_recorded_severity` — main: Total 4, severity cards sum 2, no statement; now "Not In Severity Counts: 2".
17. `test_nan_peak_correlation_is_not_reported_as_strongest_or_nan` — main: "Strongest Correlation: nan"; now 0.600 from evaluated assets, NaN section reads NOT_EVALUATED.

tests/unit/pipeline_safety/test_report_verdicts_pro123.py
18. `test_unevaluated_monitor_category_is_not_printed_as_zero` — main: "Monitor : 0" (assess_ffs never assigns monitor); now "NOT_EVALUATED (no sourced monitoring threshold)" when zero.

tests/unit/vessel_hull_models/test_report_verdicts_pro123.py
19. `test_dimension_mismatch_is_not_reported_as_valid_file` — main: "✓ File is valid" beside "LOA mismatch"; now "File parses" + "Dimension check: FAIL (1 of 1 ...)".
20. `test_unrequested_dimension_check_reads_not_evaluated` — main: "✓ File is valid" with no dimension check; now "Dimension check: NOT_EVALUATED".
    `test_matching_dimensions_read_pass` — guard for the PASS branch (fails on main only because the line did not exist).

### Left for the desk

- safety_analysis/analysis/correlation.py:compute replaces NaN correlations with 0.0, so an undefined correlation reports peak r = 0.000 at the first lag (calculation).
- safety_analysis/risk_index/scorer.py: `_safe_float` maps missing raw metrics to 0.0 and `_safe_normalize` fills DEFAULT_SCORE; dashboards cannot show those as missing (calculation).
- metocean/statistics/weather_windows.py:operability stores mean_window 0.0 with no window, operability 0.0 for an empty series, and swallows metocean-stats exceptions as zero windows (calculation; display now guards the zero-window case only).
- marine_safety/reports/quality_dashboard.py:_calculate_quality_score scores "no duplicate links" as 100 % verification (not evaluated read as good; calculation).
- marine_safety/analysis/cause_statistics.py:get_cause_summary: empty selection returns fatalities 0 and average_severity 0.0; DB-backed, not tested here.
- marine_safety/analysis/cause_report.py executive summary raises ZeroDivisionError for 0 incidents.
- safety_analysis/equipment: fatality/injury flags for BSEE rows come from a text regex; "Records with a fatality: N" is a lower bound not stated as such.
- vessel_hull_models/cli.py:validate keeps exit code 0 on a dimension FAIL (behaviour change not made).
- pipeline_safety CSV keeps blank for None remaining_life_years (pinned by tests/unit/pipeline_safety/test_missing_text.py, issue 1297).
- vessel_fleet/fleet_catalog.py: depth range over rated listings only, with no coverage count; committed data/intervention_fleet_catalog.yml cannot be regenerated offline.
- Byte-pinned/committed outputs that would change if regenerated (not regenerated; generator not runnable offline): examples/marine_safety/reports/full_cause_analysis_report.html (generator imports the removed `worldenergydata.modules` path and uses sample data).

## Operator coverage check for #2512

Checked `build_page`, `render_markdown` and `render_html` in
`src/worldenergydata/analysis/small_operator_screen/onepager.py` with
`tests/unit/analysis/test_operator_onepager.py`. These pages report production
and screening results. They have no NPV, IRR or payback figures.

The window covers every month for each well with production attributed to
that well. Lease records stay out of both the total and the coverage count.
An absent month or blank volume counts as missing. A reported zero counts
as data. The cutoff rate and monthly table state how many wells lack data.
A month with no data reads `not captured`.

In the synthetic example, four wells over three months give 12 well-months.
The reporting counts are 3, 3 and 4, leaving two gaps. The total remains
930 + 580 + 720 = 2,230 bbl. The cutoff rate is 720 / 31 = 23.2 bopd
to one decimal place in both the summary and the table.

## Continual improvement

Keep a coverage case alongside each report fixture so a missing observation
cannot silently change the interpretation of a total.
