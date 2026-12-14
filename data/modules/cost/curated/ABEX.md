# Abandonment expenditure (ABEX)

[Observations](abex_observations.csv) · [Manifest](abex_observations.manifest.json) · [Model comparison](../../../../reports/cost/abex_comparison.md)

Choose one region, scope, unit and price basis before comparing costs. Each
amount is in millions of the stated currency. USD and local amounts occupy
separate columns. A blank percentile means the source gives no probability
level. An undisclosed price basis leaves the year empty. No exchange rates
or escalation have been applied.

## Monthly refresh

Run from the repository root with the workspace packages available. Set
`ABEX_RAW_DIR` to a directory on external storage outside the checkout.

```sh
uv run python scripts/cost/refresh_abex.py --raw-dir "$ABEX_RAW_DIR"
uv run python scripts/cost/refresh_abex.py --check
uv run python scripts/cost/refresh_abex.py --check --raw-dir "$ABEX_RAW_DIR"
```

The first command replaces the GoM rows and regenerates the manifest and
report. It validates the joins, inventory counts, costs and citations before
writing. It saves the four ZIPs externally under names containing their SHA-256
digests. Commit only the derived CSV, manifest and report.

Both checks run offline. The first validates the table, canonical UTF-8/LF
CSV digest, counts and rendered comparison. It fails if retrieval is more
than 45 days old or future-dated. The last command also verifies the ZIP
digests and rebuilds the GoM rows in memory. To update an annual report,
edit the non-GoM rows in the CSV with the new source, locator, price basis
and access date before running the refresh.

## BSEE deepwater leases

Each observation identifies a lease, asset class, scope and percentile.
Use **one** of P50, P70 or P90. Follow the
[BSEE query instructions](https://www.data.bsee.gov/Leasing/DecomCostEst/Default.aspx)
for each `mv_decom_cost_totals` row. The USD estimate includes the selected
distribution column plus `DTR_COST`, divided by one million. The separate
deterministic column is already included. Deterministic-only costs therefore
repeat across bands. Proposed work and site clearance have separate scopes.
All-zero proposals have no priced estimate.

- Use `AUTH_TYPE_CODE=LSE` and exclude the unleased placeholder. Join
  `AUTH_NUMBER` to `LEASE_NUMBER` in `mv_decom_cost_estimates`. The depth
  screen is greater than 1,000 ft (304.8 m), using BSEE's
  [maximum block depth in metres](https://www.data.bsee.gov/Leasing/DecomCostEst/FieldDefinitions.aspx).
  Actual asset depths may differ.
- `FIELD` contains all distinct codes from the
  [BOEM Field Names Master List, Part One](https://www.data.boem.gov/Main/FieldReserves.aspx)
  for the lease. A pipe separates multiple matches. An empty field means no
  match. The lease amount is never allocated or repeated across these fields.
- For installed removals, join cost-bearing structures in
  `mv_decom_cost_inst_plat` to `mv_platstruc_structures` by complex and
  structure number. SPAR, TLP, MTLP, SEMI and FPSO identify floating hosts.
  The comparison uses the BSEE asset count and omits unsupported types.
- For installed pipelines, join `mv_decom_cost_inst_pipe` to
  `mv_pipeperm_segments` by segment number. Sum
  [federal lengths in feet](https://www.data.bsee.gov/Mapping/Files/ppl_arcs_meta.html)
  and multiply by 0.0003048. Leave km empty and omit the comparison when
  any segment lacks a unique positive length.

## Other public figures

- The [2026 NSTA update](https://www.nstauthority.co.uk/media/w1fa3xvv/ukcs-decommissioning-cost-and-performance-update-2026.pdf)
  gives the remaining UKCS programme in figure 2. Figure 10 covers only the
  decommissioning survey. Its work breakdown structure (WBS) forecasts
  overlap the programme total. Cross-cutting basin costs have no asset class.
- [NSTA 2022, table 2](https://www.nstauthority.co.uk/media/8907/decom_cost-estimate-2022_020822_final_v4.pdf)
  gives historical well averages and forecast ranges. Low and high denote
  endpoints. [OGA 2021, table 1](https://www.nstauthority.co.uk/media/8172/decom_benchmarking-report-2021_finalv2.pdf)
  supplies published P50 unit benchmarks in 2020 GBP, including well
  abandonment, post-production running costs and FPSO removal.
- Norwegian ministry proposals give subsea removal estimates for
  [Øst-Frigg](https://www.regjeringen.no/no/dokumenter/stprp-nr-8-1998-99-/id202222/?ch=6),
  [Lille-Frigg and Tommeliten Gamma](https://www.regjeringen.no/contentassets/09ad9518e5104078a4cd7cde797825e6/no/pdfa/stp199920000053000dddpdfa.pdf).
  The table uses total removal estimates before state contributions.
- Australia's [Northern Endeavour award](https://www.minister.industry.gov.au/ministers/pitt/media-releases/northern-endeavour-decommissioning-phase-1-contract-signed)
  covers only phase 1 for [Laminaria and Corallina](https://www.industry.gov.au/mining-oil-and-gas/oil-and-gas/offshore-oil-and-gas/decommissioning-northern-endeavour).
  It excludes permanent well abandonment and later subsea removal.
