# Brazil, Canada and Mexico production: first load

Brazil and Canada are loaded and checked. Mexico is not loaded: its statistics
site did not answer on 2 January 2027 (UTC). Run again with:

```
python scripts/country_production/refresh_country_production.py --store-dir DIR [--country brazil canada mexico]
```

`DIR` must be outside the checkout. It keeps every raw file exactly as received,
with a receipt (address, retrieval time, HTTP status, SHA-256, size). The script
writes `_metadata.json`, `manifest.json` and `source_manifest.json` under
`data/modules/<module>/`, which `scripts/audit/data_freshness_scorecard.py` reads.
The script waits 2 s between requests, sends a named user agent, refuses a web
page served in place of a file, and stops at 100 MB per file and 500 MB per run.
The first run downloaded 14.4 MB.

## Brazil (ANP)

- Index: [ANP, Fase de Desenvolvimento e Produção](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/fase-de-desenvolvimento-e-producao).
  It links to per-well monthly CSVs: offshore (`pm/producao-mar-YYYY.csv`) by year and onshore (`pt/YYYY/...trim.csv`) by quarter.
  The script takes the newest offshore year and that year's onshore quarters. No sign-in is needed, and `robots.txt` does not exclude these paths.
- Loaded on 2027-01-02: 83,918 well-month rows and 2,526 field-month rows. Offshore runs to October 2026 and onshore to September 2026.
- Units: ANP gives liquids in m³ and gas in "Mm³", meaning thousand m³. The normalised table holds m³ for every fluid, plus bbl (1 m³ = 6.289811 bbl) and Mcf (1 m³ = 0.0353147 Mcf).
- Licence: the site footer states Creative Commons Attribution-NoDerivatives 3.0 Unported, and no dataset-specific licence was found
  (see [anp-production-access.md](../reports/anp-production-access.md)). So only the metadata, hashes and check results are committed.
  The raw and normalised tables stay in `DIR`.
- Check, September 2026, against [ANP's news release of 3 November 2026](https://www.gov.br/anp/pt-br/canais_atendimento/imprensa/noticias-comunicados/producao-de-petroleo-e-gas-natural-bate-novo-recorde-em-setembro) on its monthly bulletin:

| Item | From the per-well files | Published by ANP | Difference |
|---|---:|---:|---:|
| Oil and condensate, bbl/d | 4,708,279 | 4,711,000 | -0.06 % |
| Natural gas, m³/d | 223,879,507 | 223,980,000 | -0.04 % |
| Producing wells (not checked) | 7,306 | 6,759 | +8.1 % |

  ANP does not say how it counts producing wells. Its 604 offshore and 6,155 onshore wells compare with 573 and 6,165 in the files,
  so the well count is reported here but does not decide the check.

## Canada (Statistics Canada, checked against the CER)

- Table: [Statistics Canada 25-10-0063-01, Supply and disposition of crude oil and equivalent](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2510006301),
  monthly by province, under the Open Government Licence – Canada. It is committed as
  `data/modules/canada/crude_production_by_province_monthly.csv`: 7,540 rows, 11 production series, January 2016 to October 2026, 522 KB.
- Units: the table gives m³ per month. The normalised table adds m³/d and bbl/d. Values that Statistics Canada suppresses (`x`) stay blank.
- The table is by province, not by field or well. No open-licence Canadian table by field or well could be used on 2027-01-02:
  - Alberta (Petrinex) waits on the owner's reading of its disclaimer (#2340).
  - The British Columbia regulator's terms forbid reproduction without written permission.
  - The Newfoundland and Labrador offshore regulator waits on a licence reply (#814, #818, #819).
  - The Newfoundland and Labrador statistics agency answered 403.
- Check, December 2024, against the [CER's Estimated Crude Oil Production by Province](https://open.canada.ca/data/en/dataset/f83f252c-bb16-439d-8441-5a4157b924fd) open CSV, whose last month is December 2024.
  The comparison uses Statistics Canada's crude oil production plus equivalent products (condensate and pentanes plus):

| Item | Statistics Canada | CER published | Difference |
|---|---:|---:|---:|
| Canada total, bbl/d, Dec 2024 | 5,493,746 | 5,484,640 | +0.17 % |

  The provinces Statistics Canada publishes for October 2026 add up to 24,804,726 m³, against 24,807,209 m³ in its Canada row.
  The 2,483 m³ gap is Ontario and the Northwest Territories, which are suppressed.

## Mexico (SENER)

Not loaded. Every request to `https://hidrocarburos.energia.gob.mx/estadisticas/` timed out on 2 January 2027 (UTC), with no TCP connection made.
That was five tries of up to 60 to 90 s each, and the other `energia.gob.mx` hosts also timed out.
`sie.energia.gob.mx` answered with a web application firewall page ("This transfer is blocked"), and `datos.gob.mx` answered 403.
The script tries again through the repository's bulk client (`worldenergydata.mexico_cnh.bulk_client`) on each run and writes nothing for Mexico until the workbook arrives.
The scorecard therefore still reports `mexico_cnh` as missing.
