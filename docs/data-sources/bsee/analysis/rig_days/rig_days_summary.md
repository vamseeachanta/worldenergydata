# Rig days summary

Published day totals for well 608124009500, kept as data for the day basis
comparison. Analysis code reads fixed lines in this file, so keep line
numbers stable when editing.

Drilling days run from spud to total depth. Every day after total depth,
including logging, appraisal and suspension, counts as completion.
The weekly activity remarks cover operations after total depth.

Line 18 holds the published totals by weekly activity code.
Line 25 holds the drilling day formula.
Line 33 holds the preferred completion day formula.

## Summary

- Rig days by weekly activity code
{"COM": 87, "DRL": 151, "PND": 49, "TA": 21}

- Rig days by milestone
{"drilling_days": 156, "completion_days": null, "rig_days": 156}

### Drilling days

Drilling_days = (td_date - spud_date) + 1

### Completion days

Three candidate methods for completion days:
method 1: Completion days = COM + PND + TA
method 2: completion days from the full weekly record span:
 completion days = max(WAR_END_DT) - min(WAR_START_DT) - drilling_days
method 3: Completion days = max(WAR_END_DT) - td_date + 1 (preferred method)

## Related notes

- [Rig days by weekly activity record](rig_days_by_WAR.md)
- [Rig days by milestone](rig_days_by_milestone.md)
