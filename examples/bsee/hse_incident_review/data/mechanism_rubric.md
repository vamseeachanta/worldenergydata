# Injury mechanism definitions

Each incident summary is read blind (summary text only) and given exactly one mechanism, judging
what physically injured the person. Labels are in `lost_time_mechanism_labels.csv` and
`other_recordable_mechanism_labels.csv`, keyed by `record_key` (incident date and the first 12
hex digits of the summary's SHA-256).

## Seven definitions (current)

Used for the 646 other recordable incidents, and to re-read every lost-time label that the first
reading gave as `fall_slip_trip` or `other_or_unstated` (218 labels; 52 moved).

- `fall_slip_trip`: the person slipped, tripped, lost footing, fell (same level or from height),
  went overboard or into the water, on a facility or vessel deck, outside any personnel transfer.
- `struck_by`: the person was hit by a moving, swinging, falling, dropped or flying object, load,
  tool, hose or equipment (not trapped).
- `caught_between`: a body part was pinched, caught, crushed or trapped between or in objects
  (pinch points, closing doors, between pipe and equipment).
- `overexertion`: strain, sprain or pain from lifting, pulling, pushing, carrying, twisting,
  repetitive motion or awkward posture, with no impact.
- `burn_exposure`: burn, chemical or fluid contact or splash, inhalation, electrical shock, heat
  illness, H2S, pressure release or other exposure.
- `transport`: the injury happened during personnel transport or transfer: on a helicopter or crew
  vessel in transit, during a personnel transfer between vessel and facility (swing rope,
  personnel basket, boat landing, gangway), or in a vehicle or aircraft accident. Chosen even if
  the person fell or was struck during the transfer.
- `other_or_unstated`: anything else (eye foreign body with no other mechanism, insect bite,
  illness), or the summary does not say how the injury happened.

Rules: where two mechanisms appear, the one that directly caused the injury ("slipped and struck
his head on a rail" is a fall; "hand was struck and pinched against the rail" is caught between),
except that any injury during a personnel transfer or transport is `transport`. "Tripping in or
out of the hole" is a drilling operation, not a person tripping. `other_or_unstated` only when
the text does not show a mechanism.

## Six definitions (first reading of the 540 lost-time incidents)

The same definitions without `transport`; a transport accident went to `other_or_unstated`, and
a fall during a personnel transfer to `fall_slip_trip`. The repeat-reading check (58 of 60,
Cohen's kappa 0.96, two readings by the same model) and the second-model check (25 of 30, kappa
0.79) were made on labels from this reading.

## Re-read moves (six to seven definitions, lost-time)

| From | To | Labels |
|---|---|---|
| fall_slip_trip | transport | 12 |
| other_or_unstated | overexertion | 11 |
| other_or_unstated | caught_between | 8 |
| other_or_unstated | struck_by | 7 |
| other_or_unstated | transport | 5 |
| other_or_unstated | burn_exposure | 3 |
| fall_slip_trip | struck_by | 2 |
| other_or_unstated | fall_slip_trip | 2 |
| fall_slip_trip | other_or_unstated | 1 |
| fall_slip_trip | caught_between | 1 |
| **Total** | | **52 of 218** |
