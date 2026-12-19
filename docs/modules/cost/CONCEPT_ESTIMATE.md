# Concept estimate: CAPEX, OPEX and ABEX in one money year

One entry point returns CAPEX, OPEX and ABEX for a field-development concept,
each in USD of a stated money year. It adds no cost model. It calls the
[scope check](SCOPE_CHECK.md) and the [escalation](ESCALATION.md) module (issue #1925).

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 0 | 2026-12-19 | First version: CAPEX from the scope check, restated to any money year; OPEX and ABEX not evaluated; leave-one-out back-test. |
| 1 | 2026-12-19 | Report the supplied table's digest during a hold-out, and ship an invented benchmark table so the documented command runs. |

## Python and command line

```python
from worldenergydata.cost.concept_estimate import ConceptScope, estimate_concept

result = estimate_concept(
    ConceptScope(
        region="invented_region", water_depth_m=1500, development_type="subsea",
        host_type="floating", wells=2, subsea_trees=2, surf_km=3,
        peak_boepd=20_000, field_life_years=20, invented=True,
    ),
    money_year=2026,
)
result.capex   # status, P10/P50/P90 per metric in USD million, comparables, escalation
result.opex    # NOT_EVALUATED with the reason
result.abex    # NOT_EVALUATED with the reason
result.as_dict()
```

```sh
worldenergydata cost-estimate examples/cost_estimate_invented_concept.json \
  --benchmarks examples/cost_estimate_invented_benchmarks.csv \
  --indices data/modules/cost/curated/cost_component_timeseries.csv
```

The example scope and its one-row benchmark table are **invented**; they show the
output shape and are not engineering inputs. For a real concept, drop
`--benchmarks` to use `reports/cost/unit_cost_benchmarks.csv` and give labels from
that table. Input: [concept_estimate_input.schema.json](concept_estimate_input.schema.json).
`money_year` defaults to 2026. `held_out_projects` takes benchmark ids such as
`PROJECT:Anchor`. Labels (`host_type`, `region`, `development_type`) must match
the benchmark table exactly; the scope check rejects an unknown host label.
The CLI prints one JSON object and exits 1 with `{"error": ...}` on invalid input
or a missing table.

## Output

| Field | Meaning |
| --- | --- |
| `money_year` | Year of the USD in every evaluated element. |
| `capex.status` | `EVALUATED`, `NO_COMPARABLES` or `NOT_EVALUATED`. |
| `capex.range` | One entry per metric (`capex_per_well`, `capex_per_kboed`, ...): `p10`, `p50`, `p90` in USD million, `n`, `quantity`, `comparables`, `matched_group`. Metrics are alternative whole-project ranges and must not be added. `null` when no comparables. |
| `capex.comparables`, `capex.comparable_count` | Union of benchmark project ids used. |
| `capex.indicative` | True with fewer than five comparables, a relaxed grouping key or an unbenchmarked quantity. |
| `capex.sources` | Benchmark and index table paths with SHA-256 digests of those files; with a hold-out, `held_out_table_sha256` is the digest of the filtered copy that was matched. |
| `capex.escalation` | `from_basis` (`USD_2026`), `to_year`, `factor`, `index_path`, `public_only` (always true), and the index note. |
| `capex.limitations`, `capex.unbenchmarked_elements` | As returned by the scope check, plus hold-out and escalation notes. |
| `opex`, `abex` | `{"status": "NOT_EVALUATED", "reason": ...}` for now. |
| `scope`, `held_out_projects`, `schema_version` | Echo of the input. |

## Method

- **CAPEX.** `check_scope` selects benchmark groups and scales their USD 2026
  intensities by the scope quantities (`peak_boepd` is divided by 1,000 to give
  kboe/d). Each percentile is multiplied by
  `CostEscalator.factor(2026, money_year, public_only=True)`, the 50:50
  machinery/drilling PPI endpoint ratio from the BLS series in
  `data/modules/cost/curated/cost_component_timeseries.csv`. The 2026 index values
  are partial-year means, which the escalation note states. A nominal benchmark
  table is not restated (`NOT_EVALUATED`).
- **OPEX.** Not evaluated. The field OPEX observations (#1923) keep each figure in
  its source currency and money year and define no comparable rule for a scope.
- **ABEX.** Not evaluated. The BSEE Gulf rows in `abex_observations.csv` have an
  undisclosed price basis; the rows with a stated basis are in GBP, NOK or AUD,
  and no exchange rate is applied.
- No element falls back to a fraction of CAPEX.

## Back-test

Each project is held out of its own comparables (`held_out_projects`); every
benchmark group that names it is removed whole, because groups are summaries and
one project cannot be taken out of a percentile. The scope comes from the project's
row in `data/modules/cost/curated/sanctioned_projects.csv`, and the estimate is
stated in its FID year. Reproduce with
`uv run python scripts/cost/concept_estimate_backtest.py`.

| Project | FID year | Stated sanction cost, USD MM (nominal) | Estimate held out, P10 / P50 / P90 USD MM in FID-year money |
|---|---|---:|---|
| Anchor | 2019 | 5,700 | NO_COMPARABLES: no close comparables |
| Shenandoah | 2021 | 1,800 | NO_COMPARABLES: no close comparables |
| Mad Dog Phase 2 (Argos) | 2016 | 9,000 | NO_COMPARABLES: no close comparables |
| Stampede | 2014 | 6,000 | NO_COMPARABLES: no close comparables |
| Ballymore | 2022 | 1,600 | NO_COMPARABLES: no close comparables |

Table 1. Benchmark table SHA-256 `338c8821…bc8d60`, run 19 Dec 2026.

**Finding.** No held-out estimate is possible with the current table. Every
benchmark group holds one project, and the `host_type` column carries each
project's own description (for example "semi-submersible FPS, 100,000 bopd"), so
the scope check, which never relaxes the host label, finds no other row once the
project is removed. Whale is not in the table because the register holds no
sanctioned cost for it. A useful back-test needs a controlled host vocabulary in
the benchmark table (for example the `development_type` labels), which is a change
to the table, not to this entry point.
