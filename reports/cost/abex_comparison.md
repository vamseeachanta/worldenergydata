# Deepwater Gulf of Mexico abandonment costs

The model covers 583 of 596 installed lease and asset class pairs in the [BSEE observations](../../data/modules/cost/curated/abex_observations.csv) dated 2026-12-14.
Values are mean USD millions per lease. Each lease counts once within a group.
The BSEE columns average individual lease estimates at each percentile, including deterministic costs.
Groups with fewer than five leases are indicative.

| Class | Model | Block max depth (m) | Leases | Model USD MM | BSEE P50 | BSEE P70 | BSEE P90 | Sample |
|---|---|---:|---:|---:|---:|---:|---:|---|
| floating host | spar | 305–999 | 1 | 52.637 | 42.461 | 42.461 | 42.461 | indicative |
| floating host | spar | 1000–1499 | 6 | 53.859 | 59.547 | 59.547 | 59.547 |  |
| floating host | spar | 1500–1999 | 4 | 55.288 | 41.684 | 41.684 | 41.684 | indicative |
| floating host | spar | 2000–2499 | 2 | 56.744 | 60.066 | 60.066 | 60.066 | indicative |
| floating host | tlp | 305–999 | 3 | 41.615 | 21.756 | 21.756 | 21.756 | indicative |
| floating host | tlp | 1000–1499 | 11 | 46.257 | 23.979 | 23.979 | 23.979 |  |
| floating host | tlp | 2000–2499 | 1 | 44.034 | 32.594 | 32.594 | 32.594 | indicative |
| pipeline | pipeline_km | 305–999 | 51 | 6.126 | 3.726 | 4.362 | 5.290 |  |
| pipeline | pipeline_km | 1000–1499 | 63 | 6.118 | 5.834 | 6.866 | 8.371 |  |
| pipeline | pipeline_km | 1500–1999 | 45 | 3.380 | 5.135 | 5.979 | 7.213 |  |
| pipeline | pipeline_km | 2000–2499 | 42 | 2.924 | 8.234 | 9.686 | 11.809 |  |
| pipeline | pipeline_km | 2500+ | 11 | 2.638 | 5.170 | 5.879 | 6.915 |  |
| platform | jacket | 305–999 | 12 | 4.152 | 44.100 | 44.100 | 44.100 |  |
| well | well_p_and_a | 305–999 | 100 | 82.359 | 32.729 | 39.321 | 48.972 |  |
| well | well_p_and_a | 1000–1499 | 92 | 98.786 | 71.107 | 82.448 | 99.050 |  |
| well | well_p_and_a | 1500–1999 | 66 | 120.795 | 71.008 | 83.915 | 102.811 |  |
| well | well_p_and_a | 2000–2499 | 61 | 154.772 | 96.563 | 112.802 | 136.575 |  |
| well | well_p_and_a | 2500+ | 12 | 184.456 | 98.510 | 114.870 | 138.821 |  |

## Basis and coverage

The comparison passes block maximum depth to `DecommissioningCostEstimator` as a proxy for asset depth.
Well and structure estimates use the BSEE asset count. Fixed structures use the jacket model and mini-TLPs use the TLP model.
Structure weights are unavailable, so the weight term is zero. Pipeline estimates multiply the model's one-kilometre rate by summed federal segment length.
BSEE does not specify a common price year. The model applies no escalation.

The comparison excludes proposals, separate site clearance, and non-US observations with different units, currencies or scopes.

- 4 installed lease groups excluded for incomplete segment lengths.
- 9 installed lease groups excluded for unsupported structure types.
