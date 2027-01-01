# BLM federal oil and gas leases

One command reads up to 10 federal lease records for a state from the Bureau of Land Management (BLM), stores the
response exactly as received, and maps it to underwriting fields. Lessee, operator, rental and royalty are not in this
source.

```bash
uv run python -m worldenergydata.landman.blm_capture --output-root <data root> --state NM
uv run python -m worldenergydata.landman.blm_capture --output-root <data root> --state NM --after <next_after>
```

Records come in OBJECTID order. The first output line gives `next_after`: the highest OBJECTID of a full (partial)
page, or null when the page was not full and the reading is complete. Pass it as `--after` to read the next page. Each
run is still one request of at most 10 records. In Python, `next_cursor(folder)` gives the same value for a stored
capture. `--after` takes a whole number of at least 0; `limit` and `after` accept Python and NumPy integers and refuse
booleans, floats, text, complex numbers, dates and durations before any request.

## What the source is

| Item | Value |
| --- | --- |
| Publisher | U.S. Department of Interior, Bureau of Land Management |
| Dataset | BLM Natl MLRS Oil and Gas Leases (MLRS: Mineral and Land Records System) |
| Layer | `https://nlsdbpubgis.blm.gov/arcgishub/rest/services/HUB/BLM_Natl_MLRS_Oil_and_Gas_Leases/FeatureServer/0` |
| Terms | [Item page at arcgis.com](https://www.arcgis.com/home/item.html?id=ce26353f9cf74439b3619b5b410505e2) |
| Access | Public query, no account or key |
| Records | 466,887 on 19 December 2026, all states and all statuses |
| Service limit | 2,000 records per request; a request rate limit is not established |
| Read on | 19 December 2026 |

**Terms.** The data is provided as is and may contain errors. BLM must be cited as the source. Changes must be described,
and BLM endorsement must not be implied. The data is neither a legal document nor a land survey.

**Not a title record.** The layer gives the administrative status of a federal lease. It does not show who owns the
minerals under a tract, assignments recorded at a county, or a chain of title. County records are covered in
[county recorder access](county-recorder-coverage.md).

## What is stored

Each run adds one folder under the data root. An existing folder is never changed.

```
<data root>/landman/blm/raw/<UTC time>-<first 12 characters of the hash>/
    response.json    the response, byte for byte
    leases.json      normalized leases in source order, partial flag and response SHA-256
    manifest.json    publisher, terms, request address, time, size, SHA-256 and coverage
```

- `coverage.partial` is true when more records exist, or when the page is full. A capture is a sample unless it is false.
- Version 2 verifies the size and hash of both files and the link from the normalized leases to the response.
  Readback derives coverage and the normalized file again from the raw page and recorded limit.
  It rejects differences even when the stored file matches its own digest.
  Dates use YYYY-MM-DD and absent values use JSON null. A missing or blank lease number stops publication of the
  entire page. Version 1 captures with only the raw response remain readable.
- An error reply, a reply that is not JSON, or one above 1 MB raises an error, and nothing is stored.
- A page read after a cursor keeps it in the stored request address (`... AND OBJECTID > <n>`). Writing and readback
  refuse a page whose records are not all above the cursor, and an address whose OBJECTID clause has another form.

The canonical data root is the `data/modules` folder of the shared data store. The caller supplies it, so no machine path
is kept in this repository.

## Field map

| Output field | Source field | Note |
| --- | --- | --- |
| `lease_number` | `CSE_NR` | Case serial number; a record without one is refused |
| `legacy_lease_number` | `LEG_CSE_NR` | |
| `status` | `CSE_DISP` | Authorized, Closed, Interim or Pending |
| `lease_type` | `BLM_PROD` | |
| `production_status` | `PRDCNG` | |
| `effective_date`, `expiration_date` | `EFF_DT`, `EXP_DT` | Milliseconds since 1970 in UTC; often empty for expiration |
| `acreage` | `RCRD_ACRS` | Case acres |
| `state` | `GEO_STATE` | Where the land is; `ADMIN_STATE` is the office |
| `legal_description` | `CSE_META` | One entry per land parcel, as published |
| `mapping_quality` | `QLTY` | BLM's note on how well the lease was mapped |
| `source_record_id` | `GlobalID` | Key to the mapped shape in the layer |
| `lessee`, `operator` | not in this layer | Always empty |
| `rental_rate`, `royalty_rate` | not in this layer | Always empty |

An absent value stays empty. It is never set to zero or worked out from another field.

## Example

For New Mexico, authorized leases, 10 records, read on 19 December 2026 at 16:22 UTC: the response was 9,442 bytes, with
SHA-256 `eb097406f200076f2db2582925d559d16cda86e88319b3b10211d0f56e5696be`. Seven of the 10 leases had no expiration date
and one had no legal description.

## Not covered

- Reading a whole state or the whole layer in one run. Runs can step through a state with `--after`, 10 records
  at a time. The limit of 10 records per run comes from the approved plan on #913 and stays until a larger store is
  agreed.
- Lessee, rental and royalty. Whether another public BLM source gives them in bulk is not established.
- The lease shapes. The query leaves them out.
