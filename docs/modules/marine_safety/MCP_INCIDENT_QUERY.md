# `marine_incident_query` MCP tool

Function: `worldenergydata.marine_safety.incident_query_mcp.mcp_tool(payload)`.
Issue: [#2382](https://github.com/vamseeachanta/worldenergydata/issues/2382).

The tool counts marine casualties per year and incident type for one source between two
years, with optional vessel type, incident type and region filters, and returns up to 50
records (newest first). It reads a held snapshot only. It makes no network call and never
reads the built-in synthetic records (#2344).

## Inputs

| Field | Type | Meaning |
|---|---|---|
| `source` | `maib`, `ntsb`, `uscg`, `tsb` | Investigating authority; a source not held in the snapshot is refused |
| `start_year`, `end_year` | integer (yr) | Inclusive years; outside the held years for the source is refused with the held range |
| `vessel_type` | code | `tanker`, `fishing`, `passenger`, `bulk_carrier`, `general_cargo`, `container`, `offshore`, `tug`, `other` |
| `incident_type` | code | `collision`, `grounding`, `fire`, `flooding`, `capsizing`, `man_overboard`, `personnel_injury`, `machinery_failure`, `structural`, `explosion`, `other` |
| `region` | code; refused for `maib` | `north_sea`, `atlantic`, `mediterranean`, `pacific`, `indian_ocean`, `gulf_of_mexico`, `arctic`, `other` |

Every refusal is a `McpInputError` whose `field` names the payload field.

## Output

`total`, `count_by_year` (every year of the range, zeros included), `count_by_year_and_type`,
`records` (source id, date, vessel type, incident type, region, source address),
`records_truncated`, `notes` (rows read, not parsed and undated) and `source` (publisher,
address, retrieval date, licence, the attribution line the licence requires, raw-file
SHA-256, snapshot SHA-256 and held years).

## Snapshot

`data/modules/marine_safety/mcp/marine_incident_snapshot.csv` plus a `.json` sidecar, written
by `scripts/mcp/build_marine_incident_snapshot.py` from downloaded source files.

| Held | Value |
|---|---|
| Source | MAIB Data Portal, <https://maps.dft.gov.uk/maib-data-portal/web-pages/index.html> |
| Files | `occurrences.csv` (9,063 rows) and `vessels.csv` (9,830 rows) |
| Retrieved | 19 December 2026 |
| Licence | Open Government Licence v3.0, attribution in every result |
| Occurrences | 9,042, dated 1 January 2020 to 1 May 2026 |
| Left out | 21 dated before the reporting period MAIB states (1 January 2020 to 14 May 2026) |

2026 is part of a year. MAIB republishes twice a year and may revise earlier occurrences.
TSB, NTSB and USCG are not held, and the tool refuses them. TSB refuses automated
downloads: save its occurrence and vessel files in a browser, then run the builder.

To refresh, download the two MAIB files and run:

```bash
uv run python scripts/mcp/build_marine_incident_snapshot.py \
    --output-dir data/modules/marine_safety/mcp \
    --maib-occurrences occurrences.csv --maib-vessels vessels.csv \
    --maib-address https://maps.dft.gov.uk/maib-data-portal/csv-files/occurrences.csv \
    --maib-retrieved YYYY-MM-DD
```

The build writes every source it is given and nothing else, so give all held sources
together. It stops if a MAIB file loses a column it reads, or holds a main event or ship
type that is not mapped yet.

### How MAIB codes are counted

| MAIB main event | Code |
|---|---|
| Collision; Contact | `collision` |
| Accident to person(s) | `personnel_injury` (MAIB does not separate people overboard) |
| Damage / Loss Of Equipment; loss of propulsion, directional control or electrical power | `machinery_failure` |
| Hull Failure | `structural` |
| Loss Of Containment; Heavy Weather Damage; Non-accidental Event; Missing; blank | `other` |

Groundings, fires, explosions, floodings and capsizings keep their names. The vessel type is
that of the first vessel listed. Ro-ro and refrigerated cargo ships are `general_cargo`.
Service craft (such as dredgers and rescue boats) and recreational craft are `other`.

The tool refuses a snapshot whose CSV SHA-256 differs from the sidecar, whose sidecar does not
record `data_kind: live`, or that holds any id of the built-in synthetic set. Each source must have a nonblank address,
a valid retrieval date and the expected publisher, licence and attribution.
The tool checks incident dates and matches the record count and year range
against the CSV before answering, so a wider sidecar cannot imply zero incidents
in a year outside the snapshot. The builder refuses rows that were read but not parsed unless `--accept-unparsed` is given; the count is
then reported in every result. Vessel types come only from each source's linked vessel file
(`--maib-vessels`, `--tsb-vessels`); without one, every record of that source is `other` and a
`vessel_type` filter for that source is refused rather than answered with zero counts.

| Source | Licence | Builder support |
|---|---|---|
| MAIB (UK) | Open Government Licence v3.0 | occurrences CSV via `MAIBImporter` |
| TSB (Canada) | Open Government Licence - Canada | occurrence CSV via `TSBImporter` |
| NTSB (US) | US Government work, public domain | none yet: no `CrossDatabaseAnalyzer` importer |
| USCG (US) | US Government work, public domain | none yet: no `CrossDatabaseAnalyzer` importer |

The code lists are the `cross_database` normalisation. The mapping from each source
classification is approximate. Version 1.1.0 corrected the MAIB mapping: accidents to
persons were counted as `man_overboard`, tankers, bulk carriers and container ships as
`general_cargo`, and places outside the listed states as `north_sea`. Two importer defects were fixed with this tool: the TSB
importer took the incident type from the occurrence class, so every `Accident` became a
collision; the MAIB importer dropped rows with missing trailing fields.

## Parity fixture

`tests/fixtures/mcp/marine_incident_query.json` is built from the invented sample rows in
`tests/fixtures/marine_safety/` (labelled `TEST FIXTURE` in the output). It checks the
calculation path only and is not source data.
