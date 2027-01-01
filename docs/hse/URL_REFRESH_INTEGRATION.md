# BSEE safety data refresh

Use the investigation archive for events and the operator INC table for violation
counts. A paid amount requires a separate transcription of a civil penalty summary.
The importers never infer a payment from the number of violations.

## Public data sources

The archive layouts and classification counts below come from the earlier
2026-12-29 refresh. The latest check confirmed the investigation listing
and paid summary. Both live ZIP downloads were unavailable for rechecking.

| Source | Importer | Input |
|---|---|---|
| [Incident investigations](https://www.data.bsee.gov/Other/DataTables/IncidentInvestigations.aspx) | `BSEEIncidentsImporterURL` | [IncInvRawData.zip](https://www.data.bsee.gov/Other/Files/IncInvRawData.zip), member `mv_acc_investigations.txt` |
| Incidents of Non-Compliance (INCs) | `BSEEPenaltiesImporterURL` | [INCSRawData.zip](https://www.data.bsee.gov/Company/Files/INCSRawData.zip), member `mv_incs_by_oper.txt` |
| [Civil Penalties Program](https://www.bsee.gov/what-we-do/safety-enforcement/civil-penalties-program) | `BSEEPenaltiesImporterURL` with `paid_summary_csv` | Local CSV transcribed from a paid summary |
| [Offshore incident totals](https://www.bsee.gov/stats-facts/offshore-incident-statistics) | `BSEEStatisticsImporterURL.fetch_public_totals()` | [Incident statistics refresh](incident-statistics.md) |

The public statistics page provides totals across operators. Categories can overlap.
Use `BSEEStatisticsImporterURL.fetch_public_totals()` or the recorded
[annual counts](incident-statistics.md). The operator-level ZIP importer has
no verified live feed.

The legacy CSV importer checks every normalized count, including records saved
before conversion errors were tracked. Each optional count can be absent,
`None`, or a nonnegative Python or NumPy integer. A conversion error recorded
in `_invalid_counts` still rejects the row when the count itself is missing.

[BSEE raw data portal](https://www.data.bsee.gov/Main/RawData.aspx)

## Repeat imports

The URL importers use `BSEEWebScraper` and `ArchiveProcessor` to read a single
Windows-1252, comma-separated table in memory. They check headers and row widths,
strip surrounding whitespace and preserve leading zeros and source order.
The `use_optimized` flag is retained for compatibility. Both settings use the
same reader for these archives.

The investigation file reader uses the same encoding. The MC 300 label
contains byte `0x96`, which Windows-1252 reads as an en dash. The URL importer
keeps the earlier Latin-1 representation of the source bytes for ID generation
so that fixing the punctuation leaves existing IDs intact. The extracted-file
reader still uses row indexes for IDs.

The tables have no permanent row identifier. The URL importers derive an ID
from the following fields. Inserting a row, reordering the file or changing
an investigation's status leaves the other IDs unchanged.

- Investigations use date, military time, lease, area/block, accident type and
  panel/district. A lease can be blank. An unparseable time defaults to
  midnight. The original time text still contributes to the ID.
- INCs use the full date and time as supplied, region, operator code and
  category. Each positive count produces a warning, component shut-in or
  facility shut-in record. The count appears in the description. Regional
  tables in the same ZIP are excluded to avoid recounting those violations.

`BaseImporter` skips IDs already present. It does not update a changed count
or status. An edit to an identifying field can produce a new ID. Reconcile
earlier row-number IDs before using these importers with a database populated
by an earlier version. The import does not migrate old IDs or correct
classifications already stored under the same ID.

## Investigation classifications

Both readers require the `ACCIDENT_TYPE` column. Each mapper accepts a single
line of text with a word or code beginning with two letters that may have
digits between them. Control characters, missing-value markers, flags and
non-text values are invalid. The [MP 299 report](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/forms/060214-pdf.pdf)
uses `H2S`. That label alone leaves both fields unknown.

Categories are case-insensitive. Hyphens and en dashes can separate them
with or without spaces, as in `FATALITY-USCG jurisdiction`. The mapper
recognizes parenthesized day ranges and compact forms such as `LTA>3days`.
The [SM 106 report](https://www.bsee.gov/sites/bsee.gov/files/reports/safety/sm-106-apache-22-aug-2012.pdf)
lists RW/JT and adds the lost-time description. Lost time takes precedence.

The first matching row wins, regardless of the order of the source categories.
These are inferred classifications. `unknown` means the label does not establish
that field. It does not rule out an injury.

| BSEE category | Incident type | Severity |
|---|---|---|
| Fatality | injury | fatality |
| LTA | injury | lost_time |
| RW/JT | injury | recordable |
| Injury, Other Injury or Required Evacuation | injury | unknown |
| Spill, Pollution, Gas Release, H2S Release or Release of H2S | spill | unknown |
| Explicit equipment or component failure, including breakage or collapse | equipment_failure | unknown |
| Other events, including Fire or Crane alone | unknown | unknown |

Both readers look for explicit release phrases within a description, including
`Underwater gas release` and `Loss well control/H2S release`. They ignore
negated phrases such as `No gas release`. The [VR 122 report](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/data-type/090527-pdf.pdf)
describes an uncontrolled subsea release. The [ST 52 report](https://www.bsee.gov/sites/bsee.gov/files/2026-05/ST%2052%20Arena%2014-Mar-2026.pdf)
links a gas release to a shutdown, fire and muster. The [WD 29](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/inspection-and-enforcement/060331-pdf.pdf)
and [SS 114](https://www.bsee.gov/sites/bsee.gov/files/reports/safety/050725-pdf.pdf)
reports document crane failures.

The equipment rule pairs a component with a failure or break at the end of
a category. It covers the disabled drawworks at [MC 20](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/data-type/090501-pdf.pdf),
the failed quill shaft at [EI 100](https://www.bsee.gov/sites/bsee.gov/files/reports/divisions/050403-pdf.pdf)
and the broken crane fast line at [SP 62](https://www.bsee.gov/sites/bsee.gov/files/reports/safety/050317-pdf.pdf).
It also recognizes parted casing, piping or slings, ruptures, and equipment
collapse. The [HI 193 report](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/inspection-and-enforcement/060623-pdf.pdf)
describes the broken derrick legs. The [MI 604 entry](https://www.bsee.gov/sites/bsee.gov/files/incident-summaries/presentations/finalocs97.pdf#page=112)
identifies a failed weld behind the `Structural failure` label.
The type describes what failed. Use the investigation report to establish
the cause. A crane mention, structural damage, a negated failure or a
procedural omission alone leaves the type unknown.

Both readers classified the 2,036 investigations in the 2026-12-29 archive
as **735 injuries, 460 spills, 33 equipment failures and 808 unknown types**.
Of 40 labels containing `Gas Release`, 37 mapped to spill and three to injury.
Of 30 labels containing the word `failure`, 20 mapped to equipment failure,
six to spill and four to injury. Another 13 described breakage or collapse
without that word. Severity stayed unknown for all 33 equipment failures.

The [GC 859 report](https://www.bsee.gov/sites/bsee.gov/files/gc-859-anadarko-10-feb-2017.pdf)
records the evacuation of an injured worker. [30 CFR 250.188(a)(2)](https://www.govinfo.gov/content/pkg/CFR-2024-title30-vol2/xml/CFR-2024-title30-vol2-sec250-188.xml)
covers evacuation of injured personnel. `Required Evacuation` alone leaves
severity unknown. `Platform Evacuation` alone leaves both fields unknown.

The [KC 291 report](https://www.bsee.gov/sites/bsee.gov/files/2026-11/KC%20291%20BP%20Exploration%20%26%20Production%2003-AUG-2026.pdf)
marks both evacuation and more than three days of lost time. The investigation
listing also pairs LTA with Crane at GC 768 and Other Lifting Device at EI 320.
All three map to `injury` and `lost_time`. The [WC 498 report](https://www.bsee.gov/sites/bsee.gov/files/2026-07/WC%20498%20B%20White%20Fleet%2002-May-2026_0.pdf)
marks RW/JT after a hand injury. Restricted work or job transfer meets
[OSHA's recording criteria](https://www.osha.gov/laws-regs/regulations/standardnumber/1904/1904.7).
The [MP 298 report](https://www.bsee.gov/sites/bsee.gov/files/2026-07/MP%20298%20Cantium%2024-May-26.pdf)
describes a fire without personnel injuries. The [HI A119 report](https://www.bsee.gov/sites/bsee.gov/files/reports/safety/hi-a-119-bp-17-jan-2013.pdf)
identifies a spill.

Existing databases that enforce native enums must allow `unknown` in both
`incident_type_enum` and `severity_enum` before refreshing investigations.

## Paid summaries

Pass a UTF-8 CSV path to read payments without downloading the INC archive.
Use the case number and violation date from the source. The repository's
severity label must be supplied separately. The [FY 2025 paid summary](https://www.bsee.gov/sites/bsee.gov/files/2026-03/Fiscal%20Year%202025%20CP%20Paid%20and%20Closed%20Report%20FINAL.pdf)
shows the separate case, payment and date fields.

```csv
incident_id,incident_date,operator_name,severity,penalty_amount,penalty_status
```

Include each required header above exactly once. All headers, including
optional ones, must be nonblank and unique after trimming. Each nonempty
record must have the same number of cells as the header. The reader checks
the original CSV header before assigning names to payment values. Quoting
a repeated `penalty_amount` or `incident_id` header still rejects the entire
file before any database write.

Supply a nonblank case ID, a date in `YYYY-MM-DD` format with optional
`HH:MM:SS`, a nonblank operator, a valid severity, a finite nonnegative dollar
amount and status `paid`. The reader trims the case ID and keeps leading zeros.
It compares normalized records within the CSV and against stored cases before
the first write. A conflict rejects the entire summary. An equivalent repeat
is counted as a duplicate.

```python
from pathlib import Path
from worldenergydata.hse.importers.bsee_penalties_importer_url import BSEEPenaltiesImporterURL

# Use an existing SQLAlchemy session.
payments = BSEEPenaltiesImporterURL(session, paid_summary_csv=Path("paid.csv"))
stats = payments.import_data()
```

## Usage Examples

### Basic Usage (URL-Based Importer)

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from worldenergydata.hse.database.models import Base
from worldenergydata.hse.importers.bsee_incidents_importer_url import BSEEIncidentsImporterURL

# Setup database
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)
session = Session()

# Import from public BSEE URL
importer = BSEEIncidentsImporterURL(session, use_optimized=True)
stats = importer.import_data()

print(f"Imported: {stats['imported_count']} records")
print(f"Skipped (duplicates): {stats['skipped_count']} records")
print(f"Total processed: {stats['total_records']} records")
```

### Switching Between CSV and URL Sources

```python
# Option 1: Use CSV-based importer
from worldenergydata.hse.importers.bsee_incidents_importer import BSEEIncidentsImporter

csv_importer = BSEEIncidentsImporter(session, csv_file_path='data/incidents.csv')
csv_stats = csv_importer.import_data()

# Option 2: Use URL-based importer
from worldenergydata.hse.importers.bsee_incidents_importer_url import BSEEIncidentsImporterURL

url_importer = BSEEIncidentsImporterURL(session)
url_stats = url_importer.import_data()

# Use separate databases for comparisons unless both inputs share the same IDs.
```

### Configuration-Driven Approach

```python
import os
from worldenergydata.hse.importers.bsee_incidents_importer import BSEEIncidentsImporter
from worldenergydata.hse.importers.bsee_incidents_importer_url import BSEEIncidentsImporterURL

# Use environment variable to switch sources
USE_URL_REFRESH = os.getenv('HSE_USE_URL_REFRESH', 'false').lower() == 'true'

if USE_URL_REFRESH:
    importer = BSEEIncidentsImporterURL(session)
else:
    importer = BSEEIncidentsImporter(session, csv_file_path='data/incidents.csv')

stats = importer.import_data()
```

### Factory Pattern (Advanced)

```python
class ImporterFactory:
    """Factory for creating appropriate importer based on source type."""

    @staticmethod
    def create_incidents_importer(session, source='url', **kwargs):
        """
        Create incidents importer.

        Args:
            session: SQLAlchemy session
            source: 'url' or 'csv'
            **kwargs: Additional arguments (csv_file_path for CSV, use_optimized for URL)
        """
        if source == 'url':
            return BSEEIncidentsImporterURL(
                session,
                use_optimized=kwargs.get('use_optimized', True)
            )
        else:
            return BSEEIncidentsImporter(
                session,
                csv_file_path=kwargs.get('csv_file_path')
            )

# Usage
importer = ImporterFactory.create_incidents_importer(
    session,
    source='url',
    use_optimized=True
)
stats = importer.import_data()
```

## Checking a refresh

Use a fresh importer for each run. Inspect `total_records`, `imported_count`,
`skipped_count` and `error_count`. Review `validation_errors` for rejected rows.
An unavailable download, a missing primary member or missing required columns
raises `ValueError`. A valid header-only archive returns no records. An empty
paid summary raises `ValueError`.

The offline tests use small ZIP fixtures, simulated HTTP and SQLite. Run them with

```sh
python -m pytest tests/unit/hse/importers/test_bsee_importers_url_integration.py tests/unit/hse/importers/test_bsee_archive_refresh.py
```

## Continual improvement

Check the identity fields against future BSEE layouts. If BSEE publishes
permanent identifiers, plan a migration that preserves links to stored records.
