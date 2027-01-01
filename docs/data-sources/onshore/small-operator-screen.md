# Small-operator candidacy screen

The screen ranks operators and attributable wells using descriptive public-data
signals. Each row retains observations, peer medians, policy thresholds, weights
and score contributions. The synthetic worked example recovers its constructed
anomaly; documented rework recovery and a field false-positive rate remain
**NOT_EVALUATED**. Rates alone do not establish mechanical addressability.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 1 | 2026-10-20 | Introduce explainable ranking, sensitivity and an evidence gate for reproducible screening. |
| 2 | 2026-12-19 | Build well inputs from the repository's BSEE OGOR-A layout and print top ranked rows with their inputs. |
| 3 | 2026-12-19 | Link the per-operator one-pager built from this screen (`operator-onepager.md`, #1128). |

## Scope

Refs #1127; registry contract #1126; pressure observations #709; gate pattern #710.

- Slice 1: validated registry and well inputs, peer-relative rate deficit,
  deterministic well and operator ranking, and evidence per ranked row.
- Slice 2: endpoint decline, largest monthly drop, prior-producing idle wells,
  variability, dated pressure context, and operator field concentration.
- Slice 3: alternate peer definitions, rank and candidacy sensitivity, documented
  case validation, command-line JSON output, and this worked example.

The screen consumes normalized inputs; it does not download data, reconcile
operator aliases, allocate lease production, estimate ownership or generate
outreach material. No predicted production uplift is emitted.

## Input contract

`examples/analysis/small_operator_screen.json` is a complete synthetic input.
The top level has `config` and `data`. Identifiers are strings, so leading zeros
are preserved. `data.registry` contains unique `operator_no`, `well_count_total`
and `source`. Counts select the configured inclusive operator size band. A
supplied eligible inventory larger than the registry count is rejected.

`data.wells` contains unique `well_key`, `operator_no`, jurisdiction-qualified
`field_key`, `first_production_year`, optional `depth_ft`, `source`, explicit
`production_basis: "well"`, and `production` rows with `month: "YYYY-MM"` and
`oil_bbl`. The volume unit is stock-tank barrels per calendar month. Null and
absent months are missing observations; a reported zero is an observation.
Duplicate months, negative or nonfinite volumes, unknown operators and future
first-production years are rejected. Future monthly rows do not enter features.
Missing field or vintage and any basis other than explicitly attributable well
production appear in `excluded`, rather than receiving well rankings.

The existing PDQ loader maps production to `OG_LEASE_NO` and well counts;
joining that table to an API does not establish well attribution. A registry
producer must resolve this boundary before supplying screen inputs. Operator
of record identifies the reporting entity; it does not establish working interest.

Optional `data.pressure` accepts #709-style records keyed by `api14` (matching
`well_key`), with ISO `test_date`, `pressure_psia`, `pressure_kind`,
`reference_depth_ft` and `source_file`. The latest usable observation at or before
the cutoff month is shown. Pressure/depth is calculated only for `BHP_measured`
or `BHP_calc` with positive depth; shut-in wellhead pressure is never silently
converted to BHP. Pressure contributes no score and is not a virgin-pressure claim.

## Policy and method

All size limits, lookback length, peer counts, vintage and depth widths, signal
thresholds, minimum prior rate, signal weights, concentration weight and gate
limits are required inputs. `policy_source` records their supplied basis. The
example's values are **synthetic arithmetic choices**, not field acceptance
limits. Production use requires a reviewed policy source for those choices;
none is provided by this example. Zero weights disable candidacy for a signal.

The following are descriptive definitions for this issue, rather than empirical
engineering correlations. The only literal numeric quantities in the algorithm
are calendar definitions, mathematical identities and the minimum sample size
needed to define sample standard deviation.

