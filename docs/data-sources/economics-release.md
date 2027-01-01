# Explorer economics release decision

**Keep NPV and breakeven WTI withheld from the Explorer refresh.** The Atlas
feed awaits redistribution clearance and the owner has requested a publishing
review in #978. A field marked `surfaced` qualifies for offline preparation
only. The public Field Atlas links to its release policy in place of the figures.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| Initial | 2026-10-19 | Document the conditional release and enforce withholding at export and display boundaries. |
| Publication hold | 2026-12-31 | Apply the Atlas source hold before Hub access and check the breakevens against the field reports. |

## Basis and sources

The reviewed release contract in #976 resolves the diagnosis in #971:
these are life-to-date, pre-tax values at the existing discount rate, with sunk
capital charged against production to date. A negative NPV is possible even
when undiscounted net cashflow is positive. No new price, reserve-fraction,
discount-rate or positivity acceptance limit is introduced here.

The authoritative inputs are:

- [Performance contract](../../reports/lower_tertiary/lifecycle/_performance.json):
  the release status, basis, nullable economics and reserve provenance.
- [Explorer bundle](../../reports/field-atlas/results/explorer_results_bundle.json):
  the economics carried to public consumers. On main (checked 2026-12-20) the
  committed file is a `withheld` notice with no records: the data set is held
  privately pending a redistribution-terms review.
- [Sensitivity snapshot](../../reports/lower_tertiary/parametric/lt_economics_parametric.json):
  the independent grid snapshot and recorded baseline matches.
- [Report builder](../../scripts/lower_tertiary/generate_field_economics_report.py):
  the existing affine price-sensitivity derivation.
- [OpenStax, Principles of Finance (2022), section 16.2, equation 16.1](https://openstax.org/books/principles-finance/pages/16-2-net-present-value-npv-method):
  NPV is present-value inflows minus present-value outflows.

The independent synthetic test example has an immediate capital outflow of
100 monetary units and two units of output sold at price `p`. With immediate
receipts, `NPV(p) = -100 + 2p`; at `p = 40`, NPV is `-20`; at `p = 60`,
NPV is `20`; breakeven is `100 / 2 = 50`; sensitivity is `2`.
These are hand calculations, not output from the implementation under test.
They check preservation of signed values and suppression, rather than a
production forecast or a discounted model implementation.

## Evidence and release policy

The offline test compares prepared fields with the performance contract and
checks the baseline NPV against the sensitivity grid. The withheld bundle has
no records to compare. The [Hugging Face dataset card](https://huggingface.co/datasets/aceengineer/worldenergydata-explorer)
already describes a conditional release. Its performance hash prefix matches
the committed contract, but its bundle hash prefix differs from the current
notice. The card alone cannot verify the rows in the hosted Parquet file.

Both baseline NPVs are negative because realized WTI was below breakeven.
Using the reports' rounded values, the check is
`breakeven WTI = realized WTI - NPV / price sensitivity`.
The results match the contract to the nearest dollar per barrel.

- [Jack/St. Malo](../../reports/lower_tertiary/field_economics_jack_st_malo.md)
  gives `64 - (-804.5 / 52.3) ≈ 79`. The report shows negative NPV at $74/bbl
  and positive NPV at $84/bbl, bracketing that breakeven.
- [Julia](../../reports/lower_tertiary/field_economics_julia.md)
  gives `67 - (-482.8 / 17.2) ≈ 95`. The highest price in the report's
  sensitivity table is $87/bbl, so its NPV stays negative throughout.

The release boundaries enforce the following rules:

- The Hugging Face refresh, including a dry run, checks the Atlas feed's
  availability before contacting the Hub. A top-level bundle status or a
  missing or empty field mapping also blocks the refresh.
- Field levels require `economics_status == surfaced`, the known life-to-date
  basis and finite numeric NPV, breakeven and sensitivity. A surfaced record
  with an unsupported basis or invalid levels stops export preparation.
- All other statuses suppress every economics level, even if populated.
  Missing fields and future unknown statuses cannot grant release.
- Sensitivity rows require permission in both the current performance
  contract and the sensitivity snapshot. A historical grid cannot override
  current withholding. Empty grids retain their table schema.
- The Field Atlas uses the same status, basis and numeric requirements, labels
  the life-to-date basis and links suppressed values to its release-gate note.
- Dataset-card generation explains these conditions. The withholding note
  remains applicable to suppressed records; a blanket removal would be false.

## Known limits and way forward

Full-cycle NPV, full-cycle breakeven, independent financial plausibility and
current external dataset contents are **NOT_EVALUATED** by this change.
The existing reserve and early-life policy is inherited without a new
financial acceptance claim. No source production data or valuation is changed.

## Continual improvement

Review each proposed dataset revision together with the separate website's
`capabilities.yaml`. That registry must preserve its `status: withheld`
guard and exclude withheld columns from `highlight_columns` and rendered
output. Local row-level `surfaced` status does not override registry-level
withholding or authorize changing it. A publishing review must pin the final
dataset revision and check the separate website gate before changing that
registry entry. Refs #978.
