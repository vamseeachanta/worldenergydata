# BSEE safety alert index

`data/modules/hse/safety_alerts/safety_alert_index.csv` lists every row of BSEE's safety alert
listing, read on 19 December 2026: 618 rows, of which 610 are distinct alerts. Each alert is tagged with
the equipment its title names. Alert pages are not opened and no alert text is stored.

| Equipment class | Alerts |
|---|---:|
| Lifting and rigging | 80 |
| Wellheads and conductors | 50 |
| Topsides process | 38 |
| Pipelines | 17 |
| Risers | 15 |
| Mooring lines and station keeping | 7 |
| Jack-ups and liftboats | 2 |
| No equipment class in the title | 409 |

An alert can have more than one class. `manifest.json` holds these counts, the counts by posted year, and the
address, retrieval time and SHA-256 of each of the 13 listing pages.

## Columns

| Column | Meaning |
|---|---|
| `alert_id` | First 12 hex digits of the link's SHA-256 |
| `series`, `number` | `safety_alert` or `safety_bulletin`, and BSEE's number |
| `date_posted` | Date in the listing. Blank for 289 rows, where BSEE gives none |
| `title`, `title_withheld` | Title as listed, or blank and `yes` |
| `equipment_classes` | Classes of the [equipment failure table](equipment-failure-table.md), joined with `;` |
| `tag_rules` | Rule behind each class and the words it matched, as `class/rule=words` |
| `bsee_category` | BSEE's own category, where given |
| `url` | Link to the alert |
| `repeat_of` | `alert_id` of the first row with the same number and title |
| `retrieved_utc` | Time the last listing page was read |

## Before you use it

- **Use the link, not the number, as the key.** Alerts, bulletins and older Pacific Region notices each count from 1.
- **Counts by class are a lower bound.** Only the title is read, and titles such as "Fire" name no equipment.
- **Counts by year cover dated rows only.** 283 distinct alerts have no date.
- **`date_posted` is not the incident date.**
- **Withheld titles.** 40 titles name an operator, contractor, vessel or facility, mostly Pacific Region
  award notices. The link stays as the citation and may contain the name.

## Refresh

```sh
python scripts/hse/build_safety_alert_index.py --raw-dir <empty external folder>
```

The run reads `robots.txt`, paces its requests and keeps the raw pages in the external folder. `--stored` rebuilds
from those pages without a request. It stops and leaves the old index in place if a column moves, a page is missing
or short, a date has another form, or a link appears twice.

Rules are in `TITLE_RULES` in `worldenergydata.safety_analysis.equipment.safety_alerts`. After changing one, rebuild
with `--stored`; a test compares the committed tags with the rules.