| Quantity | Equation and basis |
| --- | --- |
| Calendar rate | `q = oil_bbl / calendar days`; definition of daily average, #1127 method (2026). |
| Rate deficit | `max(0, 1 - q / median(peer q))`; fractional comparison, #1127 method (2026). |
| Endpoint decline | `D = 1 - q_last/q_first`; descriptive fractional loss, #1127 method (2026); no fitted decline curve or forecast. |
| Step change | `S = max(0, 1 - q_t/q_previous)` over positive previous rates; #1127 method (2026). |
| Variability | `CV = sample standard deviation(q) / mean(q)`; NIST Dataplot (2017), Coefficient of Variation. |
| Peer anomalies | `max(0, own D/S/CV - median(peer D/S/CV))`; #1127 descriptive method (2026). |
| Idle | Count consecutive reported zero months ending at cutoff, immediately preceded by a positive rate meeting the supplied prior-rate limit; #1127 method (2026). |
| Well score | Sum of supplied weights for positive signal values meeting their supplied thresholds; #1127 ranking policy (2026). |
| Field HHI | `sum((field well count / supplied well count)^2)`; squared-share definition, DOJ (2024), rescaled to fractional shares. |
| Operator score | Mean score of evaluated wells plus supplied concentration weight times HHI; #1127 ranking policy (2026). |
| Recall and FPR | `TP/(TP+FN)` and `FP/(FP+TN)`; conditional proportions with an independent hand matrix in the tests. |

A zero denominator leaves a comparison NOT_EVALUATED. Complete, contiguous
lookback history is required for decline, step and CV; sample CV also requires
positive mean. Idle detection can use earlier supplied months to find a prior
positive observation. A missing month breaks that sequence. Idle evidence states
prior rate and time idle, rather than estimating recoverable production.

Evaluated wells sort first. Ranking is deterministic: decreasing well score, decreasing prior idle rate,
increasing idle duration, then identifier. Each signal reports its measured value,
threshold, weight, contribution, peer count and comparator when applicable.
No enabled triggered signal means `candidate: false`. A row with no evaluable
signals is NOT_EVALUATED; partial evidence is exposed through `signals_evaluated`.
Operators with no evaluated wells appear last with null score and rank.
Only scored operators count toward the ranking, ordered by decreasing score
then identifier. Rank changes are null unless both policies give a score.
The operator mean uses evaluated wells only; its count and inventory coverage
must be read alongside the score. HHI describes the **supplied eligible inventory**,
not an inferred full portfolio. It supplies service concentration context, not
proof of technical upside or an economic valuation.

## Peer construction and sensitivity

Peers share the exact field key and an absolute vintage bucket
`floor(first_production_year / vintage_years)`. If enabled, depth adds
`floor(depth_ft / depth_band_ft)`. Depth must be finite and positive for this
comparison; missing depths are not pooled together. This is a fixed bucket,
not a moving age tolerance. Bucket boundaries can separate nearly identical wells.
First-production year is a vintage proxy, not completion date or producing age.

The target well is excluded from its own comparator. Operators outside the size
band still supply peers. Each metric uses only peers with that metric evaluated,
and requires the configured minimum number. Medians follow NIST/SEMATECH
§1.3.5.1. Rates are compared at the same cutoff, and changes over the same calendar
lookback. This does not control for completion design, fluid, producing days,
reservoir compartment or operating constraints; these remain confounders.

`sensitivity_peer_group` is mandatory. Each well reports alternate signals,
score difference, alternate rank, rank change and whether candidacy changed.
Each operator also reports alternate score and rank. Both policies are retained
in the output. A narrower group that loses its peers yields NOT_EVALUATED
signals, not a claim that the anomaly disappeared. Broad and narrow comparisons
in the example coincide; the tests also demonstrate lost peers after a vintage
change. Sensitivity must be reported for any real population before use.

## Worked example

Three synthetic wells share a field, vintage and depth. Well `a` belongs to
`op-a`; wells `b` and `c` belong to `op-b`. Their operator registry counts are one
and two. The supplied policy uses a three-month lookback, two peers and equal
signal weights of 1.0; concentration weight is 1.0. Each policy value is a test
input rather than a sourced operational limit.

