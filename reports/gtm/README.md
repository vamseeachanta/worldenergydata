# GTM report index

This directory also contains the [decommissioning market outlook](decommissioning-market-outlook-2026-07-05.html),
[seasonal intervention risk windows](seasonal-intervention-risk-windows-2026-07-05.html),
[field-development economics](2026-05-04-fdas-field-development-economics.html),
[production decline forecast](2026-05-04-gtm-production-decline-forecast.html),
and [Lower Tertiary portfolio economics](2026-06-17-lower-tertiary-portfolio-economics.html).
Each artifact documents its own inputs and qualification limits.

## Operator cost benchmarking analysis

[Open the report](operator_cost_benchmarking.html). The companion
[facts JSON](operator_cost_benchmarking_facts.json) retains computational
precision, source metadata and descriptive cohort statistics. The
[percent-format notebook](../../notebooks/gtm/operator_cost_benchmarking.py)
shows the inputs, method and a worked answer. Both outputs run offline.

### Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| Initial | 2026-10-20 | Cited historical disclosures and descriptive cohorts expose the FDAS analytics surface. |
| Interface | 2026-11-12 | Registered offline YAML invocation and portable issue references; source data unchanged. |
| Cohort basis | 2026-11-12 | Excluded supplemental derived calibration rows from cohort statistics and outliers because their amounts are generated from parent project costs. |
| Presentation | 2026-11-13 | Added tabular notebook views and pending qualification badges; source data unchanged. |
| Project costs | 2026-12-14 | Reconciled project budgets at sanction and recalculated cohort statistics and outliers. |
| Record disclosure | 2026-12-14 | Listed every corrected source row, the resulting report changes and the default training-set size. |

Table 1. Documentation revision history.

### Inputs and qualification

The annual seed covers Chevron, Shell and BP for fiscal years 2020–2023.
Every value is transcribed from the linked annual-report table, with publisher,
filing edition, PDF page, retrieval date, fiscal definition and PDF SHA-256.
The sources were retrieved on 2026-10-20. The seed is labelled
**Illustrative seed — not yet ingested**; it does not represent current coverage
or the canonical annual dataset. Shell's 2021 amount follows the 2023 filing,
which differs from the 2022 filing. No restatement reason is inferred.

Sanction costs come from the existing `cost/data_collection/public_dataset.py`.
Their original filing evidence has not been reverified for this report. These
curated nominal amounts are separate from annual operator totals. Costs of
different types and activities are never pooled into the same cohort. Region
and water-depth bands are descriptive proxies; onshore and reservoir-play
comparisons are not established. Repeated project observations may occur in
the curated inputs; cohort counts mean observations, not unique projects.
The loader excludes the 29 derived calibration offsets by default. The report
also excludes them when supplied explicitly with `include_derived=True`.
Outliers carry an operator, sanction year, one-based source row and canonical
source-record SHA-256 in the facts JSON, allowing the originating observation
to be located without replicating project-specific text in the report.

### Sanction record reconciliation

The reconciliation for #1926 changes 15 records. Row numbers below are
one-based positions in `_RAW_RECORDS` in
`packages/worldenergydata-cost/src/worldenergydata/cost/data_collection/public_dataset.py`.
They identify the records without repeating their names. Before values refer
to the parent of the reconciliation commit; after values refer to the
reconciled dataset. Each row's `source` field contains its supporting citation.
Amounts are nominal USD billions unless stated otherwise.

| Row | Before | After | Reason and recorded source basis |
| --- | --- | --- | --- |
| 1 | 2.1; sanction 2017 | 9.0; sanction 2016 | Gross December 2016 sanction budget in the operator's Form 20-F; the partner's 2017 approval covers its share. The old total was unsupported. |
| 12 | 4.2; TotalEnergies | 4.5; Maersk Oil | Total development CAPEX and operator at 2015 sanction, from the 2015 annual report, page 7. |
| 17 | 3.2 | 4.4 | June 2017 FID release includes 1.2 of FPSO lease capitalisation. |
| 18 | 3.8 | 6.0 | May 2019 FID release includes 1.6 of FPSO lease capitalisation. |
| 23 | 6.0; sanction 2023; pre-FID identity | 8.0; sanction 2021; renamed phase 1 identity | Operator's June 2021 FID release and 2020 naming announcement resolve the earlier discovery reference to the sanctioned development. |
| 25 | 2.7; sanction 2011 | 4.0; sanction 2010 | December 2010 sanction budget, cited through a secondary shipping-news source. |
| 28 | 2.9 | 6.0 | October 2014 operator release covers wells and the tension-leg platform. |
| 31 | 3.5; Navitas Petroleum; MEDIUM | 1.8; Beacon Offshore Energy; HIGH | August 2021 FID disclosure; excludes 1.7 of earlier spending, with phase 1 scope supported by a secondary industry source. |
| 42 | 4.5 | 3.8 | September 2023 phase 1 FID release. |
| 49 | 12.8; sanction 2023 | 9.0; sanction 2020 | September 2020 operator sanction release. |
| 50 | Sanction 2021; HIGH; no provenance field | Sanction 2022; LOW; estimated | Operator's country leaflet, pages 4-5, confirms phase 1 timing and scope; 1.6 remains unverified and is narrower than the 10.0 programme. |
| 52 | 8.0 | 7.0 | June 2017 FID release covers upstream and midstream development. |
| 55 | 4.4; ConocoPhillips | 3.6; Santos | March 2021 upstream FID release excludes the separate 0.6 LNG life extension and tie-in. |
| 65 | MEDIUM; no provenance field | LOW; estimated | The 480.0 USD million well-only amount remains unverified; the cited secondary source describes a 1.3 budget including the tieback. |
| 68 | 5.5 | 4.2 | February 2012 operator launch budget excludes subsequent overruns. |

