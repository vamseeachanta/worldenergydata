# Equipment failure table and the HSE report appendix

## Summary

The equipment failure table maps public incident records to seven equipment
classes, a failure mode and, only where the source states it, a failure
mechanism. A report generator reads the table for the equipment class of the
report in hand and fills the standard "HSE and safety" appendix: data used,
incident history, counts by failure mode, two or three cited public cases and
the lessons for the design.

## Revision history

| Revision | Date | Change and reason |
|---|---|---|
| Initial | 2026-11-12 | Table, case register and appendix generator added so each engineering report can carry a cited HSE and safety appendix. |
| [#1930](https://github.com/vamseeachanta/worldenergydata/issues/1930) | 2026-12-18 | Loader for the PHMSA incident files of all four pipeline systems, with the item involved and a per-system summary. The agency files still need a browser download, so the coverage below is unchanged. |
| [#1931](https://github.com/vamseeachanta/worldenergydata/issues/1931) | 2026-12-19 | `report_url` column, filled from the [investigation report index](investigation-report-index.md) with `build --report-matches`, so a BSEE row typed only by event links to the report that states its cause. |
| [#1934](https://github.com/vamseeachanta/worldenergydata/issues/1934) | 2026-12-19 | `section --alerts` lists the BSEE safety alerts whose title names the equipment, from the [safety alert index](safety-alert-index.md). |
| [llm-wiki #1116](https://github.com/vamseeachanta/llm-wiki/issues/1116) | 2026-12-19 | Stored offshore table, so an appendix can be generated without a download, and the appendices of the code variation report. |

## Scope and limits

- Inputs are public data only. Operators, contractors and facilities are not
  named; records are identified by date and area block.
- A mechanism is recorded on two bases only: `source_coded` (an agency-coded
  cause field) and `investigation_stated` (the cited investigation report).
  Nothing is inferred from an event type. A riser disconnect is not fatigue and
  a mooring failure in a storm is not overload unless the source says so.
- The BSEE incident-investigation file gives an event type and no cause, so all
  of its rows carry `not_stated`. Its counts are a lower bound for an equipment
  class: an event typed only as a cost or injury category does not name the
  equipment.
- The case register stores links and page-referenced paraphrase. It stores no
  report text, in line with the [HSE source registry](source-registry.md).

## Vocabulary

Defined in `worldenergydata.safety_analysis.equipment.taxonomy`.

| Equipment class | Key |
|---|---|
| Risers (SCR, SLWR, flexible, drilling and production) | `riser` |
| Mooring lines and station keeping | `mooring_line` |
| Pipelines | `pipeline` |
| Jack-ups and liftboats | `jack_up` |
| Lifting and rigging | `lifting_rigging` |
| Wellheads and conductors | `wellhead_conductor` |
| Topsides process (FPSO and other facilities) | `fpso_topsides` |

A riser subclass (`scr`, `slwr`, `flexible`, `drilling_riser`,
`production_riser`, `flowline_jumper`) is set only when the source names the
riser type. Failure modes and mechanisms are listed in the module; the
mechanism list includes fatigue, vortex-induced vibration, corrosion, overload,
installation or fabrication error and incorrect operation (human factors).

## Table columns

`equipment_class`, `equipment_subclass`, `source_id`, `source_record_id`,
`date`, `location`, `event_text`, `failure_modes` (joined with `;`),
`mechanism`, `mechanism_basis`, `mechanism_source_text`, `fatality`, `injury`,
`pollution`, `classification_rule`, `source_url`, `retrieved`,
`item_involved`, `item_source_text`, `report_url`.

One row is one incident in one equipment class. An incident that names two
classes gives two rows. `classification_rule` holds the rule that produced the
row, and `source_url` with `retrieved` gives the citation for any count.
`report_url` holds the BSEE investigation report(s) matched to a BSEE row by the
[report index](investigation-report-index.md), joined with ` ; ` when there are
several; it is empty for other sources and when `build` runs without
`--report-matches`. A table written before the column existed still reads.
`pollution` marks a BSEE pollution event or a hazardous liquid release; the gas
files have no pollution field, so their rows leave it false.

## Supported sources

| `source_id` | Source | Gives | Cause |
|---|---|---|---|
| `bsee_incident_investigations` | BSEE Incident Investigations raw data, `mv_acc_investigations.txt` | Class and failure mode from `ACCIDENT_TYPE` | Not stated |
| `phmsa_hazardous_liquid` | PHMSA hazardous liquid accident reports, 2010 to present | Pipeline class; release, fire, explosion; item involved | Coded cause category and subcategory |
| `phmsa_gas_transmission_gathering` | PHMSA gas transmission, gathering and underground storage incident reports, 2010 to present | As above | As above |
| `phmsa_gas_distribution` | PHMSA gas distribution incident reports, 2010 to present | As above | As above |
| `phmsa_lng` | PHMSA LNG facility incident reports, 2011 to present | As above | As above |

A new source needs a classifier function in `classify.py`, an entry in
`CLASSIFIERS` and tests.

The BSEE input is delimited text. The delimiter (tab, comma or pipe) is read from
the header line, so the tab-separated agency exports and the comma-separated
curated export both load. A file without the columns its classifier needs is
refused. One file per source is supported; join the files of one source first.
Resolve repeated incident identifiers before building the table. A duplicate
within a source stops the build.

## PHMSA incident files

The agency site refuses automated clients (HTTP 403, last checked 2026-12-18),
so a person downloads the files in a browser.

1. Open the [PHMSA data page](https://www.phmsa.dot.gov/data-and-statistics/pipeline/distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data)
   and download the flagged incident files (one ZIP), or the four incident files
   dated 2010 (LNG: 2011) to present.
2. Put them, unopened, in `<output root>/phmsa_pipeline_incidents/manual/`.
   This folder is external storage; the files never go into git.
3. List them, then build the table:

```sh
python -m worldenergydata.safety_analysis.equipment phmsa-sources \
  --folder <output root>/phmsa_pipeline_incidents/manual --out sources.json
python -m worldenergydata.safety_analysis.equipment build \
  --sources sources.json --out-dir out/
```

`phmsa-sources` records the URL, the retrieval time (UTC) and the SHA-256 of each
file, and stops if a system is missing or present twice. Give `--retrieved-utc`
when the download time is known; otherwise the file's modification time is used
and `retrieved_basis` says `file_modified_time`. `build` refuses a file whose
digest has changed. Workbooks, tab-separated text and ZIPs of either are read in
place. Files of the report forms before 2010 use other columns and cause lists;
they are listed as skipped.

### Field map

| Field | Hazardous liquid | Gas transmission and gathering | Gas distribution | LNG |
|---|---|---|---|---|
| Record, date | `REPORT_NUMBER`, `LOCAL_DATETIME` | same | same | same |
| Cause | `CAUSE`, `CAUSE_DETAILS` | same | same | same |
| Fire, explosion | `IGNITE_IND`, `EXPLODE_IND` | same | same | same |
| Deaths, injuries | `FATAL`, `INJURE` | same | same | same |
| Onshore or offshore | `ON_OFF_SHORE` | `ON_OFF_SHORE` | no column | no column |
| State | `ONSHORE_STATE_ABBREVIATION` | `ONSHORE_STATE_ABBREVIATION` | `LOCATION_STATE_ABBREVIATION` | `FACILITY_STATE` |
| Item involved | `ITEM_INVOLVED`, `OFF_AREA_ACCIDENT_TYPE` | same | `SYSTEM_PART_INVOLVED` | `ITEM_INVOLVED` |
| Release | every report | `UNINTENTIONAL_RELEASE` | `UNINTENTIONAL_RELEASE` | `UNINTENTIONAL_RELEASE` |

The names were checked on 2026-12-18 against public column listings of the four
2010-to-present (LNG: 2011) files made by third parties, not against a file
downloaded for this table. The loader therefore checks the real header on every
run: a missing cause, date or consequence column stops the build, and any other
missing column is listed under `missing_columns` in the summary.

- `equipment_subclass` is `onshore` or `offshore` where the file has the column.
  Gas distribution and LNG rows carry `not_stated`.
- `item_involved` is `pipe`, `weld`, `valve`, `riser`, `service_riser`, `other` or
  `not_stated`. An offshore pipeline riser is recorded from the item or from the
  offshore area (for example the splash zone of a riser). The agency's offshore
  pipeline category covers line pipe and risers together, so it never makes a
  riser by itself. `item_source_text` keeps the source wording.
- A gas or LNG incident can be reportable without a release, so a loss of
  containment is recorded only where the reported volume is above zero.
- A blank cause gives `not_stated`. A cause category the map does not name is kept
  as `other` and listed under `unmapped_causes`.

The summary JSON has a `phmsa_systems` list with the records, the date range and
the stated and blank causes of each system. `source_of_record` is true only for
an agency file. The curated export in
`data/modules/pipeline_safety/raw/kaggle_usdot_pipeline/` (hazardous liquid, 2010
to 2017) still loads, so older reports can be reproduced, but it is not the
pipeline source of record.

## Build and query

List the inputs in a JSON file; each keeps its URL and retrieval date.

```json
[
  {"source_id": "bsee_incident_investigations",
   "path": "IncInvRawData/mv_acc_investigations.txt",
   "url": "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
   "retrieved": "2026-11-12",
   "title": "BSEE Incident Investigations raw data"}
]
```

```sh
python -m worldenergydata.safety_analysis.equipment build \
  --sources sources.json --out-dir out/
```

This writes `equipment-failure-table.csv` and `equipment-failure-summary.json`
(coverage and counts by class). In Python:

```python
from worldenergydata.safety_analysis.equipment import build_table, query, summarise
rows, stats = build_table(sources)
summarise(query(rows, "mooring_line"))
```

## Coverage from the stored sources

The counts use the BSEE file read on 2026-12-19 (2,035 records, 1995-01-04 to
2026-09-28) and the curated PHMSA export downloaded on 2026-05-05 (2,795
records, 2010-01-01 to 2017-01-09).

| Equipment class | Records | Period | Records with a stated cause |
|---|---|---|---|
| Risers | 13 | 1999-10-22 to 2017-10-16 | 0 |
| Mooring lines and station keeping | 7 | 2004-08-26 to 2025-03-28 | 0 |
| Pipelines | 2,805 | 1997-02-02 to 2022-06-08 | 2,753 |
| Jack-ups and liftboats | 3 | 2002-10-03 to 2013-06-05 | 0 |
| Lifting and rigging | 343 | 1996-07-19 to 2026-09-19 | 0 |
| Wellheads and conductors | 79 | 1996-01-24 to 2024-01-18 | 0 |
| Topsides process | 4 | 1999-02-08 to 2012-02-10 | 0 |

A leg fracture or rig move alone does not identify a jack-up. A fracture counts as structural damage only when the text names a fractured component. Hydraulic fracturing and other frac operation wording is a well-stimulation operation, not a failure, and is ignored. A body part next to the fracture marks a worker's injury, unless equipment owns the part ("crane arm", "arm of the crane", "port leg"). On a named jack-up or liftboat a leg is the unit's leg in either word order ("leg fracture", "fractured leg", "fracture of the leg"), unless a person owns it ("his leg", "worker", "crew member"). No stored BSEE row mentions a fracture, so this rule changes no stored count. Topsides counts
require a fire, explosion or release together with a process description or
named process equipment. The four matching records name an atmospheric tank,
a gas compressor or a heater treater. Events without that evidence may still
contribute to another class.

Stated causes exist for pipelines only; 42 pipeline records are coded as unknown
by the agency and are not counted as stated. For the other classes the causes on
record are in investigation reports. The
[public case register](public-case-register.md) holds at least two cited cases
for each class.

## Stored offshore table

`data/modules/hse/equipment_failures/` holds 477 offshore records, so most
appendices need no download:

```sh
python -m worldenergydata.safety_analysis.equipment section \
  --dataset data/modules/hse/equipment_failures \
  --alerts data/modules/hse/safety_alerts/safety_alert_index.csv \
  --equipment-class lifting_rigging --design-links links.json --out appendix.md
```

| Source | Records read | Offshore records kept | Retrieved | Licence |
|---|---|---|---|---|
| BSEE Incident Investigations | 2,035 | 459 | 2026-12-19 | US federal government data |
| PHMSA hazardous liquid, 2010 to January 2017 | 2,795 | 18 | 2026-05-05 | CC0-1.0 |

- An incident that names two classes gives two records: the 459 BSEE rows come
  from 451 incidents.
- The 2,777 onshore pipeline records are left out, because they would hide the
  offshore history. The appendix states the number.
- `manifest.json` holds the address, retrieval date, licence, digest and counts.
  An edited table is refused.
- Refresh with `python scripts/hse/build_equipment_failure_dataset.py --raw-dir <empty folder>`.
  It stops if the BSEE column list changes. The test
  `test_live_bsee_file_still_has_the_expected_shape` checks the live file in the
  nightly run (`WED_NIGHTLY=1 pytest -m network` by hand).
- One event text named a facility; the name is withheld.
- There is no class for jacket structures. Gas pipelines and liquid pipelines
  after January 2017 are missing ([#1930](https://github.com/vamseeachanta/worldenergydata/issues/1930)).

The appendices of the report on code variation are in
[examples/code-variation](examples/code-variation/): pipelines (28 records) and
lifting and rigging (343 records).

## The HSE and safety appendix

```sh
python -m worldenergydata.safety_analysis.equipment section \
  --sources sources.json --equipment-class mooring_line \
  --design-links links.json --out mooring-hse-appendix.md
```

The appendix has six fixed subsections: Data used; Incident history; Failure
modes and stated causes; Illustrative public cases; Lessons for this design;
References for this appendix. Every number carries a reference with the
retrieval date. `links.json` maps each lesson (`"<case id>#<n>"`) to the report
section that answers it. The command exits 1 and lists the open items while a
lesson has no design response, the class has no records, or fewer than two
cases are on file; `--allow-open` is for drafts.

`--alerts data/modules/hse/safety_alerts/safety_alert_index.csv` adds, after the
references, the BSEE safety alerts whose title names the equipment. They are not
counted in the incident history.

Two gaps are handled separately; in both the appendix is generated with
`--allow-open`, and the text given with `--missing-data` names the missing data
and the issue raised for it.

- No record for the class. The appendix lists every data set read with zero
  records and states "Not established" under the failure modes.
- Fewer than two cases on file. The appendix shows the case on file, if there
  is one, with its lessons, then states "Not established: fewer than two
  investigated public cases are on file for this equipment." With no case, the
  lessons subsection states "Not established."

Where the class has records and only the second gap applies, the counts, the
period and the failure-mode table are printed as usual.

## Worked example

[Mooring appendix](examples/mooring-hse-appendix.md), generated from the data
above for a codenamed spread-moored floating production unit.

- Inputs: 2,032 BSEE records read on 2026-11-12; three cases from the register.
- Method: the rules in `classify.py` select 7 records whose event type names
  mooring or station keeping; the generator counts them by decade and failure
  mode and prints the three cases with their page references.
- The 7 records span 2004-08-26 to 2025-03-28, with 6 records in the loss of
  station or mooring failure category. No record states a cause. The three
  cited investigations state overload of a
  tendon bottom connector, hydrogen embrittlement of a chain link and fatigue
  of a chain link. Two of the three cases are in the data file with an event
  type that does not name mooring, so the count of 7 is a lower bound.

## Adding a case

Add an entry to
`packages/worldenergydata-safety_analysis/src/worldenergydata/safety_analysis/equipment/data/public_cases.yml`.
Each statement is an original paraphrase of at most 60 words with the page that
supports it. A mechanism other than `not_stated` needs a cause statement. Give
`area_block` as the incident data set writes it, so the appendix can check
whether the case is among the counted records. The
loader rejects quoted report text, unknown terms and non-https links.

A factor the report rules out goes under `ruled_out`, never under
`cause_statements`. Where the direct file address of a report carries a company
name, `url` is the regulator's listing page; the title (block and date) and the
`sha256` of the file read identify the report.
