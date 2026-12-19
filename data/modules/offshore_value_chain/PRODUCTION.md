# Offshore production tables

Two production tables measure different things. Do not add or rank them together.

- **By operator** counts all the output of the fields a company runs, from
  regulators: BSEE, ANP and Sodir. Operators add up to the published regional
  total within 0.1%.
- **Company reported** counts only the company's own share, worldwide and mostly
  including onshore. `SCOPE` marks the few offshore parts companies publish.

Columns ending in `KBD` are thousand barrels of liquids a day. `KBOED` adds gas as
oil equivalent. `production.add_volumes` and `production.total` raise an error
rather than mix them.

Limits:

- US Gulf operators are the legal entities BSEE lists, so one group can appear
  several times: Shell, Talos and Chevron (which also owns Union Oil and Hess) do.
- ANP stopped publishing well files in bulk after 2023. For 2024 and 2025 each
  Brazilian field keeps its December 2023 operator.
- A Norwegian field counts for the whole year under its operator on 31 December.
- Gas is gross in the US Gulf and Brazil, and sales gas in Norway.
- BP includes its Rosneft share in 2019 and 2020, and excludes it after that.

**World total.** No agency was found to publish a current yearly offshore series. The
[2026 Statistical Review][ei26] has none. EIA and IEA each gave about 27 million
b/d of oil, for 2015 and 2016. For 2024, Rystad Energy says 28.4 and Clarksons
Research says 25.2. All four are estimates. The search log lists
what was checked and what could not be opened.

These tables publish public regulator and company totals by name. The
[operator aggregation policy](../bsee/operator-aggregation-denylist.md) is a
review aid for public safety reports and does not restrict them.

[ei26]: https://assets.kpmg.com/content/dam/kpmgsites/au/pdf/2026/statistical-review-of-world-energy.pdf
