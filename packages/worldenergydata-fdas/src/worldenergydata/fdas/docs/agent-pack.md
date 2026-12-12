# FDAS module knowledge pack

| Header | Value |
| --- | --- |
| Module | `fdas` |
| Repository | `worldenergydata` |
| Path | `packages/worldenergydata-fdas/src/worldenergydata/fdas` |
| Pack revision | 1, 2026-10-21 |
| Code revision | `e73bda871798429eeb6dda0d16ed5520548d6cad` |
| Analysis family | EC (engineering calculations); gates per AQG r0 §10 Python calculations row |
| Quality role | Calculations quality manager, pending data quality appointment |
| Status | DRAFT; independent clearance pending |

Except for the correction rows identified below, use the code revision above for every source citation. Treat the execution records below as observations of the cited test nodes at that revision, rather than as facts established by test source alone. The proposed QA criteria supplement the existing assertions; a passing regression does not clear a known calculation defect.

Correction scope: R2, I6 and the royalty limitation rows in sections 6 and 9 refer to the accompanying royalty-correction revision, superseding their historical observations at the header pin. All other source citations and execution records retain that pin; the correction does not requalify the module. The corrected deck records revision 2 and retains its original effective date without asserting current legal applicability.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 0 | 2026-10-15 | Initial draft with pinned source citations and offline execution evidence. |
| 0, correction | 2026-10-15 | Expand method inventory and output QA criteria; correct skip descriptions and record source inconsistencies. |
| 1 | 2026-10-21 | Record the corrected royalty provenance, refresh R2 and I6 test references, and distinguish the remaining legacy-default discrepancy. |

## 1. Purpose and scope

FDAS implements periodic NPV, trimmed NPV, monthly MIRR, IRR and discrete payback; `EconomicsQuery.npv` converts sequences to arrays before delegation. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L25-L115] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L118-L200] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L203-L276] [packages/worldenergydata-fdas/src/worldenergydata/fdas/api.py:L90-L98]

`ProductionProcessor` aggregates production by identifier and month, detects first oil, computes cumulative volumes and water cut, and creates summaries and pivots; `ProductionForecaster` implements exponential and hyperbolic formulas. [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L58-L137] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L139-L236] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L300-L353]

`CashflowEngine` combines production, supplied drilling days, assumptions, oil prices, optional gas prices and a royalty deck into monthly rows; its fixed OPEX, facilities CAPEX and monetary scaling limitations are recorded in section 6. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L456-L589]

`FDAS.router` supports CSV cashflow metrics and an NPV sensitivity matrix, producing CSV and JSON files; `FDASReportBuilder` separately assembles Excel summary and detail sheets. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L21-L82] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L84-L162] [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L392-L442]

The country contract normalizes production and metadata; disclosure analytics delegates to the cost package rather than estimating costs within FDAS. [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/contract.py:L75-L127] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/field_concept_normalizer.py:L145-L170] [packages/worldenergydata-fdas/src/worldenergydata/fdas/api.py:L301-L344]

The member metadata declares version `0.1.0` and Alpha status, while the import module exposes `1.0.0`; these are declarations, not an engineering qualification or a routing maturity rating. [packages/worldenergydata-fdas/pyproject.toml:L5-L22] [packages/worldenergydata-fdas/src/worldenergydata/fdas/__init__.py:L99-L101]

UNVERIFIED: U1 — README claims of complete validation, complete coverage and faster execution are not established as module-wide qualification by this pack; see section 10. [packages/worldenergydata-fdas/src/worldenergydata/fdas/README.md:L7-L17]

## 2. Inputs and outputs

### Inputs

| Input | Unit / convention | Allowed range and default | Source and implementation |
| --- | --- | --- | --- |
| `cashflows`, annual discount rate, `period` | Caller-selected common currency; positive inflow, negative outflow; first element at time zero | Nonempty; NPV rate accepted in [-1, 1]; monthly default or annual; endpoint -1 needs separate qualification | `EconomicsQuery.npv`; no implicit currency conversion. [packages/worldenergydata-fdas/src/worldenergydata/fdas/api.py:L64-L76] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L141-L166] |
| Raw production frame | `PROD_DATE`; oil/water bbl, gas Mcf; grouping identifier | Constructor requires date and oil only; default group `API_WELL_NUMBER`; downstream methods need additional columns | `ProductionProcessor`; no global numeric/range validation. [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L30-L59] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L151-L164] |
| Unified country production | `year`, `month`, `oil_bbl`, `gas_mcf`, `water_bbl`, `region`, `field_name` | Month 1–12; numeric year/month; empty input produces typed empty; volume coercion can produce NaN | `to_fdas_production`; no aggregation across entities. [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/contract.py:L32-L55] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/contract.py:L96-L127] |
| Monthly production | `YEAR_MONTH` as YYYY-MM; `MONTHLY_OIL_BBL`; optional `MONTHLY_GAS_MCF` | Supply a single entity with one row per month; oil-only dict conversion otherwise overwrites duplicate months | `CashflowEngine.generate_monthly_cashflow`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L516-L544] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/gas_revenue.py:L18-L34] |
| Drilling timeline and cost assumptions | `drilling_monthly` days; host/SURF million USD, rig rate million USD/day, variable OPEX USD/bbl | No inferred drilling duration; absent timeline warns and yields zero drilling CAPEX; parameter lookup can fall back to default row/value | `AssumptionsManager.get` and cashflow generator. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L29-L41] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L233-L265] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L489-L514] |
| Oil deck and differential | YYYY-MM → USD/bbl; differential added to price | Missing month silently defaults to 75.0 USD/bbl; differential defaults to zero | `calculate_revenue`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L266-L297] |
| Optional gas deck | YYYY-MM → realized USD/Mcf | Finite, nonnegative price and volume every production month; zero permitted; no deck leaves gas unpriced | `monthly_gas_revenue`; caller supplies any heating-value conversion or escalation. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/gas_revenue.py:L9-L44] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L530-L544] |
| Fiscal YAML | Schema 1; royalty fraction dimensionless; sliding-scale rate bbl/day | Exact four development keys for flat model, fractions in [0, 1]; ordered finite thresholds and final unbounded band; provenance strings required | `validate_deck`, `_validate_royalty`, `_validate_bands`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/schema.py:L72-L163] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/schema.py:L166-L233] |
| Water depth / metadata | Classifier ft; metadata transform accepts m | `<500` ft dry; `[500,6000)` ft subsea15; `>=6000` ft subsea20; missing → unknown; mapping transforms are explicit | `classify_dev_system_by_depth`, `dev_system_from_water_depth_m`, `FieldMetaMapping`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L85-L116] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/field_concept_normalizer.py:L78-L87] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/field_concept_normalizer.py:L145-L170] |
| Excel assumptions / oil prices | Assumption column units above; `year_month`, `wti_price` USD/bbl | Default sheets `assumptions` and `WTI`; assumptions loader transposes when `DEV_SYSTEM` and more than two columns exist | `AssumptionsManager.from_excel`, `PriceDeckManager.from_excel/get_price`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L146-L195] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L365-L405] |
| Durable workflow configuration | CSV `cashflow` column; explicit common currency and period required by consumer | Router defaults to annual and rate 0.10; CSV is the only supported cashflow source | `FDAS._run_field_npv`, `_read_cashflows`. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L38-L48] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L148-L162] |

### Outputs

| Output | Unit / convention and limitations | Implementation |
| --- | --- | --- |
| `MONTHLY_OIL_BBL`, `MONTHLY_WATER_BBL`, `MONTHLY_GAS_MCF` | Monthly summed bbl/bbl/Mcf; raw processor uses pandas monthly Period; country contract uses string | [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L75-L101] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/contract.py:L116-L127] |
| `FIRST_OIL_DATE`, `CUMULATIVE_OIL_BBL`, `WATER_CUT` | First date at or above threshold (default 10 bbl); first-oil cumulative sum excludes below-threshold rows; water cut is dimensionless water/liquid | [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L103-L137] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L151-L164] |
| Monthly cashflow rows | Revenue/cost labels USD; net = gross revenue minus royalty and five cost components; actual CAPEX scaling is defective | [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L60-L94] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L562-L587] |
| NPV / MIRR / IRR / payback | NPV retains currency unit; rates dimensionless; payback is a zero-based discrete index and years, infinite if never reached; aggregate errors become None plus error fields | [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L159-L166] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L223-L276] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L367-L406] |
| CSV / JSON workflow files | Summary, metrics and sensitivity matrix; JSON maps nonfinite floating values to null; no unit-conversion layer | [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L53-L82] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L126-L146] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L172-L181] |
| Excel workbook | Summary, monthly cashflow and optional production/CAPEX sheets; currency/discount labels are fixed presentation strings, not evidence of conversion | [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L122-L140] [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L227-L250] [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L424-L442] |