| Well | January 2024 (bbl) | February 2024 (bbl) | March 2024 (bbl) |
| --- | ---: | ---: | ---: |
| a | 310 | 145 | 62 |
| b | 310 | 290 | 310 |
| c | 310 | 290 | 310 |

The calendar daily rates are `(10, 5, 2)` and `(10, 10, 10)`. For `a`, rate
deficit and decline excess are both `1 - 2/10 = 0.8`; largest drop excess is
`1 - 2/5 = 0.6`. Its sample variance is `49/3`, mean is `17/3`, and CV is
`7 / (sqrt(3) * (17/3))`, reported as 0.7. Peer CVs and decline values are zero.
Four signals exceed the synthetic policy: score 4.0. No idle signal is triggered.
One field gives `HHI = 1.0`; `op-a` scores `4.0 + 1.0 = 5.0` and ranks first.
Peer wells have score 0.0; `op-b` scores 1.0 from concentration context only.
The independent calculations are written out in the test docstrings.

```bash
PYTHONPATH=src uv run --no-project python -m worldenergydata.analysis.small_operator_screen \
  --input examples/analysis/small_operator_screen.json \
  --output "$TMPDIR/small-operator-screen.json"
```

The output records the input SHA-256 digest, policy, rankings, evidence, exclusions,
coverage and validation gate. The command writes its output and exits with code
2 because no documented field cases were supplied. Gate PASS exits 0; FAIL exits
1. Input errors do not produce a completed result. Output must differ from input,
and the report from the output. The digest is of the bytes the screen parsed: each
input is frozen first, and a file changed during the run fails it with nothing written.
Use a caller-selected data location; no bulk or generated field results belong
in the repository.

## BSEE OGOR-A input

The [BSEE OGOR-A layout](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorA)
defines monthly volumes per completion and `FIRST_PROD_DATE` per lease.
The screen requires the layout's 12-digit API well number on every row
through the cutoff and on every supplied well date. It rejects shorter or
longer identifiers so a completion cannot split a well's production history.
The lease date cannot establish a well's vintage. The Texas PDQ table reports production
by lease. `ogor_input.py` reads
columns in the order of `OGOR_COLUMN_NAMES` from the existing loader
`worldenergydata.bsee.data.sources.bin.ogor_production_loader`. A frame from
`load_ogor_bin` and headerless `ogora*delimit` extracts both work.

| Screen input | OGOR-A column(s) and rule |
| --- | --- |
| `well_key` | `API_WELL_NUMBER`; completions and producing intervals in a month are summed. An exact copy of a record is dropped and counted; the same record (lease, API, completion, month, producing interval, unit agreement and suffix, product code) with different values is rejected (PRO-140). |
| `production[].oil_bbl` | `MON_O_PROD_VOL` (stock-tank barrels per month). A blank value means missing and an unreported month is absent. Rows after `as_of` are dropped. |
| well selection | A row through `as_of` must have a `PRODUCT_CODE` in `products` (default `O`). The screen keeps that well's other rows, including reported zeros. The [BSEE field reference](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorAFields) lists codes `G`, `O`, `S`, `T` and `U`. |
| `operator_no`, `operator_name` | The latest month through `as_of` must have one `OPERATOR_NUM` (00001–99999). The name comes from `SORT_NAME`. |
| `field_key` | `BSEE:` + `BOEM_FIELD`. A well needs exactly one distinct field code through the cutoff to enter the peer pool. |
| `first_production_year` | A missing well date, a date after the cutoff month or a date contradicted by earlier production gives `missing_field_or_vintage`. The well still contributes to production totals. |
| `depth_ft` | Absent; OGOR-A has no depth. Use `depth_band_ft: null` in both peer policies. |
| registry `well_count_total` | Number of product-selected wells in the extract before field and vintage exclusions. It is not the company's full portfolio. |

The converter trims field codes and ignores blanks, nulls, `NaT` and the
[pandas CSV missing markers](https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.read_csv.html)
such as `<NA>`, `NULL` and `nan`, regardless of case. Field codes can be
text or integers. The cleaned code must be printable, no longer than eight
characters and free of double quotes. A well without a field code still
contributes to the registry and production totals.
If all fields are missing, no wells qualify and validation is `NOT_EVALUATED`.

