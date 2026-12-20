# worldenergydata-lng_terminals

`lng_terminals` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, batch 4, #529).

Importable transparently as `worldenergydata.lng_terminals` once the workspace
is installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for
the shared `worldenergydata.common` layer.

## Data relocation (option (i) — data travels with the package)

The curated seed dataset, collector caches, and the optional `lng_terminals.yml`
config override ship INSIDE this member at
`worldenergydata/lng_terminals/_data/` and are resolved package-relative by
`config.py`. The domain is self-contained — no repo-root or external data mount
is required — and the data ships in the built wheel.

## Collector capacity and cache safety

Empty refreshes preserve cached records and success metadata. GIE throughput
requires explicit units and a referenced conversion basis; unknown capacity
remains unset with a warning. See the [capacity basis guide](../../docs/modules/lng/capacity_basis.md)
for the input contract, sources and a worked example.

## Terminal evidence, 20 December 2026

The [review](src/worldenergydata/lng_terminals/_data/curated/terminal_review.csv)
keeps the original name, capacity and status for each of the 227
[seed](src/worldenergydata/lng_terminals/_data/curated/terminals_seed.csv) IDs.
It compares each field with the cited observation before any edit.
It also gives the resulting values and the signed change in million tonnes
per year (MTPA). A missing baseline has no numeric change.

The loader accepts both country names and three-letter codes so that it
can return every row, including those without a capacity.

The review is sorted by original capacity, largest first, with missing values
last. Both rows tied at 3.6 MTPA are included in the first 101. All 101
have direct page readings. Of those, 34 capacities agree, 14 differ and
53 comparisons are **not established**. For example, the Calcasieu filing
rates the whole project at 10 MTPA. It does not establish a separate
10 MTPA Train 2. Vopak identifies Altamira TLA as the only import terminal on Mexico’s
east coast. It does not confirm a floating unit. Both rows remain unverified.

Across the list, 188 records have page readings. Another 37 have only
indexed excerpts. Two lack a qualifying source (Ace Gas and Shenzhen
Yingde). The date is when the
page or indicated excerpt was read. Older reports describe conditions at
publication. Excerpts, uncertain identities and regional press leads alone
cannot verify fields or trigger edits. Source licences are **not established**.
Only factual observations, references and original notes are recorded.

- Match names by facility identity, including translated names. Read
  `source_name` as the facility in the reference. A related site may appear
  even when the identity comparison is unresolved.
- Compare annual LNG mass directly, including equivalent metric prefixes.
  One Chinese unit of 10,000 tonnes per year equals 0.01 MTPA. Keep tank
  sizes, gas flow, energy, individual phases and terminal totals distinct.
  A lower bound can rule out an old value without supplying a replacement.
- Use the reported stage, including operation evidenced by current service.
  Approvals, commissioning and historical snapshots can differ from the
  current stage. Preserve unresolved seed values. Missing numeric seed cells
  remain empty so readers can parse them. The review spells out
  `not established`.
- The seed citation supports only `verified_fields`. Name alone is insufficient
  for verification. The original
  cost inventory retains its dated capacity and coordinates. Its new
  independent checks are in the review. LNG Canada's two operating trains
  support the status correction there. The dataset remains a sample.
- Avoid adding possible duplicates at Ras Laffan, Kribi and Singapore.
  IDs are preserved to keep joins stable.

## Comparisons with the cost module

The [comparison](src/worldenergydata/lng_terminals/_data/curated/terminal_cost_comparison.csv)
covers both cost tables. It links 64 seed IDs and identifies 31 cost records
without a seed match. The same project can have separate cost and plant rows.
The comparison lists each link separately and never sums project phases.
Run `python3.12 -m worldenergydata.lng_terminals.cost_comparison` from the
repository root to reproduce the CSV on standard output.

| Facility | Seed MTPA | Cost MTPA | Seed minus cost |
| --- | ---: | ---: | ---: |
| Ras Laffan alias | 77 | 77.1 | −0.1 |
| Freeport | 15.3 | 15 | +0.3 |
| Ichthys | 8.9 | 8.4 | +0.5 |
| Yamal | 17.4 | 16.5 | +0.9 |
| PNG LNG | 6.9 | 6.6 | +0.3 |
| Energía Costa Azul | 3.3 | 3.25 | +0.05 |
| Calcasieu Pass | 11.34 | 10 | +1.34 |

Ras Laffan compares with the operating plant inventory. The other six
compare with projects. Different vintages, precision and design versus
operating ratings can explain differences. For example, the Costa Azul
project is export phase 1 and the seed is bidirectional.

The comparison treats operating and operational as equivalent. Seven
status labels differ after the edits. Plaquemines is under construction
in the seed and operating in the plant inventory. Golden Pass and Arctic
LNG 2 are under construction in the seed and partially operating in the
project table. GTA phase 1 is operational versus partially operating.
Delfin 1 and Argentina LNG are planned versus sanctioned. Ksi Lisims is
planned versus pre-FID. The comparison excludes 12 links with different
scope from both agreement counts.
