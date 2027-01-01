# Drilling riser CSV validation

The component loader rejects records whose field count differs from the header,
ambiguous column labels, missing provenance, blank, padded or repeated IDs,
and IDs containing Unicode format characters.
Validation completes before a DataFrame is cached. This protects field alignment
and identity lookup; it does not establish engineering suitability of the data.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 1 | 2026-10-19 | Document header and identity rejection, with a reproducible example to prevent ambiguous catalog lookups. |
| 2 | 2026-10-20 | Preserve literal ID strings, locate blank IDs by physical CSV line, and remove temporary example files automatically. |
| 3 | 2026-10-21 | Reject padded IDs and locate missing provenance by physical CSV line so ambiguous or incomplete records can be corrected. |
| 4 | 2026-10-21 | Reject Unicode format characters in IDs to prevent invisible or directional formatting from creating ambiguous lookups. |
| 5 | 2026-12-19 | Correct the weight in water of 19 components without buoyancy, and check it against steel (#2298). |
| 6 | 2026-12-24 | Add the `rcd` component type and two generic riser-integrated rotating control devices (21 in and 18-3/4 in) with numeric fields blank until a public spec sheet is cited (#698). |
| 7 | 2026-12-24 | Add the `aid` and `flow_spool` component types and four generic MPD rows (an annular isolation device and a flow spool for 21 in and 18-3/4 in risers), cited to API RP 92S, with numeric fields blank until a public spec sheet is cited (#698). |
| 8 | 2026-12-24 | Add two generic intermediate flex joints (`FJ-INT-21`, `FJ-INT-18.75`), typed `flex_joint` with `POSITION` `intermediate`, cited to API Spec 16F, with numeric fields blank until a public spec sheet is cited (#698). |
| 9 | 2026-12-25 | Add the `termination_joint` and `keel_joint` component types and four generic rows (`TERM-21`, `TERM-18.75`, `KEEL-21`, `KEEL-18.75`), cited to API RP 16Q (2nd edition, April 2017, with Addendum 1 2023 and Addendum 2 2024), with numeric fields blank until a public spec sheet is cited (#698). |
| 10 | 2026-12-25 | Add seven generic pup-joint length variants (`RJ-21-10/20/25-PUP`, `RJ-18.75-10/20/25/40-PUP`), weights pro rata by length from the 50 ft pups (#2707). Re-cite every row that cited the withdrawn API Spec 16R alone to API Spec 16F (2nd edition), which absorbed the riser coupling requirements when API withdrew 16R on 1 May 2018. Pin the 36 #1046 records by their raw bytes, commas included, so a moved comma is caught. No number changes. |
| 11 | 2026-12-25 | Correct the citation of the four rows of revision 9 to API RP 16Q, a recommended practice (API 2025 catalogue: RP 16Q, 2nd edition, April 2017, product G16Q02). Mark their termination and keel joint descriptions as an assumed generic description, since the 16Q clause was not checked, and the flanged connection as a generic assumption. No number changes. |
| 12 | 2026-12-26 | Re-cite the 15 rows that still named the withdrawn API Spec 16R beside another document (#2826). The 12 riser joints cite API Spec 16F alone, since 16F is a Specification and `API STD 16F` named the wrong document type. The 3 LMRP rows cite `API 16A / API 53`, as the BOP rows do: API Spec 16A covers drill-through equipment, including the hydraulic connector that latches the LMRP (assumed; the 16A clause was not checked). The provenance test now refuses `16R` as a whole token in any spelling (API Spec 16RCD stays allowed) and refuses `STD 16F`. No number changes. |

## Input contract and method

The packaged `drilling_riser_components.csv` is the canonical catalog.
Issue #1046 requires consistent row widths, stable unique component IDs, semantic anchors
for each component type, and populated `DATA_SOURCE` and `NOTES`.
The delimiter repair was merged in PR #1157.

The [loader](../src/worldenergydata/vessel_fleet/loaders/drilling_riser_loader.py)
reads a single UTF-8 snapshot (a byte-order mark is accepted), then:

1. Parses the header with the strict CSV reader and rejects duplicate or blank
   column names before pandas can rename them.
2. Counts logical CSV fields, respecting quoted commas and newlines. Each record
   must have the header's field count. Width errors give the physical start line,
   expected count and actual count. Only empty physical lines are skipped.
3. Parses the same snapshot with pandas, preserving literal ID strings, and
   checks the required query columns and populated `DATA_SOURCE` and `NOTES`.
   Missing provenance errors give each affected record's physical start line.
4. Checks `COMPONENT_ID` strings for blank, padded or repeated values and Unicode
   format characters (category `Cf`, including zero-width spaces and byte-order
   marks inside a field). Format-character errors give every affected record's
   physical start line. Blank-ID and padding errors give the physical start
   line, including after quoted newlines or empty physical lines. IDs with
   leading or trailing whitespace
   are rejected rather than trimmed. Repeated IDs are rejected before
   `get_by_id` can choose a first match.
5. Caches the frame only after all checks pass. A failed load can be retried after
   the input is corrected.

IDs with leading or trailing whitespace are rejected, even without another ID
that would collide after trimming. Column names and valid IDs are compared
exactly; validation does not trim, rename or otherwise normalize them.
Optional engineering cells may remain empty.
IDs `1` and `01` remain distinct strings; `NA` is a populated ID. Other columns
retain pandas' default numeric and missing-value parsing.
Pandas missing-value tokens such as `NA` in `DATA_SOURCE` or `NOTES` are
therefore treated as missing provenance.
A missing file retains the existing behavior of returning an empty frame.

## Weight in water

Nineteen riser and telescopic joints without buoyancy carried 17 to 22 % of their weight in air as
weight in water. Steel keeps about 87 % in seawater. Their `WEIGHT_WATER_KIPS` is now calculated:

`weight in water = weight in air x (1 - 1025 / 7850)`

The densities are seawater 1,025 kg/m3 and steel 7,850 kg/m3. `NOTES` marks each calculated value.
`quality/rig_consistency.py` reports any component without buoyancy outside 80 to 90 %.

The weights in air still have no manufacturer's document. The joints with buoyancy have the same weight in
air as the bare joint, so that figure leaves out the buoyancy modules. They were not changed.

## Worked example: repeated identity, correction and short row

The following inputs are synthetic. No engineering constants or acceptance limits
are assigned. The field count is obtained by counting the explicitly listed
header names. Independent hand checks are:

- `[A, A]` contains two records but one distinct ID, so lookup is ambiguous.
- `[A, B]` contains two records with two distinct IDs and is accepted.
- Removing the last cell leaves eight fields under a nine-field header; the
  first data record begins on physical line two and must be rejected.

Run this example in an environment where the component package is importable.
Temporary CSV files use the configured temporary directory and are removed when
the example exits its context manager.

```python
import csv
import tempfile
from pathlib import Path

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    DrillingRiserLoader,
)

header = [
    "COMPONENT_ID", "DATA_SOURCE", "NOTES", "COMPONENT_TYPE", "OD_IN",
    "PRESSURE_RATING_PSI", "BORE_SIZE_IN", "BOP_TYPE", "MANUFACTURER",
]
# Synthetic cells; empty numeric fields do not claim design properties.
row = ["A", "Synthetic CSV example", "Identity validation only", "riser_joint",
       "", "", "", "", ""]
with tempfile.TemporaryDirectory(prefix="riser-csv-example-") as temporary_dir:
    data_dir = Path(temporary_dir)
    catalog = data_dir / "drilling_riser_components.csv"

    def write_rows(records):
        with catalog.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(records)

    loader = DrillingRiserLoader(data_dir)
    write_rows([row, row])
    try:
        loader.get_by_id("A")
    except ValueError as error:
        print(error)

    write_rows([row, ["B", *row[1:]]])
    print(loader.load()["COMPONENT_ID"].tolist())

    # A new loader observes the changed file; a successful load is cached.
    write_rows([row[:-1]])
    try:
        DrillingRiserLoader(data_dir).load()
    except ValueError as error:
        print(error)
```

Expected output, derived from the hand checks above:

```text
Duplicate COMPONENT_ID values: ['A']
['A', 'B']
CSV line 2: expected 9 fields, actual 8
```

## Evidence and limits

[Identity tests](../../../tests/unit/vessel_fleet/loaders/test_drilling_riser_identity.py)
exercise ambiguous headers, blank IDs with physical line numbers, literal numeric
and missing-value-like ID strings, padded-ID and format-character rejection,
exact matching of Unicode IDs without normalization, repeated IDs, correction
and retry, missing provenance with physical line numbers, and quoted provenance
round trips. Existing
[alignment tests](../../../tests/unit/vessel_fleet/loaders/test_drilling_riser_alignment.py)
retain the catalog's ID list, delimiter-independent text digest, width checks,
component-type anchors and provenance assertions.

These are catalog integrity checks. They do not authenticate source documents,
validate numerical engineering limits, or certify a component for analysis.
Catalog expansion and downstream fixture refresh remain separate work under
issue #698 and the linked consuming program. No downstream fixture is modified.
`DATA_SOURCE` text is retained as supplied; a citation label alone does not
establish that its source has been independently checked.