Both commands read independent well dates from `data.well_first_production_dates`
in the policy JSON and include that file in the input digest. Use 12-digit
API strings as keys and `YYYYMMDD` calendar dates as values. The converter
also checks nonblank lease dates for calendar validity. The BSEE layout and
field reference were checked on 2026-12-28.

When pandas infers numeric columns, the converter accepts integral
`YYYYMMDD` dates and restores leading zeros on integral operator numbers
from 1 through 99999 before comparing operators. Text must retain all
eight date digits or five operator digits. Fractional values and decimal
text such as `20210301.0` are invalid.

The screen treats any positive oil or gas volume on a completion through the
cutoff as evidence that its API had produced by that month. This check uses
all supplied history, even when another completion has a missing volume.
A zero or missing volume supplies no evidence. Any day in the first observed
producing month is consistent with monthly data. The extract may start late,
so the screen never fills in a well date from that month.

In the synthetic sample, `{"608000000001": "20210301"}` puts the well in
five-year bucket `floor(2021 / 5) = 404`. Adding a 155 bbl completion in
December 2019 contradicts that date and excludes the well from scoring.
A verified December 2019 start puts it in bucket `floor(2019 / 5) = 403`
with zero peers. In both cases the sample validation gate is `NOT_EVALUATED`.

Artificial-lift candidacy is **not evaluated**. OGOR-A has a `WELL_STAT_CD`.
However, the repository has no sourced decoding of its lift-type codes. Guessing
one would make an unexplainable signal.

```bash
PYTHONPATH=src uv run python -m worldenergydata.analysis.small_operator_screen \
  --input examples/analysis/small_operator_screen_ogor_config.json \
  --ogor-csv data/economics/julia_life_to_date/raw/ogora20*.csv \
  --output "$TMPDIR/ogor-screen.json" --report "$TMPDIR/ogor-top.md" --top 10
```

`--input` then supplies `config` and optional `well_first_production_dates`,
`pressure` or `validation_cases` under `data`. `--report` writes the top wells and operators.
Each signal cell reads `value ≥/< threshold → +contribution`, followed by the
inputs behind it: the well's own value, the peer median and the peer count. For
idle, it shows the prior rate.

### Policy used in the OGOR-A example

The values in `small_operator_screen_ogor_config.json` are illustrative. They
are not reviewed acceptance limits.

| Signal | Value compared | Threshold | Weight |
| --- | --- | ---: | ---: |
| underperformance | `1 - q_cutoff / median(peer q_cutoff)` | 0.4 | 1 |
| decline | own `1 - q_last/q_first` over 12 months minus peer median | 0.3 | 1 |
| step_change | own largest month-on-month fractional drop minus peer median | 0.3 | 1 |
| erratic | own CV of 12 monthly rates minus peer median | 0.2 | 1 |
| idle | trailing zero months after a rate ≥ 100 bopd | 3 months | 1 |
| concentration | field HHI of supplied wells (operator level) | — | 1 |

Peers: same BOEM field, 10-year first-production bucket, minimum 2 peers.
Sensitivity: 5-year bucket. Operator size band: 1–50 supplied wells.

### Public Julia extract (WR627)

The example policy supplies five **inferred** well vintages. In the
[BSEE extract](../../../data/economics/julia_life_to_date/sources.json)
retrieved 2026-10-14, each producing API has one distinct nonblank lease date and
its month matches that API's first observed oil and gas. The example uses
those dates for grouping only. Monthly volumes cannot verify the exact day.

All five wells enter the screen through June 2026. Four have enough peers
and score zero. The 2020 well has no peers in its decade. The operator
scores 0 + 1.00 field HHI = 1.00. Without the supplied dates, all five
wells are excluded and the [operator page](operator-onepager.md) shows
“not ranked” with the same production totals.

### Top rows: fixed test sample

