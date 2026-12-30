# Rough project cost estimates

Use the range for a group with the same scope as the proposed project. The low, middle and high totals describe how published unit costs vary. The coverage beside each total tells you how often the range included a project left out of the calculation.

Run from the repository root. The first command returns all groups and the checks against the hand calculation. The second estimates an LNG plant with capacity of five million tonnes a year.

```sh
python -m worldenergydata.cost.cost_curve
python -m worldenergydata.cost.cost_curve lng_plant 5
```

| Group for `estimate(size, group)` | Size | Unit cost |
|---|---|---|
| `offshore` | Recoverable resource in million barrels of oil equivalent (MMboe) | USD per boe |
| `lng_plant`, `lng_with_field`, `lng_unknown`, `lng_epc_only` | Million tonnes a year (Mtpa) | USD per tonne of annual capacity |
| `campus_with_it`, `campus_without_it`, `campus_unknown` | Reported megawatts (MW) | Million USD per MW |

Totals are in millions of USD. Pass a positive finite Python or NumPy real number within the group's observed size range, including the endpoints. The Python API rejects numeric strings. Mixed groups under `checks` are for comparison only.

## Read the range

Each project or separately funded phase has equal weight. P10 is the lower tenth percentile, so about one project in ten costs less per unit. P50 is the median. P90 is the upper tenth cutoff. The calculation interpolates between sorted unit costs at position `(count - 1) × probability`, counting from zero.

For three to nine projects the range uses the minimum, median and maximum. P10 to P90 coverage is unavailable. With fewer than three projects only the count is returned.

For each project, remove it, compute the other projects' unit costs and compare the omitted unit cost with their P10 and P90, including ties. This checks every observation, even the extreme sizes. Multiplying by the omitted size gives the same comparison in total dollars. The median error is the median absolute difference between predicted and published costs divided by each published cost, as a percentage. Coverage below 70% gets a failure warning. Budgets, estimates and financing proxies can differ from the final spend.

## Evidence and limits

- Offshore uses the world projects table when present. Until then it takes sanctioned rows from [the 2026 register](../../../data/modules/cost/curated/sanctioned_projects_2026.csv) and [regional filings](SANCTIONED_REGISTER_2016_2026.md). The original Balder budget comes from staging and the volume from the register. Local currency amounts use [annual Federal Reserve rates](../../../data/modules/cost/curated/fx_annual_rates.csv) for the statement year. Net shares and projects that include LNG plants are excluded. A gas processing plant alone does not establish liquefaction. Some sources leave the ownership basis unstated. The range uses budgets for the final investment decision (FID) or development plan, including original budgets quoted in later releases. Atlantis Phase 1 (a pre-sanction floor) and Tahiti Phase 1 (an investment reported at first oil) stay in the register but are listed under `excluded` with their reason and sources. Without them the 2026-dollar range is $8.10 / $15.87 / $26.15 per boe from 74 projects, covering 58 of 74 (78.4%) when each was left out. Both input paths report `money_year_basis`. For 32 of the 74 projects the cost statement year is unknown, so the calculation uses the FID year. For Oseberg Vestflanken 2 it uses the original NOK 8 billion budget and assumes the year of its [2018 restatement](https://www.equinor.com/news/archive/26feb2018-first-well-spud-oseberg-vestflanken2) for conversion and escalation.
- [LNG terminals](../../../data/modules/cost/curated/MEGAPROJECTS_LNG_EXPORT_TERMINALS.md) use the latest cost where available, otherwise the announcement. The plant group can include pipelines, interest or reserves. Engineering, procurement and construction contracts have their own group.
- [Data centers](../../../data/modules/cost/curated/MEGAPROJECTS_DATA_CENTER_CAMPUSES.md) use announced campus costs. The 30 December hand calculation includes the Northern Indiana multi-site programme. The estimates exclude programmes and list two campuses under `excluded`. Microsoft Fairwater's $7.3 billion covers two facilities while its 2,347 MW describes the projected full campus. For AWS New Carlisle, [Indiana's 2024 announcement](https://www.iedc.in.gov/events/news/details/2024/04/25/gov.-holcomb-announces-amazon-web-services-plans-to-invest-11b-to-create-a-new-data-center-campus-in-northern-indiana) gives no MW for the $11 billion pledge. [Epoch AI](https://epoch.ai/data/ai-data-centers/directory/anthropic-amazon-new-carlisle) projects 1,925 MW of IT power for early 2028. [Amazon's later announcement](https://www.aboutamazon.com/news/company-news/amazon-15-billion-indiana-data-centers) does not tie that projection to the pledge. Both campuses remain in the 22-campus hand check.
- For campuses with unknown equipment scope, the range covers 12 of 18 projects (66.7%) in both nominal and 2026 dollars, below the 70% threshold. In 2026 dollars P10, P50 and P90 are $6.542, $11.432 and $42.275 million per MW. The median absolute percentage error is 29.2%. At 100 MW the low estimate is $654.17 million using unrounded unit costs. Only explicit equipment flags place a campus in the groups with or without computers. Check the capacity basis before comparing facility power with IT load.
- LNG and campus inputs must be in USD. The nominal comparison mixes reporting years. The [escalation calculation](ESCALATION.md) uses the selected cost's money year and the public machinery and drilling index blend as a proxy for these sectors. The 2026 indices are provisional. Project entries identify each source and its recorded access date. The source register flags unavailable pages as unconfirmed.

## Using another table

```python
from worldenergydata.cost.cost_curve import cost_curve, estimate

result = estimate(500, "offshore")
curve = cost_curve(result["projects"], "size", lambda row: row["size"] <= 500,
                   cost_column="usd_2026")
```

Supply one dictionary per project with a unique `project`, a `source_url` or a list of `sources` containing URLs, a total cost and a size. Use consistent units, scope and money year. Column names must be nonblank strings. The default cost column is `cost`. An optional callable filters rows first. Rows with missing values, text, booleans, masked entries, dates, durations, complex values or nonpositive or nonfinite numbers in either numeric field are omitted. An entirely missing set of values gives a count of zero. An absent key raises `KeyError`.

## Continual improvement

Replace the proxy indices when public sector-specific series cover the full history. Track final spending separately as operators publish it.