The field configuration for the third conflict in #1926 also changes from
an 8.0 pre-FID case to a 5.0 combined phase 1 hub budget at September 2025
sanction. Its status becomes under development and its evidence date changes
from 2024-12-31 to 2025-09-29; the previous case remains documented as history.

Both report copies reflect these corrections. The GOM deep drilling total
CAPEX median changes from 1,850.0 to 3,650.0 USD million; the West Africa
ultra-deep equivalent changes from 4,900.0 to 6,000.0 USD million. Outlier flags
are removed from source rows 3 and 24 and added to row 15; row 32 remains
flagged. These are descriptive flags, not independent validation of costs.

The default loader returns 71 rows, rather than the previous 100; the 29
derived well-cost offsets require `include_derived=True`. A predictor fitted
with the default loader therefore uses 29 fewer training rows. The two
unverified estimates remain labelled LOW confidence. Escalation code is
unchanged by this reconciliation: the predictor and the BSEE sanctioned
dataset already use `IndexAdjustment` with public-only `CostEscalator` factors.
The overlap check covers 22 unique matched or aliased projects; other names
remain outside that check.

### Method and worked example

Arithmetic annual change is current CAPEX minus previous CAPEX, and relative
change is that difference divided by previous CAPEX. A missing year or zero
denominator has no annual percentage change. Qualified changes require both
rows to carry an identical, explicit upstream comparability basis; this report
does not assign one. The existing disclosure analytics module supplies the raw
arithmetic through `DisclosureAnalyticsQuery.operator_capex`.

Chevron Annual Report 2023, Financial Highlights, PDF page 22, gives 2022
CAPEX of 11,974 and 2023 CAPEX of 15,829 USD million. Thus the change is
15,829 − 11,974 = 3,855 USD million and 3,855 / 11,974 = **32.2%**, rounded
for display. The result is an ungated arithmetic change, with no normalized
cost trend established.

Cohort medians and inclusive quartiles describe nominal amounts. Inner fences
are Q1 − 1.5 IQR and Q3 + 1.5 IQR, where IQR = Q3 − Q1, following the
[NIST/SEMATECH e-Handbook, section 1.3.3.7, Box Plot](https://www.itl.nist.gov/div898/handbook/eda/section3/boxplot.htm)
(web edition retrieved 2026-10-20). Inclusive interpolation places endpoints
at the minimum and maximum. The report coverage policy requires four
observations before flags are calculated; this does not establish statistical
significance. For the independent test fixture `[10, 20, 30, 40, 100]`, median
= 30, Q1 = 20, Q3 = 40, IQR = 20 and the upper fence = 70; only 100 is flagged.
No fiscal amounts are added to the sanction-cost distribution.

### Regeneration and checks

From an installed repository environment:

```bash
uv run python notebooks/gtm/operator_cost_benchmarking.py
uv run python -m pytest tests/unit/cost/test_disclosure_seed_dataset.py tests/unit/cost/test_benchmark_report.py tests/unit/cost/test_notebook_operator_cost_benchmarking.py
```

`REPORT_DATE` is a pinned edition date. Update it deliberately when changing
the input vintage. `OPERATOR_COST_REPORT_OUT` redirects both outputs for
isolated execution. The integration test executes the notebook and compares
both outputs byte for byte against the committed artifacts. HTML embeds CSS,
SVG and selector logic; source hyperlinks are citations, not external assets.
The notebook exposes annual operator profiles, regional cohorts, outlier
observations and complete per-row citations as pandas DataFrames. The report
retains visible pending badges for comparability and restatement qualification.

### Pending dependencies

- [Annual dataset](https://github.com/vamseeachanta/worldenergydata/issues/334): canonical ingestion is absent; cited seed inputs are supplied here.
- [Comparability](https://github.com/vamseeachanta/worldenergydata/issues/336): FX, inflation and fiscal-definition qualification remain pending.
- [Registry](https://github.com/vamseeachanta/worldenergydata/issues/343): automated source coverage is pending.
- [Lineage](https://github.com/vamseeachanta/worldenergydata/issues/344): restatement and amendment status is NOT_EVALUATED.
- [Citation sidecars](https://github.com/vamseeachanta/worldenergydata/issues/361): the existing provenance mapping is retained pending schema adoption.

OPEX is NOT_EVALUATED because no qualified OPEX series is supplied.

### Registered workflow

The `cost-disclosure-benchmark` workflow reuses the same inputs and report
builder. Run the bundled example through the engine:

```bash
uv run python -m worldenergydata examples/workflows/cost-disclosure-benchmark/input.yml
```

The example pins the same report edition as the notebook and writes the HTML
and facts JSON into its adjacent `outputs/` directory. The workflow registry
checks that three operators are covered. The engine records completion and
both output paths under `cost` in the returned configuration. Missing required
settings, unsupported analysis types and write failures propagate as errors.
