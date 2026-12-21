# SYNTHETIC: invented sample incidents

**These 65 rows are not real incidents.** They were written by hand to demonstrate
the analysis tools. The vessels, dates, places and deaths are made up. Do not
quote them, count them or publish them as evidence.

They are marked three ways, so that a copy is still recognisable:

- the folder is named `synthetic`;
- each file name starts with `synthetic_`;
- each row has `data_status = synthetic` in its first column.

`worldenergydata.marine_safety.synthetic.refuse_synthetic` recognises any of the
three. The incident report loader (`scripts/marine_safety/incident_inputs.py`) and
`marine-safety db seed` call it and stop with an error, so no report or database
can be built from these files. `tests/unit/marine_safety/test_synthetic_samples.py`
checks this.

| File | Rows | Content |
| --- | ---: | --- |
| `synthetic_fatality_incidents.csv` | 20 | Crew deaths, with cause |
| `synthetic_foundering_incidents.csv` | 15 | Vessel losses, with deaths |
| `synthetic_hatch_incidents.csv` | 30 | 20 hatch faults, and 10 control rows with severity `None` |

Read only by `notebooks/quickstart_marine_safety.py`, which labels every chart
as synthetic. The hurricane mooring infographic that once quoted these rows was
withdrawn (issue #2344).

For real incidents, see the sources in
[`data/modules/hse/source_inventory.yml`](../../hse/source_inventory.yml).
