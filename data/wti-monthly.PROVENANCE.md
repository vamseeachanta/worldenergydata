# WTI monthly snapshot provenance

Source: U.S. Energy Information Administration, Cushing WTI spot price.
Monthly values are an unweighted average of the daily closing spot prices
for a given product over the specified time period. Units: Dollars per Barrel.
Source: [Spot Prices for Crude Oil and Petroleum Products](https://www.eia.gov/dnav/pet/PET_PRI_SPT_S1_M.htm); retrieved 2026-10-12.
The mirror labels each month with the 15th; this date represents the
month's average, rather than a price observed on that day.
Mirror documentation: [date conventions](https://github.com/datasets/oil-prices); retrieved 2026-10-11.

CSV SHA-256 as retrieved: `e2c62281ec354402de16ad4673edb69512331a8e4eaec848d991bc1f6f984700`
CSV size as retrieved (bytes): 8823
CSV SHA-256 as committed: `677f6591f9a5863288888dd85c205c519b4cd8299611277cb7918ce3d91089d1`
CSV size as committed (bytes): 8331
Coverage: 1986-01 through 2026-11 (491 rows).

The snapshot is content-identical; line endings normalised to LF as
required by the repository's mixed-line-ending hook. The only difference
is removal of 492 CR bytes.
Parsed-values SHA-256 as retrieved: `d7187c0132d251ca804759c23d49c01e8e8843b1f0870bb5431ce38e42123460`
Parsed-values SHA-256 as committed: `d7187c0132d251ca804759c23d49c01e8e8843b1f0870bb5431ce38e42123460`
The parsed-values hash is SHA-256 of the UTF-8 bytes of
`json.dumps(rows, ensure_ascii=False, separators=(",", ":"))`, where rows
contains every csv.reader row, header first, as lists of unchanged strings.
V30 workbook rows remain authoritative; the snapshot supplies extension months only after the workbook's last month.
The July 2025 overlap criterion is within $0.01 of $68.39.

## EIA origin comparison

Difference is mirror minus EIA. Missing means not established.

| Month | Mirror (USD/bbl) | EIA (USD/bbl) | Difference (USD/bbl) |
| --- | ---: | ---: | ---: |
| 2025-07 | 68.39 | 68.39 | 0.00 |
| 2025-08 | 64.86 | 64.86 | 0.00 |
| 2025-09 | 63.96 | 63.96 | 0.00 |
| 2025-10 | 60.89 | 60.89 | 0.00 |
| 2025-11 | 60.06 | 60.06 | 0.00 |
| 2025-12 | 57.97 | 57.97 | 0.00 |
| 2026-01 | 60.04 | 60.04 | 0.00 |
| 2026-02 | 64.51 | 64.51 | 0.00 |
| 2026-03 | 91.38 | 91.38 | 0.00 |
| 2026-04 | 100.32 | 100.32 | 0.00 |
| 2026-05 | 102.13 | 102.13 | 0.00 |
| 2026-06 | 84.81 | 84.81 | 0.00 |
| 2026-07 | 80.46 | 80.46 | 0.00 |
| 2026-08 | 83.90 | 83.90 | 0.00 |
| 2026-09 | 97.31 | 97.31 | 0.00 |
| 2026-10 | 102.07 | 102.07 | 0.00 |
| 2026-11 | 89.38 | 89.38 | 0.00 |

## Recorded source evidence and emitter inputs

```json
{
  "baseline_limitation": "The pinned series freezes current upstream values; agreement with historical golden-baseline revenue or NPV has not been established. Baselines are not regenerated.",
  "comparison_criterion": "Price agreement to the cent for every month from 1986-01 through 2026-11, except months that the EIA bulk file prints with one decimal",
  "eia_download": {
    "retention": "Local research evidence only; not committed",
    "retrieved_at_utc": "2026-12-18T20:19:18.157455+00:00",
    "series_id": "PET.RWTC.M",
    "series_last_updated": "2026-12-02T19:07:47-05:00",
    "sha256": "0a24daeb90b1952aa25ece6cd07b4ba9311865aa50a7086a15cb4ba71cb2bf73",
    "size_bytes": 56233973,
    "status": 200,
    "url": "https://www.eia.gov/opendata/bulk/PET.zip"
  },
  "eia_observations_usd_per_barrel": {
    "2025-07": 68.39,
    "2025-08": 64.86,
    "2025-09": 63.96,
    "2025-10": 60.89,
    "2025-11": 60.06,
    "2025-12": 57.97,
    "2026-01": 60.04,
    "2026-02": 64.51,
    "2026-03": 91.38,
    "2026-04": 100.32,
    "2026-05": 102.13,
    "2026-06": 84.81,
    "2026-07": 80.46,
    "2026-08": 83.9,
    "2026-09": 97.31,
    "2026-10": 102.07,
    "2026-11": 89.38
  },
  "eia_terms": {
    "retrieved_at_utc": "2026-10-11T20:06:22.243851+00:00",
    "sha256": "28ef6560399ba7c7b9c171ba1eef1f3de5a44540ef5e1173eb935e5a36463d5d",
    "size_bytes": 52528,
    "status": 200,
    "url": "https://www.eia.gov/about/copyrights_reuse.cfm",
    "wording": "U.S. government publications are in the public domain and are not subject to copyright protection. You may use and/or distribute any of our data, files, databases, reports, graphs, charts, and other information products that are on our website or that you receive through our email distribution service."
  },
  "line_ending_normalisation": {
    "cr_bytes_removed": 492,
    "retrieved_parsed_values_sha256": "d7187c0132d251ca804759c23d49c01e8e8843b1f0870bb5431ce38e42123460"
  },
  "live_fetcher_evidence": {
    "retrieved_at_utc": "2026-12-18T20:19:25.462895+00:00",
    "sha256": "e2c62281ec354402de16ad4673edb69512331a8e4eaec848d991bc1f6f984700",
    "size_bytes": 8823,
    "status": 200,
    "url": "https://raw.githubusercontent.com/datasets/oil-prices/main/data/wti-monthly.csv"
  },
  "mirror_license_file": {
    "retrieved_at_utc": "2026-10-11T20:06:32.921600+00:00",
    "sha256": "88d9b4eb60579c191ec391ca04c16130572d7eedc4a86daa58bf28c6e14c9bcd",
    "size_bytes": 1210,
    "status": 200,
    "url": "https://raw.githubusercontent.com/datasets/oil-prices/908994d7f61a7a3e3449f2c7e3a2dca6db4a89b3/LICENSE",
    "wording": "This is free and unencumbered software released into the public domain.\n\nAnyone is free to copy, modify, publish, use, compile, sell, or\ndistribute this software, either in source code form or as a compiled\nbinary, for any purpose, commercial or non-commercial, and by any\nmeans.\n\nIn jurisdictions that recognize copyright laws, the author or authors\nof this software dedicate any and all copyright interest in the\nsoftware to the public domain. We make this dedication for the benefit\nof the public at large and to the detriment of our heirs and\nsuccessors. We intend this dedication to be an overt act of\nrelinquishment in perpetuity of all present and future rights to this\nsoftware under copyright law.\n\nTHE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND,\nEXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF\nMERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.\nIN NO EVENT SHALL THE AUTHORS BE LIABLE FOR ANY CLAIM, DAMAGES OR\nOTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,\nARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR\nOTHER DEALINGS IN THE SOFTWARE.\n\nFor more information, please refer to <http://unlicense.org>\n"
  },
  "mirror_listing": {
    "retrieved_at_utc": "2026-10-11T20:05:53.881713+00:00",
    "sha256": "646d52bbc1b811208f10adfd8ecac5a9cb7982d9196ac74d5f2bb5f63dd45058",
    "size_bytes": 287152,
    "status": 200,
    "url": "https://github.com/datasets/oil-prices"
  },
  "mirror_snapshot": {
    "retrieved_at_utc": "2026-12-18T20:19:25.462895+00:00",
    "sha256": "e2c62281ec354402de16ad4673edb69512331a8e4eaec848d991bc1f6f984700",
    "size_bytes": 8823,
    "status": 200,
    "url": "https://raw.githubusercontent.com/datasets/oil-prices/main/data/wti-monthly.csv"
  },
  "mirror_terms": {
    "retrieved_at_utc": "2026-10-11T20:05:53.881713+00:00",
    "url": "https://github.com/datasets/oil-prices#license",
    "wording": "All the additional work made to build this Data Package is made available under the Public Domain Dedication and License v1.0 whose full text can be found at: http://www.opendatacommons.org/licenses/pddl/1.0/"
  },
  "months_rounded_in_eia_bulk_file": [
    "2021-08"
  ],
  "robots": [
    {
      "retrieved_at_utc": "2026-10-11T20:05:51.128423+00:00",
      "sha256": "12bc55582b1ddb8eb3300d9cb26b0421c9fc80193fc77e5f04862e934f8097db",
      "size_bytes": 16739,
      "status": 200,
      "url": "https://github.com/robots.txt"
    },
    {
      "retrieved_at_utc": "2026-10-11T20:06:04.289746+00:00",
      "sha256": "0e3264650ea99daf72b4aa98233e64b3d1583b1480c2a3755857c41a20743c16",
      "size_bytes": 718,
      "status": 200,
      "url": "https://www.eia.gov/robots.txt"
    }
  ],
  "source_price_basis": {
    "label_retrieved_at_utc": "2026-10-11T20:05:53.881713+00:00",
    "label_url": "https://github.com/datasets/oil-prices",
    "label_wording": "Monthly: the 15th of the month (e.g. 1987-05-15 represents the May 1987 average).",
    "retrieved_at_utc": "2026-10-12T20:55:50.148603+00:00",
    "sha256": "a416a5215705b86680069aab524b83cdd0be02478f0cea6de6db2a6bf0e70aea",
    "size_bytes": 18781,
    "status": 200,
    "title": "Spot Prices for Crude Oil and Petroleum Products",
    "units": "Crude Oil in Dollars per Barrel",
    "url": "https://www.eia.gov/dnav/pet/PET_PRI_SPT_S1_M.htm",
    "wording": "Weekly, monthly, and annual prices are calculated by EIA from daily data by taking an unweighted average of the daily closing spot prices for a given product over the specified time period."
  },
  "source_series": "EIA Cushing, OK WTI Spot Price FOB, monthly"
}
```

## Refresh and reproduce

`python scripts/eia/refresh_prices.py --raw-dir DIR` downloads the mirror and
EIA's open bulk file, compares them month by month, and replaces the CSV and
this note only if they agree. Review the mirror's terms first. It makes one
mirror request with a 15-second timeout, a 1,000,000-byte limit and a
2-second pause. To regenerate only this sidecar, extract the JSON block to
`wti-source-evidence.json` and run:

```sh
python -m worldenergydata.lower_tertiary.wti_prices --snapshot data/wti-monthly.csv --metadata wti-source-evidence.json --provenance data/wti-monthly.PROVENANCE.md
```
