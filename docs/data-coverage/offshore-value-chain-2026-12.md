# Offshore value chain: what we hold against the six roles (December 2026)

We cover drilling rigs and construction vessels well. Service companies, support
vessel owners, floating production and worldwide production by operator are thin
or missing. Six of the post's seven figures are right. The first is not: the 50
million barrels a day is oil and gas together, not oil. I could not verify its
rankings for Petrobras and Tidewater.

The prompt was a December 2026 LinkedIn post that split offshore oil and gas
into six roles and named the biggest company in each. Checked on 18 December
2026.

## The post's claims

| Role | Claim | Result | What the source says |
| --- | --- | --- | --- |
| Operators | Offshore output a record of about 50 million b/d in 2025 | **Wrong unit** | 50 million **boe/d**, oil and gas together, from Rystad Energy's chief executive in May 2025 ([JPT][jpt]). An industry white paper, also on Rystad data, puts offshore liquids at about 28 million b/d ([white paper][wp]). I found no IEA or EIA figure. |
| Operators | Petrobras produced 2.4 million b/d of oil in 2025 | Confirmed | 2.40 million b/d of oil, 2.99 million boe/d in total ([Petrobras][pbr]) |
| Operators | Petrobras is the biggest in deep water | **Not verified** | No ranked source found |
| Drilling contractors | Transocean has 68 rigs after buying Valaris in December 2026 | Confirmed | Closed 1 December 2026: 33 drillships, 7 semisubmersibles, 28 jackups ([SEC filing][rig]). ADES has more offshore units: 83, mostly jackups ([Offshore Technology][ades]). |
| Well services | SLB is the biggest, with 35.7 billion USD revenue in 2025 | Confirmed, with a limit | 35,708 million USD ([SEC filing][slb]), ahead of Baker Hughes at 27.7 billion and Halliburton at 22.2 billion. This is the whole company, on land and offshore. |
| Subsea | TechnipFMC had 8.7 billion USD subsea revenue in 2025 | Confirmed | 8,665.9 million USD ([results release][fti]) |
| Floating production | SBM Offshore had 16 FPSOs at the end of 2025 | Confirmed | 16 units ([SBM Offshore][sbp]); the unit list in the annual report gives the same count |
| Support vessels | Tidewater runs the biggest fleet, 208 vessels | Count confirmed, rank not | 208 owned at 31 December 2025: 139 supply, 52 anchor-handling and 17 specialty ([10-K][tdw]). The count is now out of date: 22 more joined on 31 August 2026 ([MarineLink][wsut]). Private owners do not publish counts, so the rank rests on trade press. |

A commenter said the list misses Baker Hughes and SLB in subsea. That is fair:
both compete there. Baker Hughes reported 3,122 million USD from subsea and surface pressure
systems in 2025 ([10-K][bkr]), and SLB reported about 4 billion USD of subsea
bookings ([earnings call][slbcall]). Neither is directly comparable with
TechnipFMC's subsea revenue.

## What we hold

"Loader" means the code is here and the data is fetched when you run it.
"Withheld" means the rows are kept out of the public repository.

| Role | Package and table | Rows | Last refresh | Source | Gaps |
| --- | --- | ---: | --- | --- | --- |
| Operators | `bsee`: well and lease production loaders, with operator numbers | Loader | Samples marked May 2026 | BSEE, BOEM | US Gulf only |
| Operators | `brazil_anp`, `sodir`, `ukcs`, `mexico_cnh`, `canada`, `australia`, `west_africa` | Loader, small samples | Not recorded per table | National regulators | No committed table of production by company; no world total |
| Operators | `data/operator_statements` | 9 operators, 2020 to 2024 | November 2026 | Company annual reports | Only 2 of 45 operator-years are verified; no Petrobras |
| Drilling contractors | `vessel_fleet/curated/drilling_rigs` | 2,329 | December 2026 | BSEE well activity reports, contractor fleet pages, ship registers | Rigs reported since 2015 have an owner or a stated reason; most older names have none. `OPERATOR` is empty in every row |
| Drilling contractors | `vessel_fleet/raw/spec_pdf_dimensions` | 223 | July 2026 | Contractor spec sheets | Owners were out of date; see fixes below |
| Drilling contractors | `cost`: rig day rates, and `vessel_fleet` day-rate snapshot | 70 in the time series | 2026 | Fleet status reports, filings | None for this role |
| Well services | `baker_hughes`: rig count loader | Loader | Not applicable | Baker Hughes | Rig counts only. No company revenue, orders or market share |
| Subsea | `subsea/curated/manifold_suppliers` | 10 | June 2026 | Company pages, filings | Companies described in words; no yearly figures |
| Subsea | `cost/curated/contract_awards` | 110 | July 2026 | Operators, contractors, trade press | Awards on sanctioned projects only |
| Subsea | `vessel_fleet/curated/construction_vessels` | 161, now 163 | December 2026 | 2010 and 2011 surveys, operator pages | Many owners date from 2011; see fixes below |
| Floating production | `facility_specs` (147 FPSOs) | Withheld | Not applicable | Old workbooks, rights not cleared | No public FPSO table until this review |
| Floating production | `offshore_assets`: hosts and facilities | Withheld | Not applicable | Rights not cleared | Same |
| Support vessels | `vessel_fleet` intervention roster | 29 | 2026 | Operator pages, registers | Intervention vessels only |
| Support vessels | `vessel_fleet/liftboats` | 74 | 2026 | BSEE, NTSB, owner sheets | US liftboats only |
| Support vessels | `cost`: supply and anchor-handling day rates | 68 | 2025 | Broker reports | Rates, not fleets |
| Support vessels | `support_fleet.csv`, in draft PR #2257 | 30 | December 2026 | Operator pages | A sample; no company totals |

