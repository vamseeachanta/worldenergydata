# Subsea equipment geometry investigation

The companion `subsea_equipment_observations.csv` records seventy-four public-source
observations, one untranscribed research entry and eight explicit gaps. The observations support source discovery
and preliminary stack-up investigation. Suitability as engineering analysis
inputs is NOT_EVALUATED: configuration, assembly boundaries and mass basis
require confirmation from drawings. No universal geometry range is established.

## Revision history

| Revision | Date | Change and reason |
|---|---|---|
| A | 2026-10-19 | Add source-specific completion-package observations and explicit geometry gaps to prevent unsupported stack-up inputs. |

| B | 2026-10-21 | Distinguish known untranscribed research from bounded-search gaps; correct component weight provenance. |
| C | 2026-12-24 | Transcribe the four BSEE-hosted regulator-report values; narrow the untranscribed entry to the contractor-sheet weights. |
| D | 2026-12-24 | Transcribe the subsea flex-joint outer diameter, estimated weight and angular spring rate for six ratings from the manufacturer-hosted manual. |
| E | 2026-12-25 | Transcribe the twenty published 18-3/4 in subsea flex-joint overall heights (Table 1.1) by rating and end flanges. |
| F | 2026-12-25 | Transcribe the outer diameter, estimated weight and angular spring rate of the five diverter (upper) flex joints from the manufacturer-hosted manual. |
| G | 2026-12-25 | Transcribe the diverter flex-joint envelope Dim. A and Dim. B (Table 1.1, Figure 1-2) for the five joints. |

## Dataset contract

The authoritative collection is maintained here with the riser component data.
The CSV is a separate observation table; it neither replaces the generic
`drilling_riser_components.csv` rows nor promotes those rows to sourced facts.
An observation ID identifies one parameter from one source. Equipment classes
use component, bore, pressure rating and generation; missing class attributes
are stated explicitly. Ram count is included for the requested BOP/LMRP search
scope and is not applicable to the completion packages. Classes are not keyed
to a deployment. Source-specific observations do not characterize every member
of a class.

`REPORTED` means the fact appears in the cited document, not that the input is
qualified for analysis. Confidence `A` means manufacturer-hosted literature;
`B` means a regulator-hosted report. Unit `ton_unspecified` records a figure
published in tons whose ton type is not stated; it is not converted.
`NOT_FOUND` means no value was established in the bounded pass, not that the
quantity is zero or absent from every public source. `NOT_TRANSCRIBED` means
research identifies a published value but it has not been transcribed into this
table; it does not assert that no public value exists. `NOT_EVALUATED` denotes
unestablished confidence or intended-use eligibility. `NOT_REPORTED` in `range`
means no range was supplied. `ft_in` preserves feet-and-inches text without
conversion. No equations, inferred constants, design limits or conversions are
used. Each row carries its public URL, document, page/table and retrieval date.

## Sources and unresolved configuration

