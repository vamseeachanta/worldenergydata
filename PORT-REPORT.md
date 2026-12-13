# Drilling-rig dynamic positioning class port

The full change from saved head `ea1ae2a945ed3758037a44f412f88deff3dda0fe` was ported onto lean main `42f15ddde26abad85c840bd8db3fe33748c3042a`. No saved changes were dropped.

## Changes

- The drilling-rig PDF collector accepts `DP_CLASS` only from the rig parser. A mapped PDF field can no longer reintroduce rejected free text. The parser warns separately for unsupported tokens and conflicting supported classes.
- Raw ingestion retains an explicit null. Curated ingestion keeps the existing class when the incoming specification omits the field or supplies a null. A supplied class still updates the curated record.
- Parquet storage preserves nullable integer classes on write, read, and CSV export, including when older files store whole-number classes as floats. Raw text values are preserved without assigning a class.
- The saved regression cases cover parser warnings, PDF collection and source precedence, null updates, and round trips through Parquet, fleet fusion, and CSV.

## Conflict resolution

The collector, parser, Parquet store, and regression tests applied directly. The only conflict was in `apply_to_curated`, where lean main had added `DRAFT_M` and `RAW_DRAFT_LOAD_LINE_FT` handling immediately after the curated-field loop. The saved two-line guard was inserted inside the loop. The existing draft handling still runs after it. Dependency files have no diff, and the assetutilities pin remains at `v0.2.1`.

## Verification

The following command ran twice, once on unmodified lean main and once after the port.

```sh
uv run --frozen --extra dev pytest tests/unit/vessel_fleet/test_spec_pdf_dp.py tests/unit/vessel_fleet/collectors/test_spec_pdf_collector.py tests/unit/vessel_fleet/test_storage_parquet.py tests/unit/vessel_fleet/storage/test_parquet.py tests/unit/vessel_fleet/test_ingest_draft_updates.py tests/unit/vessel_fleet/test_draft_fusion.py tests/unit/vessel_fleet/test_spec_pdf_root.py --no-cov -p no:cacheprovider -q
```

Both runs exited with code 2 before pytest started. The sandbox's read-only uv cache prevented uv from creating a temporary file to acquire its lock (OS error 30). Zero tests ran. Runtime verification remains open pending execution of the same command with a writable uv cache.

`git diff --check` passed. A reverse patch check matched all four directly applied files. The ingestion script's diff against lean main contains only the saved two-line guard.
