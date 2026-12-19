# US crude oil first purchase price

`us_crude_oil_first_purchase_price.csv` holds 800 nominal prices in USD per barrel:
annual from 1859 and monthly from 1974. The source is the open bulk file of the US
Energy Information Administration (EIA), public domain. The address, digests and
retrieval time are in `_metadata.json`.

| Column | Meaning |
| --- | --- |
| `frequency` | `annual` or `monthly`. Filter on it before averaging |
| `period` | `YYYY` or `YYYY-MM` |
| `usd_per_bbl` | Price, nominal USD per barrel |

Refresh monthly: `python scripts/eia/refresh_prices.py --raw-dir DIR`.

`F000000__3a.xls` and `F000000__3m.xls` are older copies kept for archived code. The
monthly one was edited by hand. Use the CSV. The WTI spot price is a different
series, in `data/wti-monthly.csv`.
