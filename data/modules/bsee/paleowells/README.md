# Lower Tertiary paleontology picks

6,362 picks from wells that reached the Lower Tertiary, from the BSEE and BOEM
paleontology reports. US government data, public domain.

| File | Content |
| --- | --- |
| `Lower Tertiary Wells.txt` | Source records in fixed-width text |
| `Paleowells.csv` | The same records split into columns |

| Column | Meaning | Unit |
| --- | --- | --- |
| First column, no name | Row number from 0 | |
| `Record Type` | Always `P` | |
| `API Well Number` | 12-digit API well number | |
| `Paleo Report ID Number` | Report number for the well | |
| `Total Number of Reports for API` | Reports held for the well | |
| `Measured Depth` | Depth of the pick | ft |
| `True Vertical Depth` | 0 means not given | ft |
| `Definite/Possible`, `At/In` | Certainty and position of the age pick | |
| `Paleo Age` | Age and index fossil | |
| `Definite/Possible`, `At/In` (second pair) | Certainty and position of the ecozone | |
| `Ecozone` | Water-depth zone, 0 to 7; blank in 2,746 rows | |

**Remove duplicates before counting.** The source text repeats 110 records, and so
does the CSV.

The download address and date of the source file were not recorded.
Used by `worldenergydata.bsee.paleowells`.
