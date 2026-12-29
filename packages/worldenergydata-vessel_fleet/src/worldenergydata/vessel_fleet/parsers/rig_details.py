"""Line-local equipment and semi-submersible measurements on rig sheets."""

from __future__ import annotations

import re
from fractions import Fraction

_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
_INCH = r"""(?:["”“]|’’|in(?:ch(?:es)?)?(?=\b|x))"""
_BORE = re.compile(rf"(?<![\d./])(\d+(?:\.\d+)?)(?:[ /-]+(\d+/\d+))?\s*{_INCH}", re.I)
_PRESSURE = re.compile(rf"(?<![\d,.])({_NUMBER})\s*(k?)\s*psi", re.I)
_BOP = re.compile(
    r"\bBOP(?:\s*(?:Rams?|Stacks?))?(?:\s*:\s*|\s+)"
    r"(?!\s|Annular|Handling|Trolley|Crane)(.+)",
    re.I,
)
_RISER = re.compile(rf'\bMarine\s*Riser\s*:?\s*[^"”“]*?(\d+(?:\.\d+)?)\s*{_INCH}', re.I)
_MAKERS = ("Cameron", "Shaffer", "Hydril", "Cansco", "NOV")
_COMPONENT = re.compile(
    rf"^(Pontoon (?:length|width|height)|Column (?:diameter|spacing))"
    rf"\s*:?\s*({_NUMBER})\s*(ft|m)\b",
    re.I,
)
_PONTOONS = re.compile(
    r"^Pontoons?(?: dimensions)?\s*:?\s*"
    r"(\d+(?:\.\d+)?)\s*(ft|m)?\s*[x×]\s*"
    r"(\d+(?:\.\d+)?)\s*(ft|m)?\s*[x×]\s*"
    r"(\d+(?:\.\d+)?)\s*(ft|m)\b",
    re.I,
)


def _value(token: str) -> float:
    return float(token.replace(",", ""))


def _bop_specs(body: str) -> dict:
    # Require a labelled stack or ram line with both units. A nearby
    # annular, choke line or mud pump can have a different pressure.
    body = body.replace("¾", " 3/4").replace("⅝", " 5/8")
    bore = _BORE.search(body)
    pressure = _PRESSURE.search(body)
    if not bore or not pressure or not _value(pressure[1]):
        return {}
    try:
        fraction = Fraction(bore[2] or "0")
    except ZeroDivisionError:
        return {}
    if fraction >= 1:
        return {}
    result = {
        "BOP_SIZE_IN": float(bore[1]) + float(fraction),
        "BOP_PRESSURE_PSI": _value(pressure[1]) * (1000 if pressure[2] else 1),
    }
    for maker in _MAKERS:
        if maker.lower() in body.lower():
            result["BOP_MANUFACTURER"] = maker
            break
    return result


def parse_rig_details(text: str, ft_to_m: float) -> dict:
    """Capture explicitly labelled dimensions and loads, retaining joint units."""
    out = {}

    def metres(value: str, unit: str) -> float:
        return (
            round(_value(value) * ft_to_m, 1) if unit.lower() == "ft" else _value(value)
        )

    for line in text.splitlines():
        line = line.strip()
        if match := _COMPONENT.match(line):
            field = match[1].upper().replace(" ", "_") + "_M"
            out[field] = metres(match[2], match[3])
        if match := _PONTOONS.match(line):
            for i, key in enumerate(("LENGTH", "WIDTH", "HEIGHT")):
                out[f"PONTOON_{key}_M"] = metres(
                    match[2 * i + 1], match[2 * i + 2] or match[6]
                )
        if match := re.fullmatch(r"Column count\s*:?\s*(\d+)", line, re.I):
            out["COLUMN_COUNT"] = int(match[1])

        if "BOP_SIZE_IN" not in out and (match := _BOP.search(line)):
            out.update(_bop_specs(match[1]))

        if match := _RISER.search(line):
            out.setdefault("RISER_SIZE_IN", _value(match[1]))
            capacity = re.match(
                rf"\s*,\s*({_NUMBER})\s*st\b", line[match.end() :], re.I
            )
            if capacity:
                out["RISER_CAPACITY_ST"] = _value(capacity[1])
        if joint := re.search(
            r"\bMarine\s*Riser\b.*?(\d+)\s*ft\.?\s+long per joint", line, re.I
        ):
            out.setdefault("RISER_JOINT_LENGTH_FT", float(joint[1]))
        if match := re.match(
            rf"Riser (?:capacity|length)\s*:?\s*({_NUMBER})\s*ft\b", line, re.I
        ):
            out["RISER_LENGTH_FT"] = _value(match[1])
        if match := re.search(
            r"\bRiser\s*Details:.*?(\d+)\s*joints\s+(\d+)\s*ft\b", line, re.I
        ):
            out["RISER_JOINT_COUNT"] = int(match[1])
            out["RISER_JOINT_LENGTH_FT"] = float(match[2])
        if match := re.match(
            rf"Derrick(?: height)?\s*:?\s*({_NUMBER})\s*ft\b", line, re.I
        ):
            out["DERRICK_HEIGHT_FT"] = _value(match[1])
        elif match := re.match(
            rf"Derrick\b.*?(?:H:\s*({_NUMBER})\s*ft|({_NUMBER})\s*ft\.?\s+high\b)",
            line,
            re.I,
        ):
            out["DERRICK_HEIGHT_FT"] = _value(match[1] or match[2])

    return out
