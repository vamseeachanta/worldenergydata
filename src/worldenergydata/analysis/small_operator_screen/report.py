"""Render the top ranked rows of a screen result with the inputs behind each score."""

from __future__ import annotations

WELL_SIGNALS = ("underperformance", "decline", "step_change", "erratic", "idle")


def _number(value: object, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _evidence(signal: dict) -> str:
    """One signal as ``value≥threshold → +weight`` plus its observed inputs."""
    if signal["status"] != "EVALUATED":
        if "peer_median" not in signal:
            return "not evaluated: no zero run after production at cutoff"
        return f"not evaluated: {signal['peer_count']} peers with this metric"
    mark = "≥" if signal["triggered"] else "<"
    text = (
        f"{_number(signal['value'])} {mark} {_number(signal['threshold'])}"
        f" → +{_number(signal['contribution'], 1)}"
    )
    if "peer_median" in signal:
        text += (
            f" (own {_number(signal['observed'])}, peer median "
            f"{_number(signal['peer_median'])}, n={signal['peer_count']})"
        )
    else:
        text += f" (prior {_number(signal['prior_rate_bopd'], 1)} bopd)"
    return text


def top_rows_markdown(result: dict, wells: int, operators: int) -> str:
    """Markdown tables of the top wells and operators with every score input."""
    config = result["config"]
    lines = [
        f"Cutoff {config['as_of']}, lookback {config['history_months']} months, "
        f"policy source: {config['policy_source']}.",
        "",
        "Each signal cell reads `value ≥/< threshold → +contribution` followed by",
        "the observed inputs. Rates are calendar-day oil rates (bopd). Cause of",
        "every pattern is UNRESOLVED: depletion and mechanical failure look alike.",
        "",
        "| Rank | Well | Operator | Field | Score | "
        + " | ".join(name.replace("_", " ").title() for name in WELL_SIGNALS)
        + " | Alt. rank |",
        "| ---: | --- | --- | --- | ---: | "
        + " | ".join("---" for _ in WELL_SIGNALS)
        + " | ---: |",
    ]
    for row in result["wells"][:wells]:
        cells = [
            str(row["rank"]),
            row["well_key"],
            row["operator_no"],
            row["field_key"],
            _number(row["score"], 1),
            *(_evidence(row["signals"][name]) for name in WELL_SIGNALS),
            str(row["sensitivity"]["rank"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += [
        "",
        "| Rank | Operator no. | Name as reported | Wells supplied | Evaluated | "
        "Candidates | Mean well score | Field HHI | Concentration term | Score |",
        "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in result["operators"][:operators]:
        concentration = row["concentration"]
        cells = [
            str(row["rank"]) if row["rank"] is not None else "not ranked",
            row["operator_no"],
            row.get("operator_name") or "—",
            str(row["wells_supplied"]),
            str(row["wells_evaluated"]),
            str(row["candidate_wells"]),
            _number(row["mean_well_score"]),
            _number(concentration["hhi"]),
            _number(concentration["contribution"]),
            _number(row["score"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