`tests/unit/analysis/fixtures/ogor_small_sample.csv` is a synthetic extract in
OGOR-A layout with fictional operators. The test module supplies the synthetic
well dates in `WELL_DATES` and gives the hand calculations in its docstring.
The sample uses a March 2024 cutoff, three months of history and the synthetic
worked example thresholds, with an idle threshold of one month.

| Rank | Well | Operator | Score | Triggered signals and inputs |
| ---: | --- | --- | ---: | --- |
| 1 | 608000000001 | 00001 | 4 | underperformance 0.80 (own 2, peer median 10, n=2); decline 0.80; step change 0.60; CV 0.71 |
| 2 | 608000000004 | 00002 | 1 | idle 2 months after 10.0 bopd (≥ 1 month, prior ≥ 1 bopd) |
| 3 | 608000000002 | 00002 | 0 | none |
| 4 | 608000000003 | 00002 | 0 | none |

| Rank | Operator | Mean well score | Field HHI | Score |
| ---: | --- | ---: | ---: | ---: |
| 1 | 00001 | 4 | 1 | 5 |
| 2 | 00002 | 1/3 | (2/3)² + (1/3)² = 5/9 | 8/9 |

The gas well (`PRODUCT_CODE` `G`) is not screened. The well without a
first-production date is listed under `excluded`.

## Per-operator page

`onepager.py` prints one page per operator from this screen's input and output:
summary, production trend against other operators' wells in the same fields,
idle wells, top wells with their inputs, limitations, and sources with dates.
See `operator-onepager.md`.

## Validation and known limits

`data.validation_cases` accepts distinct `well_key`, boolean `known_good` and a
nonempty public `source` citation. A negative control is a documented negative,
not an unlabeled well. The gate calculates the confusion matrix, recall and FPR,
and compares them with the supplied `validation` limits. Missing citations,
missing ranked wells, unevaluated rows or either absent label class leave the
gate NOT_EVALUATED. No cases cannot pass. Synthetic labels can test the gate's
arithmetic but never establish external field accuracy.

A deployment validation dataset has **not been supplied or demonstrated**.
Documented rework fields must be identified, matched to attributable wells and
screened using a pre-intervention cutoff. Labels and sources require independent
review for representativeness and information leakage. The current API records
the supplied citation but does not authenticate it or enforce intervention dates.
No documented field recovery, false-positive rate or commercial readiness is
claimed. This gate is a reproducible reporting control, not certification.

Mechanical failure, reservoir depletion, curtailment, seasonal operations,
reporting revisions and lease allocation can produce similar rate patterns.
Every well therefore carries `cause_status: "UNRESOLVED"`. Pressure alone does
not resolve them. Rates use calendar days, so downtime can depress apparent rate.
Overlapping signals can double count the same episode; weights are not calibrated
probabilities. The implementation is an in-memory screen; large peer groups need
performance measurement before bulk deployment.

## Sources

- NIST/SEMATECH, *e-Handbook of Statistical Methods*, §1.3.5.1,
  [Measures of Location](https://www.itl.nist.gov/div898/handbook/eda/section3/eda351.htm),
  live edition accessed 2026-10-20: median definition.
- NIST Dataplot (2017),
  [Coefficient of Variation](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/coefvari.htm):
  sample standard deviation divided by mean, and near-zero-mean limitations.
- DOJ (2024),
  [Herfindahl–Hirschman Index](https://www.justice.gov/atr/herfindahl-hirschman-index):
  sum of squared shares only. No antitrust thresholds are used.
- Repository PDQ loader, `PRODUCTION_FIELD_MAPPING` in
  `packages/worldenergydata-texas_rrc/src/worldenergydata/texas_rrc/data/loaders/pdq_loader.py`:
  lease-based production key and well-count metadata.
- Issues #1127 (2026), #1126 (2026), #709 and #710: signal requirements,
  attribution boundary, pressure schema and validation-gate precedent.

## Continual improvement

Check coverage and validation against independently dated well histories and
documented rework cases as those records become available.