No spatial coordinate or phase convention is used by the financial operations above; the relevant origin is the first cashflow index, with a separate re-origin for trimmed calculations. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L159-L200]

## 3. Method and governing standards

| Method | Implemented rule | Reference / qualification |
| --- | --- | --- |
| NPV | Sum `C[t]/(1+r_period)^t`; monthly rate `(1+r_annual)^(1/12)-1`; annual rate unchanged | Code-defined formula, with time zero included; no standards clause cited by the function. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L149-L166] |
| Trimmed NPV / monthly MIRR | Endpoints use `abs(C)>1e-6`; preserve intermediate zeros; MIRR compounds positives forward, discounts negatives back, then annualizes monthly return | Compatibility implementation; do not treat the Excel label as independently checked vendor behaviour. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L72-L115] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L192-L200] |
| IRR / payback | `numpy_financial.irr`; monthly compounding to annual; payback is first nonnegative cumulative sum, without interpolation | Algorithm and discrete convention. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L223-L276] |
| Revenue and cost | Oil volume × realized oil price; optional gas volume × explicit gas price; day count × rig rate; well count × SURF unit cost; host cost evenly allocated backwards including first-oil month | Component methods do not establish completeness of generator cost lines. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L192-L297] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/gas_revenue.py:L24-L34] |
| Royalty | Sliding scale selects first inclusive threshold; oil rate is monthly oil volume/calendar days; flat/none paths use explicit argument, then deck, then assumptions | Current royalty behaviour, including leap-year day counts; no income-tax computation in this path. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/terms.py:L80-L109] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L305-L385] |
| Forecast | Exponential uses effective annual decline converted to monthly; hyperbolic uses years and nominal initial decline, with exponential branch at `b=0` | Distinct decline-rate conventions; no published calibration is asserted. [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L300-L353] |
| Fiscal provenance | Loader checks required nonempty strings and schema; the metadata-mutation test establishes unchanged royalty output for changes to fiscal currency, discount and price marker | Provenance presence does not establish source authority or current law. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/schema.py:L187-L233] [tests/unit/fdas/fiscal/test_cashflow_fiscal.py:L59-L73] |

Reference class: repository algorithms and compatibility tests; no governing engineering standard or standards-derived `Citation` sidecar is identified in these implementing functions. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L25-L115] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L167-L297]

UNVERIFIED: U2 — legal correctness, current applicability and effective dates of the shipped fiscal assumptions are not checked against their external sources; the YAML provenance is a reference lead, not acceptance evidence. [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/decks/us_gom.yml:L26-L33] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/decks/norway.yml:L21-L28] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/decks/uk.yml:L25-L32]

## 4. Validated worked examples

Status fields are reserved for the recorded offline executions at the header pin. Use the synthetic monetary unit USD consistently within each case; these are algorithm checks, not field economics qualifications.

| Case / kind | Independent basis or regression source; input | Expected / tolerance and basis | Existing test node ID | BASE / AFTER |
| --- | --- | --- | --- | --- |
| V1 validated, closed form | At zero rate the discounted sum equals the arithmetic sum; inline array `[-1000,300,300,300,300]` | 200.0 USD; existing assertion explicitly supplies `abs=1e-6` USD; H1 separately requires absolute residual ≤1e-6 USD | `tests/unit/fdas/test_financial.py::TestCalculateNpv::test_zero_discount_rate` [tests/unit/fdas/test_financial.py:L107-L111] | PASS / PASS |
| V2 validated, closed form | One annual period: `-1000+1100/(1+r)=0`, hence `r=0.1`; inline array | Annual IRR 0.1 (1); existing `np.isclose` assertion explicitly sets atol 0.001 (1) | `tests/unit/fdas/unit/test_financial.py::TestIRR::test_basic_irr_calculation` [tests/unit/fdas/unit/test_financial.py:L154-L161] | PASS / PASS |
| V3 validated, closed form | Annual array `[-1000,500,500,500]`, annual rate 0.10; sum discounted at t = 0–3 | 243.426 USD; existing `np.isclose` sets atol 0.01 USD (default rtol also applies); separate hand probe requires absolute residual ≤0.01 USD | `tests/unit/fdas/validation/test_against_original.py::TestNumericalAccuracy::test_npv_precision` [tests/unit/fdas/validation/test_against_original.py:L266-L278] | Execution recorded in the correction record below |
| V4 validated, closed form | Monthly array: −1000 USD at t = 0, zeros at t = 1–11, +1100 USD at t = 12; annual rate 0.10 | NPV 0 USD; absolute residual ≤1e-9 USD; `(1+r_month)^12=1.10` | Separate arithmetic probe of `calculate_npv`, not a committed pytest node; [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L149-L166] | Execution recorded in the correction record below |
| R1 regression | Padded versus unpadded stream, same implementation | Monthly and annual MIRR agree under the existing `assert_allclose` assertions, explicitly set rtol 1e-6 (1) | `tests/unit/fdas/unit/test_financial.py::TestExcelLikeMIRR::test_mirr_with_zero_padding` [tests/unit/fdas/unit/test_financial.py:L39-L49] | PASS / PASS |
| R2 regression | Decked versus deckless engine, inline production/price/timeline fixture; source-note royalty hand calculation | Same row counts, dates and seven non-royalty/non-net component vectors across four development-system keys; dry-tree royalty agrees; deep-water royalty follows the source note and net cashflow changes by the royalty saving | `tests/unit/fdas/fiscal/test_deck_parity.py::test_deckless_vs_us_gom_only_royalty_and_net_change` [tests/unit/fdas/fiscal/test_deck_parity.py:L46-L82] | PASS / PASS at the correction revision |

Original-code and captured-output comparisons are regression candidates only; the nominal published MIRR example asserts positivity rather than matching its cited value, and the golden comparison only checks nonempty output. [tests/unit/fdas/validation/test_against_original.py:L56-L70] [tests/unit/fdas/validation/test_against_original.py:L248-L260] [tests/unit/fdas/validation/test_against_original.py:L280-L293]

## 5. QA gates

Gate applicability: AQG r0 §10, Python calculations row; G5 applies to every family. Proposed checks below require retained inputs, node outcomes and source revision before a calculation is qualified.

| Gate | Applicability / route |
| --- | --- |
| G0 | Applicable: production schemas, month keys, gas units and fiscal provenance; checks I1–I6 and E1 |
| G1 | Applicable: Python import and offline pytest routes; no external program deck is generated; checks L1–L2 |
| G2 | Applicable: independently evaluated arithmetic and dimensional reconciliation; checks H1–H6 |
| G3 | NOT_APPLICABLE: no time-domain dynamics model in the cited monthly economic generator. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L456-L589] |
| G4 | NOT_APPLICABLE: no body/mesh/diffraction computation in the cited generator. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L456-L589] |
| G5 | Applicable: module-output QA appendix and result accounting; checks E2–E3 |

