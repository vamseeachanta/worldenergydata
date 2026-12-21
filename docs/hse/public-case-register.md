# Public case register

## Summary

The register holds 24 investigated public incidents, at least two for each
equipment class. Each case gives what failed, the cause the investigation
states, what it ruled out, the lessons and the consequences, with the PDF page
for every statement. The [HSE report appendix](equipment-failure-table.md) takes
its illustrative cases from here.

## Revision history

| Revision | Date | Change and reason |
|---|---|---|
| Initial | 2026-12-18 | 20 cases added to the four mooring cases so that every equipment class has cited cases ([#1932](https://github.com/vamseeachanta/worldenergydata/issues/1932)). |

## Cases held

| Equipment class | Cases | Mechanisms stated by the investigations |
|---|---|---|
| Risers | 9 | Contact by a vessel, overload, corrosion, hydrogen embrittlement, natural force, equipment failure |
| Mooring lines | 4 | Overload, hydrogen embrittlement, fatigue, incorrect operation |
| Pipelines | 3 | Outside force (two), corrosion |
| Jack-ups and liftboats | 2 | Overload, natural force |
| Lifting and rigging | 2 | Corrosion, equipment failure |
| Wellheads and conductors | 2 | Corrosion (two) |
| Topsides process | 2 | Internal corrosion, incorrect operation |

Riser cases by type: steel catenary 1, drilling 3, production 2, subsea jumper 3.
The table's vocabulary counts subsea jumpers with risers.

## Gaps

- **Flexible risers:** no case. No BSEE report read covers one. A Norwegian
  investigation of a flexible riser leak in 2011 exists, but its original report
  was not found on the regulator's site. A Brazilian regulator's alert on a
  production riser that parted could not be downloaded (no connection on
  2026-12-18).
- **Steel lazy-wave risers:** no public investigated case was found.
- **Floating production vessels:** both topsides cases are fixed platforms.
- **Jack-ups:** both cases are liftboats, not drilling jack-ups.

## How the cases were chosen and checked

- The search covered the BSEE district reports (543 files that could be
  downloaded from 584 links, 2014 to 2026), the BSEE panel reports and the
  reports of the National Transportation Safety Board (NTSB).
- Statements are original paraphrase of at most 60 words. A mechanism is set only
  where the report states it, and words such as "likely" are kept.
- A second reader compared every statement with the page cited. Ten of the 124
  statements were reworded as a result and one was added.
- Operators, contractors, vessels and facilities are not named. Where the file
  address of a report carries a company name, the case links to the regulator's
  listing page; the date, the block and the SHA-256 identify the report.
- The report files are kept outside git with their URL, retrieval time (UTC) and
  SHA-256.

## Reading the register

```python
from worldenergydata.safety_analysis.equipment import load_cases

risers = [c for c in load_cases() if c.equipment_class == "riser"]
print(risers[0].what_failed.cite())
```

The report appendix shows three cases. Name them with `--case-id`; without it the
first three of the class are used. To add a case, see
["Adding a case"](equipment-failure-table.md#adding-a-case).