## Ownership changes, 2024 to 2026

| Deal | Closed | In our data |
| --- | --- | --- |
| Noble bought Diamond Offshore | 2024 | Already shown under Noble |
| ADES bought Shelf Drilling | November 2025 | Fixed: 31 rigs |
| Borr Drilling bought five Noble jackups | 28 January 2026 | Already shown under Borr |
| Eldorado Drilling bought Vantage Drilling | 26 June 2026 | No change: Vantage keeps its name |
| Tidewater bought Wilson Sons Ultratug Offshore | 31 August 2026 | In the new table; we hold no Tidewater vessel list |
| Helix merged into Hornbeck Offshore Services | 1 September 2026 | Fixed: Q-4000 and the intervention roster |
| Noble Resolve sold to Ocean Oilfield Drilling | 9 October 2026 | Fixed |
| Transocean bought Valaris | 1 December 2026 | Fixed: 41 rigs |
| Saipem and Subsea7 | **Still pending** in every source I found | No change |

The pressure-drilling fleet table (`fleet_mpd.py`) was updated under #2296.

## Fixed in this review

Each area has its own pull request.

- **Rigs (#2288):** owners follow the closed deals above. The spec table now gives
  Transocean the same 68 rigs it reported at closing.
- **Construction vessels (#2286, for issue #2273):** impossible lengths repaired, Q5000 and Q7000
  added, owners updated.
- **Company figures:** two new tables in
  [`data/modules/offshore_value_chain`](../../data/modules/offshore_value_chain/README.md):
  sourced company figures for all six roles, and the 22 units in SBM Offshore's
  2025 fleet list.

## Larger gaps

| Issue | Gap |
| --- | --- |
| #2289 | Yearly revenue, orders and backlog for well service and subsea companies |
| #2291 | A public FPSO fleet table by owner |
| #2293 | Support vessel fleets by owner |
| #2294 | Offshore production by company, and a sourced world total |
| #2296 | Owner, status and IMO number in the drilling rig table |

[jpt]: https://jpt.spe.org/offshore-output-hits-record-50-million-b-d-but-headwinds-loom-speakers-warn-at-otc-2025
[wp]: https://ent.news/2026/11/1735.pdf
[pbr]: https://agencia.petrobras.com.br/en/w/petrobras-supera-metas-de-produ%C3%A7%C3%A3o-de-2025
[rig]: https://www.sec.gov/Archives/edgar/data/0001451505/000110465926133435/tm2630816d3_ex99-1.htm
[ades]: https://www.offshore-technology.com/news/ades-shelf-drilling/
[slb]: https://www.sec.gov/Archives/edgar/data/87347/000119312526020133/d59412dex99.htm
[slbcall]: https://www.fool.com/earnings/call-transcripts/2026/01/23/slb-slb-q4-2025-earnings-call-transcript/
[fti]: https://www.technipfmc.com/media/m05g5guy/technipfmc-4q25-earnings-press-release.pdf
[sbp]: https://sbmoffshore.com/newsroom/sbm-offshore-full-year-2025-earnings
[tdw]: https://s25.q4cdn.com/923634175/files/doc_financials/2025/q4/7974a50f-3e7d-4ba8-afa6-2762a337e064.pdf
[wsut]: https://www.marinelink.com/news/tidewater-completes-wsut-acquisition-542582
[bkr]: https://s21.q4cdn.com/548121662/files/doc_financials/2025/Q4/Q4-2025-10k.pdf
