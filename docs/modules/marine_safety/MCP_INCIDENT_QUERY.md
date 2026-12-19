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
| `incident_type` | code | `collision`, `grounding`, `fire`, `flooding`, `capsizing`, `man_overboard`, `machinery_failure`, `structural`, `explosion`, `other` |
| `region` | code | `north_sea`, `atlantic`, `mediterranean`, `pacific`, `indian_ocean`, `gulf_of_mexico`, `arctic`, `other` |

Every refusal is a `McpInputError` whose `field` names the payload field.

## Output

`total`, `count_by_year` (every year of the range, zeros included), `count_by_year_and_type`,
`records` (source id, date, vessel type, incident type, region, source address),
`records_truncated`, `notes` (rows read, not parsed and undated) and `source` (publisher,
address, retrieval date, licence, the attribution line the licence requires, raw-file
SHA-256, snapshot SHA-256 and held years).

## Snapshot

`data/modules/marine_safety/mcp/marine_incident_snapshot.csv` plus a `.json` sidecar, written
by `scripts/mcp/build_marine_incident_snapshot.py` from source files downloaded by hand.
The snapshot is not yet held in the repository: the MAIB and TSB download pages are not
reachable from the build session, so the tool raises `SnapshotUnavailableError` until the
snapshot is built.

The tool refuses a snapshot whose CSV SHA-256 differs from the sidecar, whose sidecar does not
record `data_kind: live`, or that holds any id of the built-in synthetic set. The builder
refuses rows that were read but not parsed unless `--accept-unparsed` is given; the count is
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
classification is approximate. Two importer defects were fixed with this tool: the TSB
importer took the incident type from the occurrence class, so every `Accident` became a
collision; the MAIB importer dropped rows with missing trailing fields.

## Parity fixture

`tests/fixtures/mcp/marine_incident_query.json` is built from the invented sample rows in
`tests/fixtures/marine_safety/` (labelled `TEST FIXTURE` in the output). It checks the
calculation path only and is not source data.