- [Trident-OVS Light Well Intervention System](https://www.trendsetterengineering.com/files/864/),
  H013638, June 2022, Equipment Specifications on page 2: EDP envelope and
  deployed weights. The kilogram figures are transcribed directly; the sheet's
  `T` unit is not interpreted. Deployed weight is not identified as dry or
  submerged. The LRP entry includes its connector.
- [Trident Modular Intervention System](https://www.trendsetterengineering.com/files/862/),
  undated, Specifications on page 2: combined package dimensions and weight.
  The dimensional axes are labelled. The relationship to the OVS configuration
  and the weight discrepancy are unresolved. Neither sheet supersedes the
  other in this table. Values shall not be combined into a synthetic assembly.
- [BSEE Well Information](https://www.data.bsee.gov/Main/Well.aspx),
  accessed 2026-10-19: the inspected index provides well-data and submission
  discovery. It does not itself establish equipment dimensions. The gap rows
  are investigation targets, not findings about all underlying filings.
- [DNV Report EP030842, Vol. I Final Report](https://www.bsee.gov/sites/bsee.gov/files/research-guidance-manuals-or-best-practices/fact-sheet/dnvreportvoli1.pdf),
  20 March 2011, prepared for the regulator and hosted by BSEE, retrieved
  2026-12-24. Page 15 gives the stacked LMRP and lower BOP as approximately
  57 ft in overall height and approximately 400 tons combined; page 21,
  section 5.5, gives approximately 190 tons for each of the two units. The
  passages state neither bore, rating, ton type nor air/water basis, and the
  report does not reconcile 2 x 190 with 400. The four values are recorded as
  published, without bore or rating in their class and without derivation.
- [Oil States Technical Manual for Subsea FlexJoint Assembly](https://oilstates.com/wp-content/uploads/Subsea-Flexible-Joint-Technical-Manual.pdf),
  TM-0001 Rev. L, 19 May 2015, retrieved 2026-12-24. Table 1.2 (pp.1-7 to
  1-12) gives, for each of the 2.0, 2.5, 3.0, 3.5, 5.0 and 6.0 ksi joints,
  one Maximum Outer Diameter, one Estimated Final Weight and one Angular
  Spring Rate stated at 10 degrees rotation. Each value covers every bore the
  table lists for that rating, 18-3/4 in included. The US customary values
  are transcribed, as the manual says they govern. The outer diameter is not
  treated as a drag diameter. The weight is the source's own estimate on an
  unstated basis. Table 1.1 (pp.1-5 and 1-6) gives typical overall
  heights by top and bottom API flange rating; the twenty published cells
  of the 18-3/4 in column are transcribed, with each printed mixed fraction
  written as its exact decimal (60-1/4 in is 60.25 in). Cells printed as
  a dash or NA are not transcribed, and no height is filled in for them.
  The table footnote bases the dimensions on API 6B or 6BX flanges.
- [Oil States Technical Manual for Diverter II FlexJoint Assembly](https://oilstates.com/wp-content/uploads/Diverter-Flexible-Joint-Technical-Manual.pdf),
  TM-0005 Rev. G, 5 June 2015, retrieved 2026-12-25. Table 1.2 (pp.1-5 to
  1-9) gives, for each of the Diverter II -1, -2, -3, -5 and -8 joints, one
  Maximum Outer Diameter, one Estimated Final Weight and one Angular Spring
  Rate stated at 15 degrees rotation. The -1 and -2 joints have a 23 in
  bore; the -3, -5 and -8 joints have a 21 in bore. All five list a 500 psi
  maximum operating pressure, so each class also carries the published
  Maximum Tension (500,000 lb to 4,000,000 lb), which is what separates
  -1 from -2 and -3 from -5. The US customary values are transcribed, as
  the manual says they govern. The 15 degree spring rates are a separate
  parameter from the subsea joints' 10 degree rates and are not compared
  with them. Each outer diameter equals Table 1.1 Dim. C. Table 1.1
  (p.1-4) also prints Dim. A and Dim. B for each joint, transcribed in
  inches as printed (43.46 to 50.63 in and 37.08 to 46.24 in). Figure 1-2
  labels them only by letter: it draws both along the joint axis, A between
  the outermost drawn ends and B between the outer ends of the retainer
  studs (nut rows). B is therefore not a housing length. The manual says
  unit length depends on the end connections; the figure draws none, so A
  is assumed to exclude them and is not an installed length.
- The 2026-10-11 research record in the linked subsea geometry investigation
  also identifies contractor rig-sheet whole-stack weights (rows 1 and 4).
  That entry stays NOT_TRANSCRIBED: transcription needs a restricted-label
  note per fact, and rig names must not enter this table. No labelled height
  or LMRP mass for the 18-3/4 in 15,000 psi class is in that record (its gaps
  1 and 4), so those two rows are NOT_FOUND.

Only individual attributed facts and links are retained; source PDFs, images
and substantial text are not redistributed. No reuse licence is asserted.
Source editions are recorded where printed; the modular sheet is undated.
Retrieval dates do not establish current manufacture or equipment availability.

## Coverage and next evidence

Coverage by water depth and equipment configuration is not quantified. No BSEE
filing census or APD/WAR schema audit has been completed in this dataset.
The regulator-report stack height and weights are transcribed for one stack
whose bore and rating the cited passages do not state; contractor-sheet
whole-stack weights remain NOT_TRANSCRIBED. Assembly boundaries, configuration
and mass basis remain unverified for analysis; a published weight is not
automatically a dry mass. The eight gaps, including separate LMRP height and
mass for the 18-3/4 in 15,000 psi class, remain NOT_FOUND. Frame widths, submerged
mass and subsea flex-joint stiffness away from 10 degrees also require further evidence beyond the CSV
rows. Diverter flex-joint lengths with end connections fitted are not published in the manual. Derived hydrodynamic checks remain NOT_EVALUATED pending sourced geometry
and an applicable method.

Further collection will require manufacturer drawings with defined assembly
boundaries and exact configuration attributes. The separate completion-package
sheets require reconciliation before an analysis input can be selected. No
licensed-standard parameters or text are copied. API 16A, 16D, 16Q, 17G and
ISO 13628-7 scope metadata remain later collection work.

Related database work: [riser classes](https://github.com/vamseeachanta/worldenergydata/issues/1138)
and [component CSV alignment](https://github.com/vamseeachanta/worldenergydata/issues/1046).
Investigation scope: [subsea geometry](https://github.com/vamseeachanta/worldenergydata/issues/1140).
The downstream consumer is the `digitalmodel` riser stack-up drawing and
analysis basis; no automatic transfer into that consumer is introduced.
