# BOEM FieldReserves family

Refs [issue 855](https://github.com/vamseeachanta/worldenergydata/issues/855),
[issue 847](https://github.com/vamseeachanta/worldenergydata/issues/847) and
[issue 844](https://github.com/vamseeachanta/worldenergydata/issues/844).

The 2024 vintage names are verified against the
[annual listing](https://www.data.boem.gov/Main/HtmlPage.aspx?page=estimated2024).
The current production-master and Appendix B names are verified against the
[family listing](https://www.data.boem.gov/Main/FieldReserves.aspx).
Retrieval instants, source sizes and SHA-256 digests are recorded in
`manifest.json`: all ten records, including the production-master and Appendix B
definition pages, are emitted by the fetch code with observed HTTP statuses.
The row counts below come from the same retrieval (18 December 2026).
The originals remain in the
caller-configured cache. No original archive or full curated table is in Git.

| Archive | Verified content | Disposition |
|---|---|---|
| `2024 Hist.zip` | `2024 HIST/2024  Reserve History for Fields - GOA OCS Region, December 31, 2024.xlsx`, sheet `2024 OFFLDHIST`; also PDF and Access copies | Typed history loader; 43,386 rows and 1,343 fields at retrieval |
| `mastproddelimit.zip` | Headerless ten-column `mastproddelimit.txt` | Typed production-master loader; 4,048 field-lease rows at retrieval |
| `2024 FldMoProd.zip` | Only `2024 FldMoPro/2024 FldMoProd.accdb` | Fetch-only; monthly typed loader is unfulfilled pending an Access decoder |
| `appendbdelimit.zip` | Five-column `appendbdelimit.txt` | Typed lease-to-field index with archive provenance; no reserves or reservoir quantities |

Table 1. Archive classifications are based on downloaded content.

Appendix B columns are lease number, field code, area, block and combined
area/block, matching the [BOEM definition page](https://www.data.boem.gov/Main/HtmlPage.aspx?page=appendixB).
The previous hypothesis of reservoir-level content is not supported.
The Appendix B loader preserves all five columns as strings, including leading
zeros in block numbers. Whitespace around identifiers is stripped; empty
identifiers, changed column counts and renamed or duplicate archive members are
rejected. Each source relationship is retained: a lease is not assumed to map
to only one field. Combined area/block text is preserved without reconstruction.
These identifiers carry no physical units and require no conversion constants.

The first-line shape (header presence and quoting) of the Appendix B member in
the archive recorded by `manifest.json` has not yet been verified. Alias header
rows are rejected anywhere in the member, including after data rows; an empty
member raises an explicit "no Appendix B rows" error. No lease-number pattern
is inferred from the synthetic test rows.

The master grain is **field and lease**, with cumulative production and a
first-production month. It is not a monthly field production time series.
Oil/condensate are labelled STB and gas MCF on the
[master definition page](https://www.data.boem.gov/Main/HtmlPage.aspx?page=fieldNames2).
Water units are not stated there. They are barrels: the master column
`WATER_BBL` equals the sum of BSEE lease monthly water (`LEASE_WTR_PROD` in
[ProductionRawData.zip](https://www.data.bsee.gov/Production/Files/ProductionRawData.zip),
OGOR-A water reported in bbl on form ONRR-4054) as closely as master oil equals
lease oil plus condensate in STB. Of 1,433 single-field leases with water, the
median ratio is 1.000 and 1,193 agree within 0.5 % (check run 22 December 2026).
The sheet the history loader reads has no
units. The formatted `Sheet1` of the same 2024 workbook holds the same values in
every row and states oil and BOE in bbl and gas in Mcf. Source values are
retained without conversion.

At retrieval the master contains eight `################` cells across three
columns. Their numerical values and the cause of the markers are not established.
These cells become nullable floats, with the exact marker and column retained in
`SOURCE_MARKERS`; they are never replaced with zero. Consumers must account for
these missing values before accepting aggregates.

Every supported row carries `SOURCE_URL`, `SOURCE_MEMBER`, `SOURCE_SHA256` and
`RETRIEVED_UTC`. Field and lease codes remain strings. Raw inputs are preserved
in the cache and checked against manifest size/digest before cached curation.

## Refresh and terms

Run `scripts/bsee/fetch_fieldreserves_family.py --cache-root <configured-cache>`
with the package importable. A fresh empty output directory is required.
`--cached` verifies previous downloads and curates without network access.
Cached curation now requires provenance and bytes for Appendix B as well as
history and the production master. It emits `curated_appendix.csv` alongside
the existing curated tables, with per-column dtypes in `schema.json`. Every
archive is verified and parsed before any curated output is written. Existing
curated files, including the Appendix B output, are preserved by refusing a
repeat run. A previously curated cache therefore requires a fresh output
directory rather than an overwrite.
The annual standalone catalog in `config/bsee.yml` follows the existing reserves
workbook pattern. Appendix B is marked supported by the standalone typed
entry point; no generic `registry_dir` is assigned for it. The catalog does not
install a scheduler or widen the weekly BSEE host allowlist. The weekly scheduler
reads its configured or built-in dataset list,
neither of which includes these two specs. A full run of
`scripts/refresh_bsee_all.py` (also `--skip-ogor`) iterates the registry and
includes them: it downloads the archives and writes generic workbook/delimited
bins, whose headerless master parsing consumes the first data row as a header.
An owner decision is needed on exclusion from that manual refresh; those bins
are not the typed curated outputs. The generic registry preserves raw workbook/delimited bins; typed
curation reads the complete archive directly, preserving headerless first rows.

The fetcher uses one connection, a 30-second request timeout, a two-second pause
between requests and a 64 MiB response limit. Redirects and HTTP refusals stop
the request; there are no retries, so server-requested waits are not followed.
Robots policy and the disclaimer are fetched before archives. A changed
disclaimer requires terms review. Archives and members are validated by exact
names; uncompressed loader members are capped at 80 MiB.

The [source disclaimer](https://www.data.boem.gov/Main/HtmlPage.aspx?page=Disclaimer)
states: “This data is not for navigational use.” A redistribution licence is
**not stated by the source**. All committed value fixtures are labelled synthetic;
none are excerpts of downloaded records. `synthetic_manifest.json` is regenerated
from their bytes and fixed retrieval metadata, and compared in an offline test.

Remaining scope: Access decoding and monthly schema qualification; vintages
2001–2023; consumers in issue 844. Appendix B classification is
settled and typed curation is supported; downstream joins remain separate work.

## Field lookup and MCP tool `bsee_field_reserves`

`fieldreserves_loader.field_reserves(field, history)` looks up one field by its
BOEM field name code, ignoring case and spaces. It returns:

- the discovery year, field class and the year of the latest estimate (`as_of_year`);
- original and remaining oil (MMbbl) and gas (Bcf), which are the bbl and Mcf
  source values divided by 1,000,000;
- every history row, in source units.

Codes in the 2024 vintage take three shapes: `MC807`, `BA001A` and `PS1166`.
The reserve history has no text field name and no water depth, so the tool
returns the code as `field_name` and says so in `notes`.

`fieldreserves_loader.mcp_tool(payload, history=..., source=...)` is the JSON
wrapper, with input schema `FIELD_RESERVES_INPUT_SCHEMA`. A code that does not
match a field exactly is refused on `field`. The refusal lists the codes that
start with it (up to 50, with the total), for example `MC80` gives `MC800` and
`MC807`. Every result carries `version` and `source`. The parity cases are in
`tests/fixtures/mcp/bsee_field_reserves.json`.

The tool reads a bundled snapshot and never calls the network. To build it from
a retained `2024 Hist.zip` whose sha256 is in `manifest.json`:

```sh
uv run python scripts/bsee/build_field_reserves_snapshot.py \
  --archive "<cache>/2024 Hist.zip" --output-dir <snapshot directory>
```

This writes `field_reserves_history.csv` and `field_reserves_history.json`. For
the 18 Dec 2026 retrieval, the CSV is 43,386 rows covering 1,343 fields (4.5 MB).
The JSON holds the sha256, row count, address, retrieval date and terms. Like the
archives, the snapshot is not committed here.
