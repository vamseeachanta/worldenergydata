# Defence-layer definitions

Each district investigation report's blocks 18 (probable causes) and 19 (contributing causes) were read
blind, as text only, against the definitions below. Labels: `defence_layer_labels.csv` (layers joined
by `;`, empty when none is named), keyed by `report_key` (incident date and the first 12 hex digits
of the report PDF's SHA-256, as in `report_manifest.csv`).

One model read the 426 reports in three blind batches of 142 (seed 20261203). One record the batch
returned without a label was read against the same text by the session that ran the batches
(`individual`).

A second model, reading 60 randomly chosen reports blind against the same
definitions, agreed on 54 of 60 label sets (Cohen's kappa 0.89 to 0.97 by layer; the company
layer rests on only 10 labels in the sample). The first reading stands for the six disputed
reports.

## Definitions and rules (as given to the reader)

    Each record is the investigator's PROBABLE and CONTRIBUTING causes from a US offshore regulator (BSEE) accident investigation report. Decide which DEFENCE LAYERS the causes name as having failed. A record may name several layers, one, or none.
    
    - individual: the act, omission, attention, judgement, body position or protective equipment of the person or persons doing the task (for example: did not use a tag line, placed a hand in a pinch point, failed to wear fall protection, did not follow the procedure that was in place, misjudged, lost footing through own action).
    - team: how the crew worked together at the work site: communication between crew members, with the crane operator or with the vessel; supervision on site; the crew's own job safety analysis, pre-job meeting, hazard identification or permit-to-work as carried out; stop-work authority not used; coordination between operator and contractor crews on site.
    - company: what the company set up before the job: written procedures that were missing, inadequate or unclear; training, competence or qualification programmes; job planning and design of the work; management of change; contractor selection or oversight; inspection and maintenance programmes as systems; safety and environmental management system (SEMS) elements; hazard analysis at design or programme level.
    - equipment: failure, wear, corrosion, defect, wrong rating or design of equipment, a missing or defeated guard or safety device, or the maintained condition of the equipment itself.
    
    Rules:
    - Judge only from the text given. Name a layer only when the text attributes a cause to it; do not infer layers the text does not state.
    - "Failure to follow procedure" by the people on the job is individual (add team if the text says supervision or the JSA missed it). A procedure that did not exist or was inadequate is company.
    - Equipment that failed because it was not maintained or inspected: equipment, and also company only if the text names the maintenance or inspection programme.
    - Weather, sea state or an outside party alone name no layer.
    - If the text only restates what happened, or says the cause is unknown or not determined, return an empty list.
