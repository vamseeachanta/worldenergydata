# Offshore wind cost series and policy events

`worldenergydata.wind.offshore_charts` reads two small files in
`data/modules/wind/`, checks them and draws one chart from each.

```bash
python -m worldenergydata.wind.offshore_charts data/modules/wind OUT_DIR
```

## `irena_offshore_installed_cost_2010_2024.csv`

Global weighted average total installed cost of offshore wind, in 2024 US dollars
per kW, by year of commissioning.

- **Source.** IRENA, *Renewable Power Generation Costs in 2024*, Abu Dhabi, July
  2025, ISBN 978-92-9260-669-5. Yearly values are the printed labels of Figure 4.7
  (page 118) and match those of Figure 4.1. Table S1 gives the 2010 and 2024 values
  and the 48% fall. Read on 18 December 2026 from the
  [full report](https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2025/Jul/IRENA_TEC_RPGC_in_2024_2025.pdf).
- **Reuse.** The report states that its material "may be freely used, shared, copied,
  reproduced, printed and/or stored, provided that appropriate acknowledgement is
  given of IRENA as the source and copyright holder".
- **Limits.** The average follows the mix of countries building in each year, so it
  is not the cost trend of any one market. This file is separate from the IRENASTAT
  capacity and generation loader in `energy_mix`.

## `offshore_wind_policy_events.csv`

Dated policy, auction and court events that moved offshore wind projects, 2010 to
2026, as known on 18 December 2026.

| Column | Meaning |
| --- | --- |
| `date` | `YYYY-MM-DD`, or `YYYY-MM` or `YYYY` when the event spans a period |
| `region`, `type` | Where, and which lever: lease, tax credit, permit, stop-work, contract, auction, court, target |
| `effect` | `helps`, `hurts` or `mixed`: the direct effect on building projects. This is a judgement by the author, not a source statement or a view on the policy |
| `event` | One or two plain sentences |
| `source_urls` | One or more public pages, separated by spaces |
| `figure_*` | Order and short text in the chart; empty for events in the table only |

The list is a selection, not a complete record. Court cases were still open on the
date above.
