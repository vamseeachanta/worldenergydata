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

Totals are in millions of USD. Pass a positive finite Python or NumPy real number within the group's observed size range, including the endpoints. Use a group name from the table and a `pathlib.Path` for the optional repository root. The Python API rejects numeric strings. Mixed groups under `checks` are for comparison only.

## Read the range

Each project or separately funded phase has equal weight. P10 is the lower tenth percentile, so about one project in ten costs less per unit. P50 is the median. P90 is the upper tenth cutoff. The calculation interpolates between sorted unit costs at position `(count - 1) × probability`, counting from zero.

For three to nine projects the range uses the minimum, median and maximum. P10 to P90 coverage is unavailable. With fewer than three projects only the count is returned.

For each project, remove it, compute the other projects' unit costs and compare the omitted unit cost with their P10 and P90, including ties. This checks every observation, even the extreme sizes. Multiplying by the omitted size gives the same comparison in total dollars. The median error is the median absolute difference between predicted and published costs divided by each published cost, as a percentage. Coverage below 70% gets a failure warning. Budgets, estimates and financing proxies can differ from the final spend.

## Evidence and limits

The calculations take project costs, volumes and historical index values from the registers as given. The source checks below cover specific budget and capacity matches. Other register inputs are assumed as recorded.

### Offshore

The 72 eligible projects give **$8.591 / $16.118 / $26.290 per boe** in provisional 2026 dollars. At 500 MMboe the unrounded rates give low, middle and high estimates of **$4,295.49 million, $8,059.17 million and $13,145.07 million**. The range covered 56 of 72 projects (77.8%) when each was left out in turn. The median absolute percentage error was 28.118%.

The calculation reads the world projects table when available. Otherwise it combines [the 2026 register](../../../data/modules/cost/curated/sanctioned_projects_2026.csv) and [regional filings](SANCTIONED_REGISTER_2016_2026.md). Regional acceptance counts new records meeting the register's evidence requirements. A row outside that count can still supply a development budget and resource estimate for the curve, including an update to an existing project.

Use gross development budgets at the final investment decision (FID) or development plan. Some sources leave ownership unstated. Exclude net shares and budgets covering LNG plants. A gas processing plant alone does not establish liquefaction. Convert local currency at [annual Federal Reserve rates](../../../data/modules/cost/curated/fx_annual_rates.csv). Both readers disclose the conversion and escalation year in `money_year` and its basis in `money_year_basis`. For 32 of 72 projects the FID year substitutes for an unknown statement year.

- Both readers pair the [2019 Balder Future plan](https://varenergi.no/news/plan-to-extend-production-from-the-balder-area-in-the-north-sea-to-2045/) budget of NOK 19.6 billion with 136 MMboe. The [later 143 million barrel estimate](https://varenergi.no/news/update-on-balder-x-project/) includes Ringhorne Phase IV. The original plan gives 19,600 ÷ 8.8001 × 1.184340446 ÷ 136 = $19.396 per boe.
- [Faroe's 2016 Oda plan](https://www.lse.co.uk/rns/FPM/oda-field-development-plan-submission-ocf2oq94t2nbbul.html) pairs NOK 5.4 billion with 42 MMboe. Both readers use that pair, giving 5,400 ÷ 8.3936 × 1.268747883 ÷ 42 = $19.434 per boe. The register's 32.7 MMboe belongs to a [2019 estimate](https://www.offshore-mag.com/field-development/article/16790621/spirit-authorized-to-start-up-oda-offshore-norway) with an investment of NOK 5.5 billion.
- The [2016 Utgard plan](https://www.offshore-mag.com/subsea/article/16768659/statoil-outlines-plan-for-utgard-in-the-north-sea) pairs NOK 3.5 billion with 56.4 MMboe; [Equinor's approval announcement](https://www.equinor.com/news/archive/utgard-byrding-approved-authorities) gives about 56 MMboe. The register cites the [2019 start-up release](https://www.equinor.com/news/archive/2019-09-17-utgard-stream), which repeats the NOK 3.5 billion estimate but gives the later 40 MMboe and NOK 2.6 billion actual spend. Both readers use the plan pair and cite both releases, giving 3,500 ÷ 8.3936 × 1.268747883 ÷ 56.4 = $9.380 per boe instead of $13.226.
- For Kraken, [EnQuest's sanction announcement](https://news.cision.com/enquest-plc/r/interim-management-statement,c9498808) gives 137 MMboe. Its [first-oil announcement](https://www.enquest.com/media/press-releases/article/kraken-first-oil) confirms the original $3.2 billion budget. The curve uses the original figures and cites both releases. The later $2.5 billion forecast and 128 MMboe estimate stay out.

The output lists four offshore projects under `excluded` with sources.

- [Valeura's Wassana decision](https://www.valeuraenergy.com/news/final-investment-decision-on-wassana-field-redevelopment) assigns $120 million to facilities. Drilling is separate. The 20.5 million barrels of total reserves include about 18 million incremental barrels. A comparable development budget and volume are still needed.
- Atlantis Phase 1 is a pre-sanction floor and Tahiti Phase 1 reports investment at first oil.
- For Oseberg Vestflanken 2 the register uses a [2018 restatement](https://www.equinor.com/news/archive/26feb2018-first-well-spud-oseberg-vestflanken2). [Equinor's approval announcement](https://www.equinor.com/news/archive/pdo-oseberg-vestflanken2-sanctioned) puts the original budget at NOK 8.2 billion in 2015 money. The exchange-rate table starts in 2016.

### LNG and data centers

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

The example retains 59 offshore projects.

Supply one dictionary per project with a unique `project`, a `source_url` or a list of `sources` dictionaries with URLs, a total cost and a size. A `sources` cell that is absent, empty, null or NaN falls back to `source_url`, so one table can mix both formats. Rows that pass the numeric checks but lack a valid HTTP(S) citation raise `ValueError`. Use consistent units, scope and money year. Column names must be nonblank strings. The default cost column is `cost`. An optional callable filters rows first. Rows with missing values, text, booleans, masked entries, dates, durations, complex values or nonpositive or nonfinite numbers in either numeric field are omitted. An entirely missing set of values gives a count of zero. An absent key raises `KeyError`.

## Continual improvement

Replace the proxy indices when public sector-specific series cover the full history. Track final spending separately as operators publish it.
