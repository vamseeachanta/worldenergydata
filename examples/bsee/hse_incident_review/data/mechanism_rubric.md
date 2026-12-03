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

## Moves from the first reading (final)

The re-read moved 52 labels. A second model labelled all 52 moved summaries blind, agreeing on 28 (including all 17 moves to transport) and disputing 24; a third model read those 24 blind, and the majority of the three seven-definition readings (the re-read, the second model and the third model) settled each one: 17 returned to their first-reading label, 2 kept the re-read label and 5 settled on another named mechanism (35 of the 52 differ from the first reading).

35 labels now differ from the first reading:

| From (first reading) | To (final) | Labels |
|---|---|---|
| fall_slip_trip | transport | 12 |
| other_or_unstated | caught_between | 7 |
| other_or_unstated | overexertion | 5 |
| other_or_unstated | transport | 5 |
| other_or_unstated | struck_by | 2 |
| other_or_unstated | burn_exposure | 1 |
| fall_slip_trip | caught_between | 1 |
| fall_slip_trip | struck_by | 1 |
| fall_slip_trip | other_or_unstated | 1 |
| **Total** | | **35 of 218** |

The 24 disputed labels, by re-read label and settled label: overexertion to other_or_unstated 6,
caught_between to other_or_unstated 3, struck_by to other_or_unstated 3, burn_exposure to
other_or_unstated 2, fall_slip_trip to other_or_unstated 2, caught_between to fall_slip_trip 1
(first reading fall), struck_by to caught_between 4 (one first read as fall), caught_between to
struck_by 1, kept caught_between 1, kept overexertion 1.
