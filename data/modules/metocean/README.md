# Metocean reference data and external licensed tables

The module documents structures for external licensed tables.
The repository attributes these tables to API RP 2MET-derived workbooks.
Their tabulated values are not distributed with the repository.

## Source audit

[table_sources.json](table_sources.json) records a source audit for every table
listed below. Each schema and metadata entry links to its record using a JSON
Pointer in `source_record`. The sidecar preserves the repository's attribution
to API RP 2MET-derived workbooks and pins its evidence to the original README
revision. This attribution does not establish the source edition or the exact
publication table or clause for any individual extraction.

### Where the tables come from

Two of the source workbooks were found, last changed on 14 and 15 August 2014. On 19 December
2026 their rows were compared with two texts: the final draft of ISO 19901-1
(ISO/FDIS 19901-1:2005) and the May 2010 ballot draft of the first edition of API RP 2MET,
which adopts it. Table numbers and values are the same in both.

| Table | Source | Rows that match |
| --- | --- | --- |
| `marine_growth_terminal_thickness.csv` | ISO 19901-1:2005, Table C.1 | 3 of 3 |
| `metocean_regional_extremes.csv` | ISO 19901-1:2005, Tables C.5 to C.11 and C.13 to C.16 | 79 of 79 |
| `metocean_temperature_ranges.csv` | ISO 19901-1:2005, Table C.12 | 6 of 7 |
| `metocean_hs_tp_occurrence.csv` | ISO 19901-1:2005, Tables C.18 and C.19 | 17 of 17 |
| `api_rp2met_*.csv` (4 tables) | Not identified; a likely table is recorded for each | Not compared |

- **Copying error:** the workbook gives 19 °C as the upper sea-floor temperature at Haltenbank.
  The table gives 9 °C. Correct any copy made from the workbook.
- **North-west Atlantic:** the schema of `metocean_regional_extremes.csv` lists this region, but
  the workbooks do not hold it. Its source is not known.
- **Four US tables:** their layout matches Tables C.22 to C.24, C.38 and C.39 of the 2010 ballot
  draft, but the extraction was not found, so no value was checked. The published first edition
  (November 2014) could not be read for this comparison, and its table numbers may differ.

All eight records stay `NOT_EVALUATED` until a maintainer decision under issue #1262 confirms
them. The comparison was with the final draft, not the printed ISO standard.

### Reproduce the audit (worked example)

From the repository root, with Python and PyYAML available:

```bash
python scripts/maintenance/audit_metocean_table_sources.py
```

Inputs are `table_sources.json`, `schema.yaml` and `_metadata.json` in this
directory. No CSV or publication is opened. The method checks that both
catalogues list the same external tables, contain no duplicate names, and point
to the corresponding sidecar records. It then checks each record's document,
edition, table or clause, recorded verification status and evidence reference.
An evidence reference must have a repository-relative path, a full revision and
a description of what it supports. The audit checks the reference's structure;
it does not open historical evidence or confirm its contents.

For the current inputs, the summary fields in the JSON answer are:

```json
{
  "status": "NOT_EVALUATED",
  "table_count": 8,
  "verified_citation_count": 0
}
```

The independent count comes from the eight filenames listed in issue #1262.
All eight appear in `maintainer_decisions`, sorted by filename, with the
attribution, reason, required evidence and pinned evidence reference. The four
`api_rp2met_*` records also have `missing_fields` equal to
`["edition", "table_or_clause"]`; the other four have none missing.
This list is the unresolved-source list for maintainer decisions; it does not
infer an edition from the API document title.

The default exit status is zero for structurally consistent metadata, including
unresolved records. For a consumer requiring recorded citations, use:

```bash
python scripts/maintenance/audit_metocean_table_sources.py --require-citations
```

This exits with status one on the current inputs, while emitting the same
decision list. Unreadable or inconsistent metadata exits with status two and
an `INVALID` JSON result. Both commands are read-only.

### Complete an unresolved record