| Check | Executable route / quantity | Proposed numeric pass criterion and unit | Evidence / current disposition | Gate |
| --- | --- | --- | --- | --- |
| I1 | `to_fdas_production`; `test_maps_to_exact_fdas_columns`, `test_bad_month_rejected` | Exactly 5 columns; 0 accepted month-13 rows; 2 valid fixture rows | Existing assertions. [tests/unit/fdas/adapters/test_contract.py:L40-L43] [tests/unit/fdas/adapters/test_contract.py:L98-L105] | G0 |
| I2 | `monthly_gas_revenue` via `test_invalid_gas_price_is_rejected`, `test_invalid_gas_volume_is_rejected`, `test_gas_deck_requires_volume_column_and_unique_periods` | 0 accepted negative/nonfinite USD/Mcf prices or Mcf volumes; 0 accepted duplicate month keys | Existing rejection assertions; oil-only path needs the same completeness check separately. [tests/unit/fdas/analysis/test_gas_cashflow.py:L85-L117] | G0 |
| I3 | `validate_deck`; `test_unknown_top_level_field_rejected`, `test_provenance_fields_required_nonempty` | 0 accepted unknown keys; 0 blank required provenance strings across 4 fields | Existing schema assertions, not a legal-source check. [tests/unit/fdas/fiscal/test_terms.py:L98-L109] [tests/unit/fdas/fiscal/test_terms.py:L155-L169] | G0 |
| I4 | `classify_dev_system_by_depth`, `dev_system_from_water_depth_m`; boundary tests | 0 classification mismatches at 500 ft and 6000 ft; 0 mismatches across the 5 tested metre-input cases, including missing and comma-formatted values | Existing boundary assertions. [tests/unit/fdas/core/test_config.py:L85-L95] [tests/unit/fdas/adapters/test_field_concept_normalizer.py:L50-L55] | G0 |
| I5 | Join every production month to the oil-price deck before `calculate_revenue` | Production months without a price key: 0 (count); months using the 75.0 USD/bbl fallback: 0 (count) | Proposed input audit; no rejecting check exists in the generator; the fallback regression is not qualification. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L291-L295] [tests/unit/fdas/analysis/test_cashflow.py:L209-L215] | G0 |
| I6 | Compare each development-system royalty and the default fallback with the same deck source note | Exact decimal rate agreement across 15 country/system cases; 0 cases lacking an explicit source-note mapping (count) | PASS at the correction revision: `tests/unit/fdas/fiscal/test_source_rates.py::test_royalty_rate_equals_its_source_note`; revision-2 provenance regression also passes. Six UK/Norway income-tax metadata cases agree with their notes. Gulf federal_cit has no source-note percentage; its qualification and current legal applicability remain open under #736. [tests/unit/fdas/fiscal/test_source_rates.py:L26-L74] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/decks/us_gom.yml:L16-L39] | G0 |
| L1 | `test_fdas_public_api_surface`, `test_fiscal_decks_ship_as_package_data` | 0 missing public symbols among 6; 3 readable deck files | Imports/resource checks. [tests/unit/fdas/test_packaging.py:L37-L58] | G1 |
| L2 | Full module tests and contracts using the execution record in section 10 | 447 collected; errors 0; failures 0 except the named 50.0 ms timing node, issue pending (5); skipped 2 with reasons (count); all 4 original section-4 nodes executed | Distinguish unchanged baseline failures and missing fixtures; they do not clear engineering results | G1 |
| H1 | `calculate_npv`, V1 hand sum | Absolute difference ≤1e-6 USD from 200.0 USD | Closed-form node V1; the separate strict arithmetic probe returned exactly 200.0 USD at the code pin, PASS. [tests/unit/fdas/test_financial.py:L107-L111] | G2 |
| H2 | `calculate_irr`, V2 hand root | Proposed absolute difference ≤0.001 (1) from 0.1, in addition to the existing assertion | Closed-form node V2; an additional absolute bound, without relaxing the existing test; the separate arithmetic probe passed at the code pin. [tests/unit/fdas/unit/test_financial.py:L154-L161] | G2 |
| H3 | Inspect `generate_monthly_cashflow` dimensional route: sum host/drilling USD fields versus million-USD component totals converted by 1e6 | Absolute residual ≤0.01 USD for each nonzero capital total; fixed/SURF cost coverage: 0 omitted required categories | FAIL by source inspection: direct assignments, fixed/facilities zero; no detection test exists; issue pending (1). Reference route: section-9 row (a), which converts million USD and includes facilities/fixed OPEX. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L489-L514] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L562-L571] | G2 |
| H4 | Inspect annual `calculate_all_metrics` MIRR route against one-period root with array `[-1000,1100]` | Absolute annual-rate residual ≤0.001 (1) from 0.1 | FAIL: arithmetic probe returned annual MIRR 213.8% against the 10.0% closed-form target; source inspection confirms monthly annualization by power 12; no annual MIRR detection test exists; issue pending (2). [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L85-L113] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L378-L386] | G2 |
| H5 | `calculate_npv`, V3 annual closed form at 10.0% | Absolute residual ≤0.01 USD from 243.426 USD | Existing precision node plus strict hand probe; correction execution below. [tests/unit/fdas/validation/test_against_original.py:L266-L278] | G2 |
| H6 | `calculate_npv`, V4 monthly hand value at 10.0% annual | Absolute NPV ≤1e-9 USD | Separate hand probe; correction execution below. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L149-L166] | G2 |
| E1 | Resolve pack source references using `git show` at the pin; inspect 10 selected supporting ranges | 0 absent files, 0 out-of-range citations; 10/10 semantic matches | Citation resolver and manual sample record, retained with the review evidence | G0 |
| E2 | Reconcile pytest node outcomes and input digests with the pin, pack and issue drafts | 6/6 example outcomes including the two hand probes; 0 unaccounted test outcomes; 0 input digest mismatches | BASE/AFTER records and SHA-256 inventory, retained with the review evidence | G5 |
| E3 | Audit every `{label}_summary.json`, `{label}_metrics.csv` from `FDAS._run_field_npv` and every `FDASReportBuilder` workbook against an appendix generated from I, L and H records | Metric fields without a PASS record: 0 (count); unflagged `mirr_annual` values for `period: annual` while H4 is open: 0 (count); fingerprint mismatches: 0 (count) | Proposed output qualification, not implemented: retain input `cashflows.csv` SHA-256, period, annual discount rate, cashflow count, per-metric check IDs/statuses, and code revision; embed the appendix in JSON/workbooks and link the identical appendix from CSV. In-memory workbook inputs need retained canonical cashflow CSV bytes. Current writers emit no such appendix, so G5 remains OPEN, issue pending (3). [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L53-L77] [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L376-L442] | G5 |

G2 is not cleared for complete economic use: H3 and H4 remain failed checks with scoped issue drafts. V1 and V2 test isolated primitives and must not be used to qualify the defective generator or aggregate annual-MIRR path. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L562-L586] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L378-L386]

## 6. Known failure modes and pitfalls
sweep: 833 found

The sweep covers all 27 Python source files under this module at
`40e114b534977725cf2a51314ae425ea3c3627e3`. The count is source-line review candidates, not confirmed defects:
intentional counters, internal conversions, declared units and rethrown errors
are retained to avoid treating a lexical match as evidence of a defect or of
coverage. Multiple categories at one source line share one row. Existing
qualified findings remain in the table below; the additional inventory does not
qualify the module for engineering use.

The sweep parses every source file with `ast.parse` and visits every exception
handler, `continue`, null/empty literal return, numeric conversion, zero/epoch
initializer and fractional numeric default. Function defaults, dictionary values,
`get`, `setdefault`, `fillna`, keyword arguments, conditional expressions,
boolean fallbacks and scalar returns are included. A line scan also
retains unit/period declarations and cache/persistence boundaries. Numeric
conversions are retained regardless of whether their operand is external text;
cache writes are retained regardless of whether their input is empty. This is a
conservative inventory rather than a claim that all retained sites are failures.
The exact lexical cross-checks are:

```sh
rg -n --glob '*.py' 'except|continue|return None|return \[\]|return \{\}|= 0(\.0)?\b|1970|int\(|float\(|0\.05|5 *%' packages/worldenergydata-fdas/src/worldenergydata/fdas
rg -ni --glob '*.py' 'unit|bbl|mcf|usd|feet|psi|metres|million|billion|percent|annual|monthly|cache|pickle|to_csv|to_parquet|write_text|write_bytes|json\.dump' packages/worldenergydata-fdas/src/worldenergydata/fdas
```

Inventory source citations use Git blob object IDs with line numbers. Each blob
is verified against the source bytes at the pin; `git show <blob>` reads those
bytes without requiring a checkout. Source names are omitted to avoid repeating
identifying discovery names. Detection for an individual inventory site is not
established by a module-wide test count. Each unqualified site is therefore
recorded as having no detection check; issue pending (1).

