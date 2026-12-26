# worldenergydata-australia

Australia source package for offshore field-development screening.

The initial #721 slice is **FieldConcept / screening-only**: Australia has no
national open per-field *offshore production* database, so this member ingests
the strong AU asset — field metadata (per-field water depth, spud date) from
**DataVic Open Data** (Resources Victoria) and **NOPTA** (Commonwealth offshore
titles/wells), both **CC-BY-4.0** — and runs the field-development concept
screening (`recommend()`) on it. Production economics are explicitly deferred
(no volumes), and the chain output is labelled `production_available=False` so
the zeroed cashflow is never mistaken for a screening result.

## Offline bathymetry point enrichment

`metadata.ga_bathymetry.normalize_bathymetry_point(point)` accepts an explicitly
extracted `ga_ausbathytopo250m_2023` point. Required evidence comprises
`height_depth` (number or null), `unit="m"`, `vertical_datum="MSL"`, the extraction
query's `latitude` and `longitude`, `spatial_reference={"wkid": 4326}`,
`source_sha256` (lowercase hexadecimal SHA-256 of the retained source bytes), and
`retrieved_at_utc` (a timestamp with timezone). The product identifier is required
in `product`. This interface records caller-supplied evidence; it does not verify
the digest against source bytes or establish freshness.

Depth conversion additionally requires `marine_qualification` with
`classification="marine"` and a nonblank `source` string identifying the evidence
for that classification at the extraction query point. For example, a synthetic
test point may carry
`{"classification": "marine", "source": "synthetic point classification"}`.
This evidence is supplied by the caller and retained in provenance; the adapter
does not authenticate it or perform a land/sea lookup. Missing, malformed, land
or unknown classification, and absent or blank source references, return
`NOT_EVALUATED` with a reason and null depth. A negative elevation alone does not
establish marine water depth: dry land can lie below MSL.

The [GA/DEA 2023 specifications, band and product-information tables](https://knowledge.dea.ga.gov.au/data/external-data/ga-ausbathytopo-250m/)
define the metre/MSL basis, NoData sentinel and WGS84 reference system. Depth is
the negative of marine-qualified submerged elevation relative to MSL. Missing,
NoData and shoreline samples return `NOT_EVALUATED` with a reason and null depth.
Invalid units, datum, coordinates or extraction provenance raise `ValueError`.

`enrich_well_from_bathymetry(well, point)` returns a copy and requires the exact
same query coordinates and WGS84 datum. Qualified existing well depths take
priority. NOPTA GDA94 coordinates require a separately established transformation;
relabeling them WGS84 is not a transformation. No nearest-point matching,
interpolation or automatic field linkage is performed.

Pass the returned well through `australia_field_to_concept(..., wells=[well])`
with an explicit matching field name and representative well identifier. The
field fallback is used when depth is unavailable; measured field depths take
priority over grid estimates. Enrichment metadata retains extraction provenance,
and FieldConcept `data_source` records the bathymetry origin, product and claimed
digest. Coordinates retain their original datum in metadata; FieldConcept has no
coordinate fields. A grid estimate is never labelled as a measured water depth.

This adapter is for screening only. No live point extraction, survey accuracy,
vertical uncertainty, current-product coverage or wider field coverage is
established. The product is the documented 2023 edition; it is not implicitly
upgraded to newer editions. No source rows or grids are redistributed. Live
retrieval, digest readback, coordinate transformation and curated field linkage
remain later slices. The earlier NOPTA service licence boundary remains as
recorded in `data/nopta_wells_note.md`.

## STTM ex ante hub prices (INT651)

`inspect_sttm_ex_ante_csv(raw, max_bytes=..., max_rows=...)` in
`worldenergydata.australia.sttm_prices` reads the AEMO Short Term Trading Market
report `int651_v1_ex_ante_market_price_rpt_1`, a member of the daily archives at
<https://nemweb.com.au/Reports/CURRENT/STTM/> (header observed 2026-12-25 in
`Day01.zip`). Each row is one gas date at one STTM hub. Values are kept as
published, as `Decimal`; administered-price rows are kept and flagged. Header
drift, malformed rows, non-finite prices and duplicate gas date/hub keys raise
`ValueError`. `hub_series(inspection, "SYD")` returns one hub's
(gas date, price) pairs in gas-date order.

Not established: the units and currency (the CSV header states neither), the
report's reuse terms, and the hub and averaging basis of an Australian
fiscal-deck gas marker. The exchange rate to the USD fiscal engine is a caller
input (`worldenergydata.fdas.analysis.fx_basis`, #824). The RBA F11.1
`A$1=USD` column names WM/Reuters as its source, so the RBA Copyright and
Disclaimer Notice s 2 excludes it from CC BY 4.0 (read 2026-12-25); its rates
are not committed here. No live
retrieval is performed and no source rows are committed; the tests use synthetic
rows with the observed header.
