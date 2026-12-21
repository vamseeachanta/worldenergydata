# worldenergydata-safety_analysis

`safety_analysis` domain of the **worldenergydata** namespace, carved out as a
uv workspace member (ADR 0001 Phase 2 — domain-package split, batch 4, #529).

Importable transparently as `worldenergydata.safety_analysis` once the
workspace is installed (`uv sync --all-extras`). Depends on
`worldenergydata-core` for the shared `worldenergydata.common` layer.

The ML/BERT stacks are optional — install via the `safety-ml` / `safety-bert`
extras.

## Renamed scenario-risk API

The scenario-risk names are now neutral. The earlier names were removed without
aliases, so update imports and any stored values that compare against them:

| Purpose | Current name |
| --- | --- |
| Assess one asset and scenario | `analyze_safety()` |
| Result type | `SafetyResult` |
| Fit scores to incident data | `SafetyCalibrator` |
| Incident-to-scenario mapping | `HSE_TO_SAFETY_MAP` |
| Value of `SKILL_NAME` | `"analyze_safety"` |
| Value of `SafetyResult.source` | `"safety_analysis"` |

Inputs, scores and risk levels are unchanged.