| Symptom / cause | Detection or absence | Record / disposition |
| --- | --- | --- |
| Missing oil prices become an assumed constant; missing assumptions can select the default row or scalar without provenance | I5: 0 missing month keys and 0 fallback-priced months (count); existing `test_missing_price_uses_default` preserves the fallback, rather than rejecting incomplete pricing | Issue pending (1), source observations at the header pin. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L291-L295] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/config.py:L237-L265] [tests/unit/fdas/analysis/test_cashflow.py:L209-L215] |
| Skipped baseline comparisons and historical examples can overstate assurance | SKIPPED: unconditional golden-baseline placeholder (`pass`); run-time skip: sheet-name mismatch against an existing workbook; inspect exact node outcomes | #349; #1044; issue pending (3). [tests/unit/fdas/unit/test_financial.py:L335-L340] [tests/unit/fdas/validation/test_against_original.py:L248-L260] [tests/unit/fdas/validation/test_v30_determinism.py:L34-L41] |
| Fixed OPEX and facilities CAPEX remain zero; million-USD capital totals enter USD-labelled rows without conversion | H3 FAIL; no end-to-end dimensional/completeness detection check exists | Issue pending (1). [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L489-L514] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L562-L571] |
| Duplicate oil-only month keys overwrite earlier rows through `to_dict`; country normalizer does not aggregate entities | Review single-entity, unique-month input invariant; gas-enabled duplicate detection exists in I2; oil-only loss detection absent | Issue pending (1). [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/contract.py:L116-L127] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L516-L522] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/gas_revenue.py:L20-L22] |
| No drilling timeline yields zero capital; a warning is emitted, not an inferred duration | `test_honesty_guard_warns_on_empty_drilling_timeline`: warning count ≥1, drilling capital 0 USD | #783 is the open source-gap tracking issue; #1075 is closed historical context for the removed calendar-duration estimator. [tests/unit/fdas/adapters/test_conformance.py:L102-L120] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/__init__.py:L6-L20] |
| Public BSEE adapter emits `MONTHLY_*_VOLUME`, but generator reads `MONTHLY_OIL_BBL` | No direct adapter→generator detection check exists; separate schema tests preserve incompatible outputs | Issue 784 (#784). [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/bsee_adapter.py:L301-L310] [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L517-L520] [tests/unit/fdas/test_bsee_adapter.py:L179-L185] |
| Aggregate annual metrics invoke monthly MIRR regardless of `period` | H4 FAIL; `test_annual_period` only checks period metadata and nonempty NPV | Issue pending (2). [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L378-L386] [tests/unit/fdas/test_financial.py:L258-L262] |
| Single-sign MIRR becomes NaN; aggregate metrics retain errors/None; workflow JSON converts nonfinite floats to null | `test_all_positive_returns_nan`, `test_with_bad_cashflows`; consumers must check per-metric state | Issue 832 (#832), economic-function consolidation/parity context. [tests/unit/fdas/test_financial.py:L46-L56] [tests/unit/fdas/test_financial.py:L264-L268] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fdas.py:L172-L181] |
| Fiscal currency, price marker and discount metadata mutation leaves the tested royalty output unchanged | `test_declarative_fields_are_not_consumed`: 0 royalty differences after metadata mutation | Issue 736 (#736); no after-tax qualification. [tests/unit/fdas/fiscal/test_cashflow_fiscal.py:L59-L73] |
| Optional production columns are accepted at construction but cumulative/summary paths later require water or gas columns | No missing-optional-column end-to-end detection check exists | Issue pending (1). [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L52-L56] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L151-L158] [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/production.py:L185-L195] |
| Excel summary labels NPV as a fixed discount and million-USD value without rescaling input | No rate/currency label-consistency detection check exists; current report tests exercise formatting and initialization only | Issue pending (1). [packages/worldenergydata-fdas/src/worldenergydata/fdas/reports/excel_generator.py:L122-L140] [tests/unit/fdas/reports/test_excel_generator.py:L27-L72] |
| Runtime qualification can fail the existing 50.0 ms assertion without a calculation change | Existing `tests/unit/fdas/unit/test_financial.py::TestPerformance::test_all_metrics_performance`; BASE FAIL, AFTER PASS; no cause established | Issue pending (5). [tests/unit/fdas/unit/test_financial.py:L363-L375] |
| Corrected deck royalty agrees with its source note; the live deckless default still uses rounded deep-water rates | I6 PASS for all 15 source-note royalty cases; R2 checks the resulting royalty and net-cashflow differences rather than preserving the old discrepancy | Legacy-default correction or versioning: #1625; legal-source qualification: #736; section-9 row (h). [tests/unit/fdas/fiscal/test_source_rates.py:L26-L54] [tests/unit/fdas/fiscal/test_deck_parity.py:L46-L82] |
| Acronym expansion differs between the root docstring and member metadata | No documentation consistency detection check exists | Issue pending (6); compare the two descriptions without adopting either expansion. [src/worldenergydata/__init__.py:L16] [packages/worldenergydata-fdas/pyproject.toml:L8] |

Dates for the source observations above: 2026-10-15; issue event dates remain those of the linked records. These are current code observations, not an assertion that every backlog item is a past incident.

### Complete source-line inventory

| Key | Potential symptom / qualification gap |
| --- | --- |
| H | Error propagation requires qualification. |
| S | Skipped-input completeness requires qualification. |
| E | Empty output may mask missing input. |
| D | Default may mask missing input. |
| N | Numeric text format requires qualification. |
| U | Unit/period agreement requires qualification. |
| C | Empty persisted output requires qualification. |

Every source row below references these symptom keys; multiple keys retain all
applicable qualifications at that line. Absence of a site-specific detection
check in this inventory is an evidence gap, not proof that no test could cover
that source line. Here means no assigned site-specific check in this
inventory; the existence of other repository tests has not been evaluated.

| Source at pin | Symptom keys | Detection / disposition |
| --- | --- | --- |
| `1c70f01bc7266e08d432640eca8e88eaabbd5032:11` | U | no detection check exists here; issue pending (1) |
| `1c70f01bc7266e08d432640eca8e88eaabbd5032:52` | U | no detection check exists here; issue pending (1) |
| `1c70f01bc7266e08d432640eca8e88eaabbd5032:57` | U | no detection check exists here; issue pending (1) |
| `1c70f01bc7266e08d432640eca8e88eaabbd5032:58` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:37` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:88` | H | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:151` | N | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:173` | C | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:174` | H | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:182` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:214` | H | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:257` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:259` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:265` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:266` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:267` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:268` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:269` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:270` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:289` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:290` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:295` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:300` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:305` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:306` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:307` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:312` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:314` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:315` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:316` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:352` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:353` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:354` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:356` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:434` | C | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:438` | U | no detection check exists here; issue pending (1) |
| `19d6a15f31164443e3b3b86701c739013b0e7bd3:444` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:11` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:12` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:14` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:15` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:16` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:17` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:35` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:36` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:37` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:38` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:39` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:42` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:44` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:46` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:47` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:48` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:52` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:53` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:54` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:66` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:68` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:69` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:70` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:78` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:82` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:89` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:90` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:109` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:110` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:111` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:112` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:113` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:114` | U | no detection check exists here; issue pending (1) |
| `4520ecf55d228b06bd55c08ea6aa777c25b96265:118` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:36` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:48` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:49` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:65` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:89` | H | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:97` | H | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:103` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:104` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:106` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:108` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:109` | U | no detection check exists here; issue pending (1) |
| `815ece2df3efaf7235592a4f01db9f0fca67fb59:137` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:5` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:17` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:18` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:19` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:20` | D,U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:38` | E | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:42` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:44` | H | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:67` | E | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:75` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:89` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:93` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:94` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:95` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:111` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:116` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:117` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:119` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:120` | U | no detection check exists here; issue pending (1) |
| `c5870238742fb3ac960c63bb6fcf93ffb672cb33:124` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:8` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:38` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:51` | E | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:53` | N | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:54` | H | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:55` | E | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:58` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:59` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:61` | N | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:75` | E | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:79` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:81` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:82` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:87` | U | no detection check exists here; issue pending (1) |
| `627930c3ed5bd7edfcfff4aa4fb3c3d01399fe0a:118` | E | no detection check exists here; issue pending (1) |
| `e242ed9180335813e7856555b39b67de647aab6e:1` | U | no detection check exists here; issue pending (1) |
| `26ee2b0eca57e5da3126af4839555f217bd18050:14` | U | no detection check exists here; issue pending (1) |
| `26ee2b0eca57e5da3126af4839555f217bd18050:15` | U | no detection check exists here; issue pending (1) |
| `26ee2b0eca57e5da3126af4839555f217bd18050:20` | U | no detection check exists here; issue pending (1) |
| `26ee2b0eca57e5da3126af4839555f217bd18050:21` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:2` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:4` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:29` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:47` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:49` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:52` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:53` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:54` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:55` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:56` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:57` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:58` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:59` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:60` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:61` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:64` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:65` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:66` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:67` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:68` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:69` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:70` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:71` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:72` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:73` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:76` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:77` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:78` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:85` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:87` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:89` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:90` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:91` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:92` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:93` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:94` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:97` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:98` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:102` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:105` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:108` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:109` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:112` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:113` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:114` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:117` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:121` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:127` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:128` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:130` | D | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:135` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:138` | D | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:144` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:175` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:181` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:183` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:186` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:197` | E | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:199` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:200` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:204` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:206` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:207` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:208` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:210` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:211` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:212` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:214` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:219` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:222` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:225` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:226` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:229` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:239` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:240` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:245` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:251` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:252` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:255` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:265` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:266` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:272` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:273` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:274` | D | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:279` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:282` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:283` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:284` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:285` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:290` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:302` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:303` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:308` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:309` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:311` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:323` | N | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:332` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:350` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:351` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:353` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:354` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:356` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:359` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:363` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:364` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:368` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:369` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:371` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:376` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:377` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:379` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:382` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:383` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:384` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:387` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:388` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:389` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:392` | E,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:394` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:398` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:405` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:406` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:407` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:408` | H | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:409` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:410` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:411` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:412` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:413` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:415` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:416` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:418` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:419` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:428` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:429` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:431` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:439` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:441` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:442` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:447` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:450` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:455` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:456` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:465` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:467` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:468` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:471` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:483` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:485` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:486` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:488` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:491` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:493` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:500` | D | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:505` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:506` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:512` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:513` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:519` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:520` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:523` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:529` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:530` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:531` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:535` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:536` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:542` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:543` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:544` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:550` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:551` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:552` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:555` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:561` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:562` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:563` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:566` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:568` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:569` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:570` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:571` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:574` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:575` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:579` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:581` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:588` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:590` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:593` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:597` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:598` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:599` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:601` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:605` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:609` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:622` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:631` | E,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:632` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:639` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:640` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:644` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:645` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:650` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:656` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:667` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:670` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:671` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:673` | H | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:675` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:676` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:678` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:679` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:681` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:684` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:687` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:688` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:694` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:695` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:696` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:697` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:698` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:699` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:700` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:701` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:702` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:703` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:704` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:707` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:709` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:710` | D,U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:712` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:714` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:716` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:718` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:725` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:732` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:735` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:741` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:744` | U | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:755` | E | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:756` | E | no detection check exists here; issue pending (1) |
| `42b6d2ee42185b1e8ba3e257c48e82781642f0fe:759` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:1` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:10` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:13` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:15` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:16` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:17` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:19` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:20` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:21` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:22` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:23` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:24` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:25` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:26` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:27` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:29` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:30` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:31` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:32` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:33` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:36` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:37` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:38` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:42` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:48` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:49` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:52` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:53` | H | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:55` | U | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:65` | N | no detection check exists here; issue pending (1) |
| `504b436e2c8a330adbcfe508f7b65dbe9d4e0b28:66` | H | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:20` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:57` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:67` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:68` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:69` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:76` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:87` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:104` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:112` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:113` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:118` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:127` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:150` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:152` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:157` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:164` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:175` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:183` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:184` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:189` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:193` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:196` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:206` | D | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:208` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:220` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:221` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:227` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:228` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:237` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:283` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:296` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:303` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:312` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:314` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:317` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:322` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:326` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:340` | U | no detection check exists here; issue pending (1) |
| `54eca542cf13a184d2cd4010a2200688bde8f195:343` | U | no detection check exists here; issue pending (1) |
| `adb0425355a99155012b837ecf1773a7d16a49a9:86` | H | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:32` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:37` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:38` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:39` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:40` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:92` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:109` | N | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:155` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:158` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:219` | H | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:238` | D | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:276` | N | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:290` | N | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:311` | E | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:315` | N | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:356` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:357` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:369` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:388` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:409` | H | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:412` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:414` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:417` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:421` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:427` | U | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:430` | N | no detection check exists here; issue pending (1) |
| `6ea4685f92699e07daf4e5fc0ec4a9c92e1b2fc2:464` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:29` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:30` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:40` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:41` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:42` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:45` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:53` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:54` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:59` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:60` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:66` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:68` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:71` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:72` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:89` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:90` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:91` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:95` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:102` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:111` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:112` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:114` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:115` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:117` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:121` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:128` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:129` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:132` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:139` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:146` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:148` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:151` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:152` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:153` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:154` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:155` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:158` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:165` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:176` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:177` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:191` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:195` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:199` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:206` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:209` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:216` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:225` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:226` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:227` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:229` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:231` | N,U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:233` | H | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:238` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:245` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:248` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:252` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:253` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:263` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:265` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:266` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:267` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:269` | N,U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:271` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:292` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:298` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:299` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:300` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:301` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:302` | D | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:318` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:319` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:320` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:321` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:322` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:324` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:327` | N | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:334` | D,U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:341` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:342` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:351` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:355` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:364` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:366` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:368` | H | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:375` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:376` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:377` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:378` | H | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:379` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:380` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:387` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:388` | H | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:390` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:397` | U | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:398` | H | no detection check exists here; issue pending (1) |
| `d9f225fc11d721019a52adf48e28b3d0021904a3:400` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:7` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:8` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:11` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:18` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:20` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:29` | U | no detection check exists here; issue pending (1) |
| `6247f4f2347e73b7576e63f6e629bfb5546b7f3f:36` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:1` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:18` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:21` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:54` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:59` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:60` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:62` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:65` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:68` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:71` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:73` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:74` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:75` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:77` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:78` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:105` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:109` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:125` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:128` | U | no detection check exists here; issue pending (1) |
| `224e5ef521cd84ff2f681612309c06f9e80a2b88:130` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:4` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:9` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:28` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:42` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:60` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:64` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:71` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:75` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:79` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:81` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:83` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:90` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:93` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:94` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:95` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:96` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:97` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:98` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:101` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:103` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:106` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:113` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:128` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:136` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:153` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:156` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:157` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:158` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:160` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:163` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:164` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:165` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:168` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:209` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:210` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:211` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:212` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:215` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:222` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:225` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:234` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:236` | D,U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:241` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:245` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:253` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:256` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:259` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:265` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:273` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:282` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:298` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:303` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:309` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:310` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:311` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:314` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:320` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:321` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:324` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:325` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:326` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:328` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:331` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:337` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:346` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:349` | U | no detection check exists here; issue pending (1) |
| `1f5321f4b982c4cc2b58a3c4aae17b6dad69609c:351` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:23` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:24` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:25` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:39` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:41` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:42` | D,N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:49` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:52` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:61` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:65` | C | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:73` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:74` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:75` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:77` | C | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:85` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:86` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:87` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:88` | D,N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:90` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:91` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:92` | N,U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:93` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:94` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:101` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:103` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:117` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:118` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:121` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:122` | U | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:127` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:132` | C | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:136` | E | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:137` | N | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:141` | C | no detection check exists here; issue pending (1) |
| `26d48530d7ca5461ac0061323101e0ab58b80b96:180` | E | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:1` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:8` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:15` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:31` | N | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:32` | H | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:58` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:68` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:69` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:71` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:73` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:74` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:75` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:77` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:80` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:81` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:82` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:83` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:87` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:88` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:89` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:91` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:92` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:94` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:95` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:98` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:100` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:104` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:105` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:107` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:108` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:109` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:110` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:111` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:112` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:113` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:114` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:115` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:116` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:120` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:124` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:125` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:128` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:129` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:132` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:133` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:134` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:143` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:144` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:146` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:147` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:153` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:154` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:156` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:157` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:159` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:160` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:161` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:162` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:163` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:164` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:169` | N,U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:170` | N,U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:173` | N | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:176` | N | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:178` | N,U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:180` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:181` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:182` | N,U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:183` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:184` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:185` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:186` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:187` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:188` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:189` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:190` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:194` | U | no detection check exists here; issue pending (1) |
| `fadb425b9b7a83d801eede646c07109a79d50a85:195` | U | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:17` | U | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:102` | N | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:158` | N | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:171` | U | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:200` | U | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:212` | N | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:214` | E | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:228` | N | no detection check exists here; issue pending (1) |
| `5035ab325b9814aba1b927204aa99a77164ac61a:265` | H | no detection check exists here; issue pending (1) |
| `dc84f170fcf817b15f57fca3eaa1c98863aa94f3:6` | U | no detection check exists here; issue pending (1) |
| `dc84f170fcf817b15f57fca3eaa1c98863aa94f3:92` | D | no detection check exists here; issue pending (1) |
| `dc84f170fcf817b15f57fca3eaa1c98863aa94f3:116` | U | no detection check exists here; issue pending (1) |
| `dc84f170fcf817b15f57fca3eaa1c98863aa94f3:134` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:43` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:77` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:97` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:124` | D | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:125` | D,U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:126` | D,U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:127` | D,U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:138` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:149` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:152` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:155` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:165` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:189` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:194` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:237` | D | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:291` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:309` | H | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:324` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:331` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:332` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:333` | U | no detection check exists here; issue pending (1) |
| `aeb1ee120799583bb6cebf6236d1f4a7105cb55b:408` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:20` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:24` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:25` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:26` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:27` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:28` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:29` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:30` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:31` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:32` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:33` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:34` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:35` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:36` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:37` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:38` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:39` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:40` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:41` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:42` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:48` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:49` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:51` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:53` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:54` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:104` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:105` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:106` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:107` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:108` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:143` | S | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:174` | U | no detection check exists here; issue pending (1) |
| `911c7b88ffc4c2d9b7fe6e6fdcd215a9b5e61436:175` | U | no detection check exists here; issue pending (1) |

## 7. Lessons log

Append new entries; do not overwrite earlier entries. Use public evidence IDs rather than execution identifiers.

| Date | Evidence ID | Lesson / pack change | Shared-log entry |
| --- | --- | --- | --- |
| 2026-10-15 | V1, V2, R1, R2 | Separate isolated arithmetic qualification from implementation parity; section 4 records both kinds. [tests/unit/fdas/test_financial.py:L107-L111] [tests/unit/fdas/unit/test_financial.py:L154-L161] [tests/unit/fdas/fiscal/test_deck_parity.py:L48-L69] | Pending, issue pending (3) |
| 2026-10-15 | H3, H4 | Passing isolated metrics does not establish monetary scaling or annual aggregate MIRR; sections 5–6 retain failures. [packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py:L562-L571] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L378-L386] | Pending, issue pending (3) |

## 8. Ownership

Review assignment for this draft: calculations quality manager for the data pipeline; deputy role: to be assigned by the maintainer. Producing roles: module documentation and data analysis. Escalate missing evidence, failed checks, altered tolerance or fiscal-basis changes to the quality manager; cross-family changes require the maintainer's disposition. These are review assignments and requirements, not completed approvals.

UNVERIFIED: U3 — a named deputy and a durable data-family appointment are not established; maintain DRAFT status until an independent provider records clearance; issue pending (3).

## 9. Dependencies

The member declares core, cost, NumPy, numpy-financial, pandas, openpyxl and PyYAML dependencies; the metadata normalizer additionally imports `field_development` from the root distribution at runtime. [packages/worldenergydata-fdas/pyproject.toml:L38-L46] [packages/worldenergydata-fdas/src/worldenergydata/fdas/adapters/field_concept_normalizer.py:L31-L36]

Rig-day calculation is deliberately outside FDAS to avoid a dependency cycle; callers pass drilling timelines into the engine, rather than importing the BSEE implementation from FDAS. [packages/worldenergydata-fdas/src/worldenergydata/fdas/data/__init__.py:L6-L20]

Repository-wide method search includes `scripts/`, not only package source; the following parallel implementations require explicit parity before substituting one for another. [scripts/all_fields_economics.py:L73-L87] [packages/worldenergydata-economics/src/worldenergydata/economics/dcf.py:L137-L181] [packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/financial/cash_flow_calculator.py:L427-L484]

| Other implementation / consumer | Distinction and evidence |
| --- | --- |
| `economics.dcf` | Separate NPV over net component cashflow and separate finance/reinvestment MIRR. [packages/worldenergydata-economics/src/worldenergydata/economics/dcf.py:L137-L244] |
| BSEE financial calculator | NPV accepts a monthly rate directly; separate MIRR function. [packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/financial/cash_flow_calculator.py:L427-L484] |
| Lower-tertiary reproducer | Separate trimmed monthly MIRR implementation; regression context, not an independent standard. [packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary/v30_financial_reproducer.py:L273-L287] |
| `scripts/all_fields_economics.py` | Separate trimmed NPV and annualized MIRR. [scripts/all_fields_economics.py:L73-L87] |
| Report-generation script | Builds annual arrays and uses separate annual NPV/IRR/payback calls, but default MIRR call; interfaces touched by H4. [scripts/gtm/generate_fdas_gtm_report.py:L88-L130] |
| Disclosure analytics | Cost-side loaders and comparability-gated benchmark invoked lazily through FDAS. [packages/worldenergydata-fdas/src/worldenergydata/fdas/api.py:L301-L344] |

Additional repository inventory (a–t); every source range below was read at the code pin. Restricted locators use opaque private-sidecar entries.

| Item / relationship | Distinction and evidence |
| --- | --- |
| (a) Legacy original | Historical monthly MIRR and capital/operating-cost comparison source, held privately. The source lines cannot be verified from the public tree; H3 remains subject to its recorded evidence limits. |
| (b) Legacy archived NPV | Separate archived calculator class. [_archive/bsee/analysis/legacy/api12_economics.py:L127-L140] |
| (c) Parallel lower-tertiary NPV | Own monthly discounting; outputs million USD. [packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary/npv.py:L165-L206] |
| (d) Parallel Norway NPV | Own annual discount sum and tax path. [packages/worldenergydata-sodir/src/worldenergydata/sodir/npv_norway.py:L129-L140] [packages/worldenergydata-sodir/src/worldenergydata/sodir/npv_norway.py:L335-L345] [packages/worldenergydata-sodir/src/worldenergydata/sodir/npv_norway.py:L550-L557] |
| (e) Parallel drilling economics | Cost-only batch versus standalone totals, labelled NPV; the body sums costs at time zero and does not use the supplied discount rate. [packages/worldenergydata-drilling/src/worldenergydata/drilling/batch_economics/economics.py:L142-L194] |
| (f) Parallel parametric NPV | Recovers discount exponents and re-discounts a timeline. [scripts/lower_tertiary/run_parametric_economics.py:L85-L104] |
| (g) Parallel restricted script | 1 discovery file with an identifying name; own `excel_mirr` and `npv_trimmed`, private sidecar R7-02:L96-L118 at the code pin; public codenaming pending, issue pending (3). |
| (h) Parallel cross-basin fiscal table | Separate royalty/tax stack (#832); its Gulf deep-water royalty agrees with the corrected revision-2 deck. The live legacy defaults still differ; #1625 tracks correction or versioning, and I6 establishes source-note consistency only. [packages/worldenergydata-production/src/worldenergydata/production/unified/cross_basin.py:L16-L46] [packages/worldenergydata-fdas/src/worldenergydata/fdas/fiscal/decks/us_gom.yml:L16-L39] |
| (i) Parallel country fiscal methods | Separate UK, Brazil, West Africa and US formulae; no equivalence or legal qualification asserted. [packages/worldenergydata-ukcs/src/worldenergydata/ukcs/analysis/field_economics.py:L34-L96] [packages/worldenergydata-brazil_anp/src/worldenergydata/brazil_anp/analysis/field_economics.py:L73-L162] [packages/worldenergydata-west_africa/src/worldenergydata/west_africa/analysis/field_economics.py:L126-L218] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L56-L217] |
| (j) Parallel decline methods and helper | Production, UK, Brazil, Norway and US have separate decline fitting/formulae; BSEE `DeclineAnalysis.fit_all_models` delegates to the listed Norway forecaster, so it is a helper. [packages/worldenergydata-production/src/worldenergydata/production/forecast/decline.py:L60-L79] [packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/forecasting/decline_analysis.py:L72-L140] [packages/worldenergydata-ukcs/src/worldenergydata/ukcs/production/decline_curves.py:L129-L195] [packages/worldenergydata-brazil_anp/src/worldenergydata/brazil_anp/production/decline_curves.py:L100-L166] [packages/worldenergydata-sodir/src/worldenergydata/sodir/forecasting.py:L112-L235] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L43-L60] |
| (k) Parallel production aggregation | Own cumulative sums and percent water cut; module water cut is a fraction. [scripts/fdas/run_fdas_production_retrieval.py:L163-L201] |
| (l) Consumer: CLI | Calls NPV, MIRR, IRR, aggregate metrics and cashflow engine. [src/worldenergydata/cli/commands/fdas.py:L101-L107] [src/worldenergydata/cli/commands/fdas.py:L187-L191] [src/worldenergydata/cli/commands/fdas.py:L267-L271] [src/worldenergydata/cli/commands/fdas.py:L341-L345] [src/worldenergydata/cli/commands/fdas.py:L480-L488] |
| (m) Consumer: engine router | Instantiates the FDAS router. [src/worldenergydata/engine.py:L149-L153] |
| (n) Consumers: six country reference chains | Australia, Brazil, Canada, Norway, Spain and UK adapters feed the common engine; first stack in #832. [packages/worldenergydata-australia/src/worldenergydata/australia/reference_chain.py:L10-L29] [packages/worldenergydata-brazil_anp/src/worldenergydata/brazil_anp/reference_chain.py:L10-L29] [packages/worldenergydata-canada/src/worldenergydata/canada/reference_chain.py:L10-L29] [packages/worldenergydata-sodir/src/worldenergydata/sodir/reference_chain.py:L16-L27] [packages/worldenergydata-spain/src/worldenergydata/spain/reference_chain.py:L10-L29] [packages/worldenergydata-ukcs/src/worldenergydata/ukcs/reference_chain.py:L16-L27] |
| (o) Consumer: BSEE production economics | Imports shared assumptions and NPV. [packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/production_api12.py:L18-L22] |
| (p) Consumers: lower-tertiary portfolio | Uses economics and disclosure APIs. [packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary/portfolio_economics.py:L31-L38] [packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary/portfolio_analytics.py:L40-L48] |
| (q) Consumers: field-development integration/costs | Depth classification, assumptions and coarse economics. [src/worldenergydata/field_development/integrations.py:L110-L157] [src/worldenergydata/field_development/cost_estimator.py:L209-L218] |
| (r) Consumer: unified benchmark | Uses FDAS depth classification. [packages/worldenergydata-production/src/worldenergydata/production/unified/benchmark_report.py:L150-L160] |
| (s) Consumers: notebooks and workflows | Shared API examples, legacy import example and annual CSV workflow configuration; reading inventory below. [notebooks/quickstart_fdas.py:L12-L33] [notebooks/lease_npv_walkthrough.py:L37-L45] [examples/fdas_complete_workflow.py:L29-L45] [examples/workflows/fdas-field-npv/input.yml:L14-L22] |
| (t) Consumer guidance: economics skill | Documents financial metrics, cashflows, forecasting and reporting; guidance rather than an implementation. [.claude/skills/fdas-economics/SKILL.md:L3-L20] |

Map inventory: `digitalmodel` implementation map `docs/registry/implementation-map.yaml` at `b5acbe5f61ed4c755c1f7ea4fafa4611bd14e407`, data revision `947fa50ff9a9e210de7e8f90e01b37add85c5954`, contains 13 families and 0 implementation rows in the header package. The in-package inventory is empty; counted-family grep is NOT_APPLICABLE because there is no mapped family with a row in this package. No path signal or case-sensitive Python `re` search is applied without a counted family. The broader repository inventory above remains useful even though it does not alter that result.

Map follow-up: add the section-3 families NPV/trimmed NPV, MIRR, IRR/payback, cashflow/royalty, production forecasting and fiscal-provenance validation with in-package rows before counting them. Inventory outside the package is a map gap; #832 and #1088 track economic-surface consolidation.

Consolidation/parity follow-up: #832 and #1088 (single NPV surface). No solver binary or solver-program interface is required by the cited economic primitives. [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L84-L115] [packages/worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py:L149-L166]

UNVERIFIED: U4 — inventory rows and version compatibility for every upstream/downstream consumer are not exhaustively qualified; issue pending (3).

## 10. Coverage and open items

### Reading inventory

Source coverage: all 20 Python files under the module, its two READMEs, package metadata and all three fiscal YAML decks. Test source coverage: 21 test files under `tests/unit/fdas`, the integration copy under `tests/modules/fdas`, and CLI tests; 393 unit nodes were collected, plus 9 integration-copy nodes, 37 CLI nodes and 8 contract nodes; exact outcomes are recorded below.

READ module documentation: `docs/modules/fdas/USER-GUIDE.md`, `VALIDATION-REPORT.md`, `DEPLOYMENT-CHECKLIST.md`, `country-adapter-checklist.md`; also `docs/domains/field-development/gas-revenue.md`. [docs/modules/fdas/USER-GUIDE.md:L1-L12] [docs/modules/fdas/VALIDATION-REPORT.md:L1-L20] [docs/modules/fdas/DEPLOYMENT-CHECKLIST.md:L1-L14] [docs/modules/fdas/country-adapter-checklist.md:L1-L18] [docs/domains/field-development/gas-revenue.md:L1-L20]

READ additional usage guidance and examples (source ranges, not executed workflows): [notebooks/quickstart_fdas.py:L12-L33] [notebooks/lease_npv_walkthrough.py:L37-L45] [examples/fdas_complete_workflow.py:L29-L45] [examples/workflows/fdas-field-npv/input.yml:L14-L22] [.claude/skills/fdas-economics/SKILL.md:L3-L20] The skill describes a historical configuration surface; the complete-workflow example retains legacy import paths, so neither establishes current API compatibility.

Markdown documentation mentioning FDAS was indexed across `docs/`; broader historical/planning/cross-module review is deferred under the bounded main-path scope, with no claim of exhaustive historical-document reading. The public inventory below uses source references and neutral folder groups; restricted names are not reproduced. Issue pending (3).

| Indexed documentation | Coverage |
| --- | --- |
| [docs/CLI.md:L295-L297] | INDEXED; broader review deferred, issue pending (3) |
| [docs/COMMANDS.md:L5-L7] | INDEXED; broader review deferred, issue pending (3) |
| [docs/MIGRATION_GUIDE.md:L58-L60] | INDEXED; broader review deferred, issue pending (3) |
| [docs/adr/0001-domain-package-split.md:L40-L42] | INDEXED; broader review deferred, issue pending (3) |
| [docs/data-sources/bsee/analysis/rig_days/day_basis_comparison.md:L19-L21] | INDEXED; broader review deferred, issue pending (3) |
| [docs/data-sources/bsee/analysis/well-identifier-grain.md:L31-L33] | INDEXED; broader review deferred, issue pending (3) |
| [docs/data-sources/bsee/data/WELL_ACTIVITY_CD/publication_status.md:L12-L14] | INDEXED; broader review deferred, issue pending (3) |
| [docs/domains/field-development/gas-revenue.md:L3-L5] | READ |
| [docs/guides/QUICK_START.md:L30-L32] | INDEXED; broader review deferred, issue pending (3) |
| [docs/guides/user_prompt.md:L28-L30] | INDEXED; broader review deferred, issue pending (3) |
| Historical quick-start source | Held privately; source-line verification is unavailable in the public tree; issue pending (3) |
| Historical production-retrieval source | Held privately; source-line verification is unavailable in the public tree; issue pending (3) |
| [docs/modules/bsee/analysis/production/lt_v30_v50_code_reconciliation.md:L110-L112] | INDEXED; broader review deferred, issue pending (3) |
| [docs/modules/cost/REFRESH_PROCEDURE.md:L8-L10] | INDEXED; broader review deferred, issue pending (3) |
| [docs/modules/fdas/DEPLOYMENT-CHECKLIST.md:L1-L3] | READ |
| [docs/modules/fdas/USER-GUIDE.md:L1-L3] | READ |
| [docs/modules/fdas/VALIDATION-REPORT.md:L1-L3] | READ |
| [docs/modules/fdas/country-adapter-checklist.md:L1-L3] | READ |
| [docs/plans/2026-04-21-issue-334-annual-operator-disclosures-dataset.md:L19-L21] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-04-22-issue-335-disclosure-to-costdatapoint-linkage-model.md:L69-L71] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-04-22-issue-338-annual-disclosure-analytics-views-and-consumer-integration.md:L16-L18] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-04-27-issue-354-reconcile-capability-indexes.md:L14-L16] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-04-27-issue-355-align-cli-docs-examples.md:L14-L16] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-03-issue-375-per-field-economics-10-lt-fields.md:L15-L17] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-03-issue-376-cross-field-analytics-lt.md:L17-L19] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-143-bsee-field-econ-calibrated.md:L5-L7] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-316-mypy-incremental.md:L27-L29] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-339-legacy-npv-test-resolution.md:L15-L17] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-349-capability-inventory-audit.md:L17-L19] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-352-cli-smoke-verification.md:L21-L23] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-361-calc-citation-contract.md:L14-L16] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-04-issue-367-api12-npv-migration.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-05-08-issue-394-repo-structure-normalization.md:L83-L85] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-03-issue-714-fdas-source-agnostic.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-03-issue-732-texas-rrc-underpressured-screen.md:L43-L45] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-03-issue-740-oklahoma-occ-pressure-observations.md:L38-L40] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-03-issue-745-colorado-ecmc-wellhead-pressure-observations.md:L41-L43] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-715-adapter-contract.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-716-norway-sodir-reference-chain.md:L14-L16] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-717-ukcs-nsta-reference-chain.md:L53-L55] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-718-brazil-anp-reference-chain.md:L47-L49] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-749-colorado-ecmc-pressure-source-discovery.md:L45-L47] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-04-issue-751-colorado-ecmc-form5a-ingest.md:L46-L48] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-05-issue-810-spain-cores-field-development-report.md:L144-L146] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-06-issue-807-spain-cores-crude-density-api-table.md:L149-L151] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-16-issue-1038-cost-map-program.md:L16-L18] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-16-issue-1044-fdas-workbook-reconciliation.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/2026-07-18-issue-1039-manifest-lineage-hotfix.md:L46-L48] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/README.md:L107-L109] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/execution-packs/2026-04-22-approved-cost-wave/future-issues-and-exit-handoff.md:L15-L17] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/execution-packs/2026-04-22-approved-cost-wave/master-plan.md:L9-L11] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/execution-packs/2026-04-22-approved-cost-wave/stream-335.md:L23-L25] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/execution-packs/2026-04-22-approved-cost-wave/stream-337.md:L27-L29] | INDEXED; broader review deferred, issue pending (3) |
| [docs/plans/execution-packs/2026-04-22-approved-cost-wave/stream-338.md:L5-L7] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.md:L13-L15] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/2026-04-26-worldenergydata-cli-example-smoke-matrix.md:L12-L14] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.issue-comment.md:L19-L21] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.md:L66-L68] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/2026-04-26-worldenergydata-overnight-capability-batch.md:L67-L69] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/cli-smoke-report-2026-05-11.md:L18-L20] | INDEXED; broader review deferred, issue pending (3) |
| [docs/reports/data-freshness-scorecard-2026-06-08.md:L10-L12] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/bsee-fdas-integration-summary.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/docs/research/FDAS-INTEGRATION-STATUS.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/docs/research/fdas-documentation-review-summary.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/docs/research/fdas-integration-index.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/fdas-code-comparison.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/fdas-executive-summary.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/fdas-implementation-plan.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| [docs/research/fdas-quick-reference.md:L1-L3] | INDEXED; broader review deferred, issue pending (3) |
| 1 discovery file with an identifying name; locator in private sidecar R7-01 at the code pin; public codenaming pending | INDEXED; public naming boundary, issue pending (3) |

### Original offline execution record

Environment observation: CPython 3.11.15; code revision as pinned in the header. BASE and AFTER use the ordinary source-resolving `uv run python -m pytest` form, `-q -rA -p no:cacheprovider`, isolated `--basetemp`, scratch JUnit and coverage-database destinations, and `--allow-existing-tree-changes` to preserve the new documentation; default pytest addopts remain active; generated coverage reports and package metadata are removed by explicit file paths after each run.

Selection: `tests/unit/fdas`, `tests/modules/fdas/integration/test_end_to_end.py`, `tests/integration/cli/test_fdas_cli.py`, `tests/contracts`. Existing repository ignore rules remain unchanged; report discovered but unexecuted nodes explicitly.

| Execution | Collected (nodes) | Passed (nodes) | Failed (nodes) | Errors (nodes) | Skipped (nodes) | Qualification status | Revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| BASE | 447 | 444 | 1 | 0 | 2 | SKIPPED: 2 baseline-comparison nodes; reasons below | `e73bda871798429eeb6dda0d16ed5520548d6cad` |
| AFTER | 447 | 445 | 0 | 0 | 2 | SKIPPED: same 2 baseline-comparison nodes | Same code pin, documentation only |

Baseline failure: `tests/unit/fdas/unit/test_financial.py::TestPerformance::test_all_metrics_performance`, 65.3 ms against `<50.0 ms`; the unchanged assertion is at the pin, issue pending (5). This is an observed failure, not evidence of its cause. [tests/unit/fdas/unit/test_financial.py:L363-L375]

SKIPPED regression qualification: `tests/unit/fdas/unit/test_financial.py::TestRegressionAgainstFDAS::test_against_golden_baseline` has the unconditional reason `Requires golden baseline file`, but its body is a placeholder (`pass`) and `config/analysis/lower_tertiary/golden_baseline_v30.yml` exists at the pin; `tests/unit/fdas/validation/test_against_original.py::TestFinancialOutputComparison::test_compare_with_golden_baseline` skipped because worksheet `Project Summary` was not found in the existing workbook. The implementation reads `Project Summary`, while the captured-output test reads `Project_Summary`; the skip therefore does not establish missing data. [tests/unit/fdas/unit/test_financial.py:L335-L340] [tests/unit/fdas/validation/test_against_original.py:L248-L260] [tests/unit/fdas/validation/test_v30_determinism.py:L34-L41]

Both native outcomes are SKIPPED; NOT_RUN count is 0 because neither requires a licence or solver binary. All four original section-4 nodes passed at BASE and AFTER. The node sets match; the only outcome change is the baseline runtime failure passing AFTER, with no new failure or error. No performance cause is established by this difference. No licence-dependent node was identified in this selection.

### Correction execution record

Only this Markdown file differs from the starting commit `7b591cf2d4278ef304abb31b55fd523da6231730`; calculation code and test assertions still match the header code pin. The starting main reference was `285d65c40896b17ccf44568e59f5b789d59c943e`, with merge base `e73bda871798429eeb6dda0d16ed5520548d6cad`. No main integration was performed.

The local command used `uv run --no-project --with pytest` with declared dependency packages supplied by `--with`, followed by `python -m pytest tests/unit/fdas tests/modules/fdas/integration/test_end_to_end.py tests/integration/cli/test_fdas_cli.py tests/contracts -q -rA -p no:cacheprovider`, isolated `--basetemp`, scratch JUnit, performance and coverage destinations, and `--allow-existing-tree-changes`. Default pytest assertions, ignores and coverage remain active. Environment: CPython 3.12.3; one test process, numerical-library threads limited to one. Initial collection attempts exposed missing dependencies before execution; none is reported as a pass.

| Execution | Collected | Passed | Failed | Errors | SKIPPED | NOT_RUN |
| --- | --- | --- | --- | --- | --- | --- |
| Starting tree, before documentation edits | 447 | 442 | 3 | 0 | 2 | 0 |
| Corrected documentation, completed dependency environment | 447 | 445 | 0 | 0 | 2 | 0 |

The three starting failures were `test_engine_importable`, `test_FileManagement_importable` and `test_WorkingWithYAML_importable` in `tests/contracts/test_assetutilities_engine_contract.py`, each blocked by the missing `webcolors` import in the dependency. Supplying that declared dependency and its import dependencies made all three pass; no contract or dependency source was changed. The two native skips retain the reasons in the original record above. The 50.0 ms timing node passed in both local executions; no performance explanation is inferred.

V1, V2, V3, R1 and R2 passed in both historical full executions. Separate strict hand probes passed: V3 absolute residual ≤0.01 USD against 243.426 USD; V4 absolute residual ≤1e-9 USD against 0 USD. Synthetic cashflow CSV bytes, SHA-256 digests, periods, rates, counts and unrounded probe results were retained with the execution evidence. At the historical header pin, I6 inspection confirmed one matching key and three keys differing by 0.0005 (fraction), 0.3% relative; the royalty correction supersedes that I6 disposition as recorded above. E3 remains a proposed qualification requirement; no output appendix or module-wide qualification is claimed.

Private sidecar entries R7-01 (one indexed document) and R7-02 (one parallel script) retain restricted locators at the code pin. Public text contains opaque entry IDs only; durable private retention and public codenaming remain under issue pending (3).

### Open register

| Item | Required evidence / disposition | Responsible role | Tracking |
| --- | --- | --- | --- |
| U1 — README claim, unverified | Re-derive historical assurance, coverage and speed claims; no broad maturity assertion from this run | Maintainer | Issue 349 (#349) |
| U2 — fiscal source correctness, unverified | Open authoritative current sources and qualify effective dates before economic application; no legal rates asserted here | Maintainer | Issue 736 (#736) |
| U3 — reviewer/deputy appointment | Assign deputy and record independent clearance, pack index and shared-log entries | Maintainer | issue pending (3) |
| U4 — broader dependency inventory | Complete cross-module inventory/compatibility and historical documentation review beyond the cited main path | Maintainer | issue pending (3); issue 832 (#832) |
| Generator data integrity, completeness, unit labels and fallbacks | H3 and section-6 detection gaps; no module code changed | Maintainer | issue pending (1) |
| Annual aggregate MIRR | H4 and annual callers require a period-correct independent expectation | Maintainer | issue pending (2) |
| Legacy BSEE schema | Add adapter→generator interoperability detection before treating legacy adapter output as ready | Maintainer | Issue 784 (#784) |
| Drilling source availability | Missing source remains explicit; no duration is fabricated | Maintainer | #783 open; #1075 closed (historical context) |
| Historical fixtures and regression qualification | Resolve missing inputs and placeholder/nonempty-only checks; golden outputs remain regressions | Maintainer | Issue 1044 (#1044); issue pending (3) |
| Baseline runtime assertion | Record the existing 50.0 ms criterion and failed node without changing its threshold | Maintainer | issue pending (5). [tests/unit/fdas/unit/test_financial.py:L363-L375] |
| Acronym documentation consistency | Reconcile root docstring and member metadata; no issue filed in this change | Maintainer | issue pending (6) |
| Wheel exclusion | Existing member `**/*.md` glob matches nested Markdown; exclusion cannot be asserted without an archive check or packaging change, neither included here | Maintainer | issue pending (4). [packages/worldenergydata-fdas/pyproject.toml:L67-L72] |

Additional acceptance: section 9 records the map revision, empty in-package inventory and the reason the counted-family search is NOT_APPLICABLE. Registry update: not applicable to the inspected tree; no `docs/registry/module-routing.yaml` exists, so no replacement registry is introduced. Quality clearance and final issue-number substitution remain pending.