Obtain the document edition and exact publication table or clause used for the
extraction. Record a repository-relative evidence reference with its full
revision and scope, and confirm the correspondence to the extraction. Filling
the fields alone leaves the record `NOT_EVALUATED` and in the decision list.
After that confirmation is reviewed, record `attribution_status` as
`publication_citation`, `verification_status` as `VERIFIED`, and
`decision_status` as `resolved`. All citation fields must then be nonempty.
Only the recorded assessment changes the count; the script does not make it.

When all records have that assessment, the summary becomes
`CITATIONS_RECORDED`. This means citation metadata is complete; it establishes
neither engineering validity nor redistribution rights. Unidentified sources
remain for a maintainer decision. This audit adds no tabulated values and
deletes no data. Publication matching and any change to table distribution are
later work requiring the missing source evidence.

## External licensed tables

These tables are **not distributed**. Their schema entries retain column names,
types and units, with no bundled path or values. Supply an authorized CSV copy
outside the repository using
`worldenergydata.metocean.licensed_tables.load_licensed_table(name, copy_path=...)`.
Alternatively, set `METOCEAN_LICENSED_DATA_DIR` to an external directory holding
the expected filename. An explicit `copy_path` takes precedence. The loader
requires the metocean source checkout to establish the repository boundary;
installed copies without that boundary fail plainly. Paths inside the
repository, including symlinks into it, are refused. Columns must match the
schema exactly, including order; returned cells remain strings.

Citation for each external table: API RP 2MET, Derivation of Metocean Design and Operating Conditions; edition and table titles: to be completed from the licensed copy

The following descriptions are repository section titles, not verified titles
of tables in the publication.

- `api_rp2met_hurricane_gom_extremes.csv` — not distributed; Hurricane extremes by return period.
- `api_rp2met_us_zone_100yr_waves.csv` — not distributed; Extreme waves, currents and storm tide by offshore zone.
- `api_rp2met_gom_extremes_by_region.csv` — not distributed; GoM hurricane extremes by sub-region and return period (long-form).
- `api_rp2met_us_zone_100yr_winds.csv` — not distributed; 100-year extreme 10m/60-min wind speeds by US offshore zone (wind companion to the US-zone waves table).

- `marine_growth_terminal_thickness.csv` — not distributed; Terminal marine-growth thickness by depth band.
- `metocean_regional_extremes.csv` — not distributed; Regional metocean extremes by parameter and return period.
- `metocean_hs_tp_occurrence.csv` — not distributed; Joint wave-height and peak-period occurrence.
- `metocean_temperature_ranges.csv` — not distributed; Air and sea temperature ranges by area.

## TABS near-surface currents (`ndbc_tabs_current_monthly.csv`)

Monthly p50/p90 of current speed at 2 m depth for TABS buoys 42049, 42050 and 42051
(upper Texas-Louisiana shelf, 2010-2021), kept at 6 decimals. Source: TABS buoys (Texas
A&M GERG for the Texas General Land Office), distributed by the NOAA NDBC historical ADCP
archive, <https://www.ndbc.noaa.gov/data/historical/adcp/>, retrieved 24 December 2026.
The data terms are not confirmed: NDBC's station pages credit Texas A&M and the Texas GLO,
and the NWS public-domain notice (<https://www.weather.gov/disclaimer>) excludes material
"specifically noted otherwise". `ndbc_tabs_current_manifest.csv` lists each file with its
URL and sha256. Rebuild with `python3 reports/gtm/build_tabs_current_monthly.py
<download-dir>`; it writes nothing unless the files found match the manifest by name and
sha256 (pass `--refresh` to accept a new file set). Only these three upper-coast buoys were
chosen; TABS buoys 42044, 42045 and 42048 are in the archive but were not processed. Buoy
42043 is left out: its January 2011 data hold multi-day runs of 1.3 m/s and more, peaking
at 2.30 m/s, that look like a sensor fault. The files carry no QC flags, and no other
reading is screened: readings up to 6.7 m/s remain, including runs of several hours (42050:
9.5 h to 5.25 m/s on 21 August 2010; 42051: 8 h to 4.56 m/s on 21 December 2012). Dropping readings above 2.5 m/s
moves no monthly mean in the report by more than 0.002 m/s.
