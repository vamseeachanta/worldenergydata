# Metocean reference data and external licensed tables

The eight CSVs are external. [table_sources.json](table_sources.json) records
their citations and the evidence for each maintainer decision under #1262.
Each `source_record` in the schema and metadata points to one sidecar entry.

## Source audit

The [original inventory](https://github.com/vamseeachanta/worldenergydata/tree/6737bc76d365a4945993bfae96649676b29e855f/data/modules/metocean)
attributes the CSVs to API RP 2MET-derived workbooks. On 25 December 2026 the
historical CSVs at that revision were checked against publication tables.
The sidecar pins each extraction to its path and revision. Its `retrieved_on`
date refers to this review.

### Citations pending maintainer confirmation

The following references are to [ISO 19901-1:2005, first edition](https://www.iso.org/standard/34586.html),
Annex C. The last column counts workbook rows from the earlier comparison.

| CSV | Publication tables | Workbook rows matched |
| --- | --- | --- |
| `marine_growth_terminal_thickness.csv` | C.1 | 3 of 3 |
| `metocean_regional_extremes.csv` | C.5 to C.11, C.13 to C.16, C.30 and C.31 | 79 of 79 |
| `metocean_temperature_ranges.csv` | C.12 | 6 of 7 |
| `metocean_hs_tp_occurrence.csv` | C.18, C.19 and C.25 | 17 of 17 |

On 19 December 2026 two August 2014 workbooks were compared with ISO/FDIS
19901-1:2005 and the May 2010 API RP 2MET ballot draft. The workbooks predate
the [first API edition](https://www.api.org/~/media/files/publications/whats%20new/2met_e1%20pa.pdf).
The historical CSVs add evidence beyond that comparison.

- The regional CSV includes nine rows each for Newfoundland (C.30) and
  Nova Scotia (C.31). Both sets match across all five return periods.
- The occurrence CSV includes Nigeria (C.18), Angola (C.19) and the deep-water
  Gulf of Mexico (C.25). The Gulf percentages match in sequence, but one
  height band has its bounds reversed. The 20 row totals are aggregates
  and must be excluded when summing individual cells.
- The temperature CSV retains the workbook copying error at Haltenbank.
  The upper sea-floor temperature is 19 °C in the extraction and 9 °C in C.12.

### Unidentified sources for maintainer decision

These four CSVs lack evidence of the exact API edition and table used for
extraction. The sidecar separates draft candidates from comparison references.
Keep the original citation fields for edition and locator empty until confirmed.

| CSV | Comparison evidence | Decision needed |
| --- | --- | --- |
| `api_rp2met_gom_extremes_by_region.csv` | [API Bulletin 2INT-MET, May 2007](https://law.resource.org/pub/us/cfr/ibr/002/api.2int-met.2007.pdf), Tables 4.5.3-1A and 4.5.4-1A, partial match | Identify all regional and seasonal tables and check the identical eastern and western groups. |
| `api_rp2met_hurricane_gom_extremes.csv` | [BSEE workshop, January 2014](https://www.bsee.gov/sites/bsee.gov/files/bsee-interim-document/reports/7-structures-ferrel-zwerneman.pdf), Table C.23 | Confirm the western Gulf attribution and check the current rows that repeat wave values. |
| `api_rp2met_us_zone_100yr_waves.csv` | [API RP 2MET, second edition][api2], Table J.1 | Check the zone 17 storm tide range and the zone 20 basis. |
| `api_rp2met_us_zone_100yr_winds.csv` | [API RP 2MET, second edition][api2], Table J.2 | Both wind speeds match for all 15 zones. Confirm the extraction edition or accept this citation. |

[api2]: https://www.dinmedia.de/en/technical-rule/api-rp-2met/336082211

All eight records remain `NOT_EVALUATED` pending maintainer review.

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

## TABS near-surface currents (`ndbc_tabs_current_monthly.csv`)

Monthly p50/p90 of current speed at 2 m depth for TABS buoys 42049, 42050 and 42051
(upper Texas-Louisiana shelf, 2010-2021), kept at 6 decimals. Source: TABS buoys (Texas
A&M GERG for the Texas General Land Office), distributed by the NOAA NDBC historical ADCP
archive, <https://www.ndbc.noaa.gov/data/historical/adcp/>, retrieved 24 December 2026.

**Permission to publish the derived percentiles is assumed.** The terms for
the 33 NDBC files remain unconfirmed. This repository includes monthly
statistics calculated here and a file manifest. It does not distribute the
raw observations or claim that the files are in the public domain.

Sources checked on 1 January 2027

- [Texas A&M GERG](https://gerg.tamu.edu/research/ocean-observing/index.html)
  describes public access to current and historical TABS data.
- GCOOS lists CC0 in
  the `license` field for [42049](https://erddap.gcoos.org/erddap/tabledap/wmo_42049.html),
  [42050](https://erddap2.gcoos.org/erddap/info/wmo_42050/index.html) and
  [42051](https://erddap2.gcoos.org/erddap/info/wmo_42051/index.html).
  Each record names TABS and the Texas General Land Office as contributors.
  These records describe the GCOOS datasets. They do not establish the terms
  for the NDBC archive files used here.
- The [National Weather Service notice](https://www.weather.gov/disclaimer)
  allows reuse subject to exceptions and conditions. These percentiles are
  independent calculations and imply no NOAA endorsement.

`ndbc_tabs_current_manifest.csv` lists each file with its
URL and sha256. Rebuild with `python3 reports/gtm/build_tabs_current_monthly.py
<download-dir>`; it writes nothing unless the files found match the manifest by name and
sha256 (pass `--refresh` to accept a new file set). Only these three upper-coast buoys were
chosen; TABS buoys 42044, 42045 and 42048 are in the archive but were not processed. Buoy
42043 is left out: its January 2011 data hold multi-day runs of 1.3 m/s and more, peaking
at 2.30 m/s, that look like a sensor fault. The files carry no QC flags, and no other
reading is screened: readings up to 6.7 m/s remain, including runs of several hours (42050:
9.5 h to 5.25 m/s on 21 August 2010; 42051: 8 h to 4.56 m/s on 21 December 2012). Dropping readings above 2.5 m/s
moves no monthly mean in the report by more than 0.002 m/s.
