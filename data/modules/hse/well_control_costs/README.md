# Published costs of offshore blowouts and losses of well control

The table holds 53 events. 50 are in scope and 3 are not (they are kept so
the decision is recorded). 21 events have at least one published cost, and
there are 66 cost figures in all: 39 are final, 7 are provisions and 20 are
estimates. This is data collection only. It draws no conclusion and does not
compare wellhead, tree or blowout-preventer types.

Final figures are court judgments, settlements, fines imposed and paid, and
insurance amounts received. They exist for Macondo 2010 (fines, settlements,
rig insured value), Taylor Energy Mississippi Canyon 20 (2022 consent decree),
Montara 2009 (fine, class-action settlement), Frade 2011 (fines,
settlement), Penglai 19-3 2011 (compensation), Hercules 265 2013 (insurance,
regulator penalties), Elgin 2012, Snorre A 2004 and Gullfaks C 2010 (fines),
Adriatic IV 2004 and KS Endeavor 2012 (insurance on lost units), and two
regulator penalties for Gulf of Mexico events (High Island A443 2012, Ship
Shoal 225 2013). Provisions are company charges that could still change
(BP for Macondo, PTTEP for Montara, the Taylor decommissioning trust). Every
other figure is an estimate. These include the damage amounts on US
regulator investigation forms and the 1982 federal estimates for Ixtoc I.

## Files

| File | One row per |
|---|---|
| `events.csv` | event: id, name, date, country, area, in scope or not, links to repository records |
| `facts.csv` | published fact: water depth, activity, wellhead, deaths, days or dates to control, fire duration, oil spilled, facility lost |
| `costs.csv` | published cost: amount, scale, currency, money year, what it covers, estimate/provision/final, party |
| `sources.csv` | source: link, publisher, title, publication date, access date, type |
| `fx_rates.csv` | Federal Reserve G.5A annual average exchange rate used for a non-USD cost |

Every fact and cost carries a quote of under 15 words from its source.
Trade press appears only where it reports a court, regulator or company
figure, and the source row names that official source.

Load and check: `python -m worldenergydata.cost.well_control_costs --root .`
(counts), `--table events` (one wide row per event) or `--table costs`
(each cost with its 2026 USD value).

## 2026 US dollars

The 2026 value is computed, not stored. A non-USD amount is converted at the
G.5A annual average for its money year. Then it is escalated with the
repository's escalation code (`CostEscalator.factor(..., public_only=True)`,
the BLS machinery and drilling producer-price blend; see
`docs/modules/cost/ESCALATION.md`). That is a capital-cost index, and using it
for fines and claims is a method assumption. The 2026 index points are
partial-year means. A money year gets a 2026 value only where the held
index covers it without extrapolation, which is 1998 to 2026. Earlier money
years get none (Eugene Island 215 1971, Ixtoc I 1982), and the loader never
uses the escalator's one-year extrapolation (so 1997 gets none either). Money
years after 2026 are refused. Each converted row's `usd_2026_note` repeats the
escalator's caveats, including the provisional partial-year warning.

## Reading the costs

- Rows listed in `overlaps_with` count the same money in full or in part
  (a cumulative charge and its parts, a fine at face value and as paid, one
  settlement in two currencies). Do not add them.
- `amount_basis = per_day` marks a daily rate (Elgin 2012). It is not a total.
- The money year is the year the figure is stated in. A cumulative figure is
  recorded once, in the year it was stated.
- Amounts that were claimed but not awarded are left out: the 1969 California
  suit, the US claims pending for Ixtoc I, and Taylor's denied claim to the
  Oil Spill Liability Trust Fund.
- `value_basis = inferred` marks our reading, not the source's words. It is
  used only for a surface wellhead where the source places it on a wellhead
  platform (Montara, Elgin). Days to control are derived from the event date
  and each published control date only when no source states the count.
  The event table marks those days "(derived from dates)" and lists one count
  per milestone (for example Hercules 265: flow stopped, surface plugs set,
  relief well completed). `control_notes` gives what each date marks.
- `fire_duration` is how long a fire burned, not time to control. Hercules
  265 burned 71 hours from about 22:50 on 23 July 2013. The panel report puts
  natural bridging at 21:45 on 26 July, while its own summary and the BSEE
  chronology say the flow had stopped by 25 July; both dates are kept and
  flagged.
- `facility_lost` is recorded only where a source says the unit was lost or
  kept. Ensco 51 (Eugene Island 284, 2001) has none: its substructure and
  derrick were destroyed, but ENSCO returned the rig to service after repair.

## Checks

`validate` refuses a dataset that would give a wrong or missing result: an
empty events, costs or sources table; an amount or exchange rate that is not a
plain positive decimal (so NaN, inf, blank and zero fail); a repeated
currency-year rate; a control date before the event date; and any field that
is not text.

## Scope

In scope: an offshore blowout or loss of well control, at any stage. Out of
scope and recorded: Vermilion 380 2010 (the investigation panel found a
heater-treater fire with all wells shut in), and Green Canyon 236 2005 and
Walker Ridge 578 2014 (kicks, shut in). Piper Alpha 1988 is not a blowout and
is not listed. Penglai 19-3 is in scope for the platform C well kick of 17
June 2011. Its compensation covers both seep incidents and cannot be split.

## Links to repository records

`repo_links` holds:

- `bsee_incinv:<date>|<area block>|<lease>`, the key of a BSEE incident
  investigation record (IncInvRawData, `worldenergydata.hse.report_index`).
  The repository's copy of that file puts the Grand Isle 90 and 93 blocks of
  2002 on the other's date; the event scope notes say so.
- `safety_alert:<alert_id>`, from `data/modules/hse/safety_alerts/safety_alert_index.csv`.
- `equipment_case:<id>`, from the safety-analysis public case register.
- `hse_offshore:<event_id>`, from `data/modules/hse/offshore/sample.json`.

## Gaps

- No published cost was found for Usumacinta 2007, Ekofisk Bravo 1977, Santa
  Barbara 1969, Main Pass 41 1970, Bay Marchand 1970 or most US investigation
  reports. Panel reports seldom state a dollar figure, and US district reports
  from before 2005 are not online.
- Pages that would not open were not cited. They include the Montara
  Commission of Inquiry report, the Federal Court judgment [2023] FCA 143,
  the PTTEP and KS Energy annual reports, several US Justice Department
  releases and the Hercules Offshore 2013 annual report.
- Macondo's wellhead type is blank: no opened source states it in words.

## Continual improvement

- Read the scanned 1996-2000 regulator reports with OCR to add their damage figures.
- Open the Montara inquiry and the court judgments from another mirror and replace trade-press citations with the originals.
- Extend the index coverage before 1998 so older costs can be restated.
