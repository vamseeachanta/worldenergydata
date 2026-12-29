# worldenergydata-ukcs

`ukcs` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, #529).

Importable transparently as `worldenergydata.ukcs` once the workspace is
installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for the
shared `worldenergydata.common` layer.

Production-component field coverage, unknown-value handling, attribution and
limits are documented in [UKCS production-component extraction](../../docs/ukcs-production-components.html).
The offline [worked example](../../examples/ukcs/production_components.py) shows
synthetic inputs, the conversion method and monthly/annual answers.

## NSTA field screening

Source definitions checked on 25 December 2026

* The [offshore fields layer](https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/ArcGIS/rest/services/UKCS_offshore_hydrocarbon_fields_%28ED50%29/FeatureServer/0)
  supplies current operator, field status, discovery and production start dates.
  `CURRLIC` and `EQUITY` identify current licensee and equity by slot, with
  suffixes 2 through 20 after the first pair. Keep partial pairs and raw text.
  No percentage, ownership total or controlling interest is inferred.
* The [offshore wellbore top holes layer](https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/ArcGIS/rest/services/UKCS_offshore_wellbore_top_holes_%28WGS84%29/FeatureServer/0)
  defines `WATDEP_M` as water depth in metres. The fields layer's `DEPTH_M`
  has no water-depth designation. Where supplied field water depth is absent,
  the screen infers it from the median over distinct top holes with depth.
* The [NSTA fields page](https://www.nstauthority.co.uk/data-and-insights/data/themes/fields/)
  lists offshore FDP consents separately from addenda and start-ups.
  For a local consent workbook, pass its bytes, URL, retrieval timestamp,
  sheet name, one-based header row and exact field and date headings to
  `field_metadata.read_fdp_consents`. Check these against the edition in hand.
  Pass the result as `fdp_consents` to the fields reader. Both the reader and
  the reference chain require the consent record's own `field_name` to match
  the requested field after trimming and case folding. A missing, blank,
  non-text or mismatched name raises `ValueError` before report generation.
  Without a consent record the reader leaves consent unevaluated and the
  report shows unknown. A matching row needs an Excel date cell or ISO
  `YYYY-MM-DD` or `YYYY-MM` text. The report labels dated evidence as
  published with a source URL, retrieval timestamp and SHA-256 digest, or
  supplied without complete source details. Other text such as `N/A`, `TBC`
  or `11:23` stays in `raw_values` and provides no date evidence. Native
  time-only cells, impossible ISO dates and numeric cells are refused.
  No date establishes FID or first oil here.

Use `field_metadata.read_fields_theme_metadata` and
`field_metadata.read_wells_theme_water_depth` with complete ArcGIS JSON bytes,
the field name, `source_url` and offset-aware `retrieved_at`. Both readers
match names after trimming and case folding. Pass the results as
`fields_metadata` and `wells_depth` to `run_ukcs_reference_chain`.
The UK mapping uses field type (oil, gas or condensate) as a proxy for
reservoir fluid. Unknown codes stay unset. The result and report facts give
coverage, evidence and relative screening scores. No recommendation is issued.

For opt-in downloads, `theme_acquisition.acquire_theme_metadata` returns the
same record for `theme="fields"` or `theme="wells"`. Supply `field_name`,
a new `output_dir`, `max_total_bytes` and the exact reviewed `licenseInfo`
text as `expected_licence`. Missing or changed terms stop acquisition.
Review the [NSTA User Agreement](https://www.nstauthority.co.uk/media/u51lhvio/nsta-user-agreeement-june-2023.pdf)
and the individual item terms before use. The job retains the item, schema,
ID inventory and original response pages locally. The source digest covers
`assembled.json` and `responses` records each original digest. Keep snapshots
out of git. Tests use synthetic data.
