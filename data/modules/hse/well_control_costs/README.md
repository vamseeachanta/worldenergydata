# Published costs of offshore blowouts and losses of well control

The table holds 53 events and 144 facts. Of the events, 50 are in scope and
3 are retained to record why they were excluded. The 21 events with published
costs have 66 cost figures in all. Of these, 39 are final, 7 are provisions
and 20 are estimates. This collection makes no comparison between wellhead,
tree or blowout-preventer types.

Final figures include court judgments, settlements, fines, insurance receipts,
the Adriatic IV deductible and the recorded net book value of the liftboat
Mako. They exist for Macondo 2010 (fines, settlements,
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
| `facts.csv` | published fact: water depth, activity, wellhead, deaths, days or dates to control, fire duration, oil spilled, condensate expelled, facility lost |
| `costs.csv` | published cost: amount, scale, currency, money year, what it covers, estimate/provision/final, party |
| `sources.csv` | source: link, publisher, title, publication date, access date, type |
| `fx_rates.csv` | Federal Reserve G.5A annual average exchange rate used for a non-USD cost |

The 100 source IDs reference 99 distinct URLs. The High Island A443 facts and
damage estimate use separate IDs for the same BSEE report. Every fact and
cost carries a quote of under 15 words from its source.
Trade press appears only where it reports a court, regulator or company
figure, and the source row names that official source.

Load and check: `python -m worldenergydata.cost.well_control_costs --root .`
(counts), `--table events` (one wide row per event) or `--table costs`
(each cost with its 2026 USD value where available). Redirected CSV uses UTF-8.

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
  For Macondo, [BP's 2010 charge](https://www.sec.gov/Archives/edgar/data/313807/000095012311021108/u10175e20vf.htm)
  (`macondo-2010-c04`) includes a provision for the Clean Water Act penalty.
  The [civil settlement](https://www.justice.gov/archives/opa/pr/us-and-five-gulf-states-reach-historic-settlement-bp-resolve-civil-lawsuit-over-deepwater)
  (`c07`) and its penalty (`c08`) cover that same liability. Each row links
  back to the others even though the final penalty differs from the provision.
- The 2010 charge also covers the trust that funded up to USD 1 billion in
  [early restoration](https://www.sec.gov/Archives/edgar/data/313807/000119163811000511/bp201104276k.htm).
  The [Justice Department](https://www.justice.gov/archives/opa/pr/us-and-five-gulf-states-reach-historic-settlement-bp-resolve-civil-lawsuit-over-deepwater)
  includes that commitment in natural resource damages (`c09`), so `c04`
  and `c09` overlap in part.
- BP included the criminal agreement (`c06`) in its
  [2012 litigation and claims provision](https://www.sec.gov/Archives/edgar/data/313807/000119312513093347/d441093d20f.htm).
  The [2018 cumulative claims figure](https://www.sec.gov/Archives/edgar/data/313807/000162828019003618/a31122018bp20fcomb.htm)
  (`c03`) therefore overlaps `c06`.
- For Adriatic IV, the [USD 40 million net proceeds](https://www.sec.gov/Archives/edgar/data/1038914/000119312505041768/d10k.htm)
  (`c01`) plus the owner's [USD 10 million deductible](https://www.sec.gov/Archives/edgar/data/1038914/000119312504136871/d8k.htm)
  (`c03`) equal the USD 50 million insured value. The two amounts are
  complementary. Do not add the book value (`c02`) to the proceeds.
- `amount_basis = per_day` marks a daily rate (Elgin 2012). It is not a total.
- The money year is the year the figure is stated in. A cumulative figure is
  recorded once, in the year it was stated.
- The table excludes the 1969 California suit, the US claims pending for
  Ixtoc I and Taylor's denied claim against the Oil Spill Liability Trust Fund.
  It includes the Fund's own costs as an estimate (see Gaps).

## Reading the events

- The export shows spill notes next to their measurements. For
  [Taylor MC-20](https://www.bsee.gov/newsroom/library/incident-archive/taylor-energy-mississippi-canyon/fact-sheet),
  55 bbl/day is the highest daily sheen volume in the reports of Taylor
  Energy's contractors since September 2014. The fact sheet gives the
  average daily volume on the sea surface over the last seven months it
  covers as just over 2 bbl. NOAA's National Centers for Coastal Ocean
  Science
  [estimated the flow from the site at 9 to 108 bbl/day](https://coastalscience.noaa.gov/news/mc20report/)
  (24 June 2019), above Taylor Energy's earlier estimate of three to five
  gallons a day. The export shows both figures.
- At [Eugene Island 107](https://www.bsee.gov/sites/bsee.gov/files/panel-investigation/incident-and-investigations/panel-report-2004-048.pdf#page=9),
  the operator estimated that the well expelled 10 bbl of condensate.
  The report assumes most reached the ocean. The export records the
  estimate in `condensate_expelled` and leaves `oil_spilled` blank because
  the marine discharge volume is unknown.
- `value_basis = inferred` marks our reading, not the source's words. It is
  used only for a surface wellhead where the source places it on a wellhead
  platform (Montara, Elgin). Days to control are derived from the event date
  and each published control date only when no source states the count.
  The event table marks those days "(derived from dates)" and lists one count
  per milestone (for example Hercules 265: flow stopped, surface plugs set,
  relief well completed). `control_notes` gives what each date marks.
  For Macondo, EPA reports 87 days through capping on 15 July 2010.
  Subtracting the 20 April date gives 86 elapsed days, or 87 counting both
  dates. The separate 19 September declaration that the well was killed
  comes from paragraph 212 of the court's Phase Two findings.
- `fire_duration` is how long a fire burned, not time to control. Hercules
  265 burned 71 hours from about 22:50 on 23 July 2013. The panel report puts
  natural bridging at 21:45 on 26 July, while its own summary and the BSEE
  chronology say the flow had stopped by 25 July; both dates are kept and
  flagged.
- Read `facility_lost` with `facility_lost_notes`. For KS Endeavor the loss
  refers to the liftboat Mako alongside the rig. The rig's fate is unknown
  in this dataset. Ensco 51 (Eugene Island 284, 2001) has no loss flag.
  The investigation reports damage to the substructure and derrick, and
  [ENSCO reported the rig's return to service](https://www.sec.gov/Archives/edgar/data/314808/000031480803000012/exhibit99i.htm).

## Checks

`load` accepts a folder `Path`. Omit it to use the default data directory.
Each UTF-8 CSV must have the expected header in order and each nonblank
record must have exactly that many fields. Quote fields containing commas.
The CLI reports the file and line of a malformed row before any export.

`validate`, `event_table` and `cost_table` accept a `Dataset` containing five
lists or tuples of the corresponding records, with text in every field. Events,
costs and sources require at least one row. Every event, cost and source ID,
including references, must start with an ASCII letter or digit. Subsequent
characters may also be dots, hyphens or underscores. Blank IDs and the words
`NaN`, `None` and `null` in any case fail before uniqueness and link checks.
Amounts and rates must be plain positive decimals that remain finite
after scaling or inversion. Each non-USD cost requires one matching
currency-year rate. Water depth, spill volume or rate, expelled condensate
and time to control accept unsigned decimals or ranges from low to high.
Expelled condensate uses `bbl`. Control dates must be valid calendar dates
on or after the event date. Both exports call `validate` and reject
invalid datasets before writing any rows. The optional
project root for `cost_table` is a `Path`. Omit it to use the data resolver.
`main` takes a sequence of nonblank text arguments and defaults to the process
arguments. Explicit `None` is invalid for the folder, root and argument sequence.
An out-of-range conversion raises `ValueError`. The CLI exits with status 1
if an input file cannot be read or validation or conversion fails.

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
  The Grand Isle 90 and 93 links follow the dates in the event notes.
  A swap of the blocks and leases between 8 August and 14 November 2002
  is **assumed**. The raw extract is outside version control.
  All 35 links match a row of the published
  [IncInvRawData file](https://www.data.bsee.gov/Other/Files/IncInvRawData.zip)
  on date, area block and lease (checked 31 Dec 2026).
- `safety_alert:<alert_id>`, from `data/modules/hse/safety_alerts/safety_alert_index.csv`.
- `equipment_case:<id>`, from the safety-analysis public case register.
- `hse_offshore:<event_id>`, from `data/modules/hse/offshore/sample.json`.

## Gaps

- No published cost was found for Usumacinta 2007, Ekofisk Bravo 1977, Santa
  Barbara 1969, Main Pass 41 1970, Bay Marchand 1970 or most US investigation
  reports. Online availability of US district reports before 2005 is
  **assumed** to be limited. Coverage has not been verified.
- [Paragraph 73 of the Taylor guarantors complaint](https://storage.courtlistener.com/recap/gov.uscourts.laed.271505/gov.uscourts.laed.271505.1.0.pdf#page=17)
  reports **more than USD 128,367,063.57** in unreimbursed removal costs
  and interest (`taylor-mc20-2004-c06`). The amount recovered from the
  guarantors is unknown.
- Pages that would not open were not cited. They include the Montara
  Commission of Inquiry report, the Federal Court judgment [2023] FCA 143,
  the PTTEP and KS Energy annual reports, several US Justice Department
  releases and the Hercules Offshore 2013 annual report.
- Macondo's wellhead type is blank: no opened source states it in words.

## Continual improvement

- Read the scanned 1996-2000 regulator reports with OCR to add their damage figures.
- Open the Montara inquiry and the court judgments from an official copy and replace trade-press citations with the originals.
- Extend the index coverage before 1998 so older costs can be restated.
