"""Put three offshore wind cost figures on one currency, price year and scope.

The inputs are in ``data/modules/wind/offshore_wind_cost_basis_inputs.json``.
Each source figure, scope item, price index and exchange rate carries its source.
Nothing is estimated: a scope item without a sourced value is left as it is and
the row says so. A figure whose price year differs from the target and has no
price index for its currency stops the run.

    python -m worldenergydata.wind.cost_basis DATA_DIR

writes ``offshore_wind_cost_basis_2024usd.csv`` next to the inputs. Only the
standard library is used, and nothing is fetched.
"""

import csv
import json
import sys
from decimal import Decimal
from math import isfinite, isnan
from numbers import Integral, Real
from pathlib import Path
from unicodedata import normalize

from worldenergydata.wiki_publication import _text as _valid_text

INPUTS_FILE = "offshore_wind_cost_basis_inputs.json"
OUTPUT_FILE = "offshore_wind_cost_basis_2024usd.csv"
COLUMNS = (
    "figure_id",
    "step",
    "kind",
    "item",
    "input_value",
    "factor",
    "value_after",
    "unit_after",
    "source",
    "note",
    "strict_scope_usd_per_kw",
)
UNKNOWN = "not established"


class BasisError(ValueError):
    """The inputs cannot be put on the target basis without guessing."""


def _number(raw, label: str, *, allow_zero: bool = False) -> float:
    """Accept finite positive reals, decimals or numeric text, plus zero if requested.

    The label must be nonblank text and allow_zero a Python bool. NumPy integer
    and float scalars are valid. Check the dtype before conversion because a
    NumPy duration can also be an integer.
    """
    if not _valid_text(label) or not isinstance(allow_zero, bool):
        raise BasisError("invalid number options")
    if (
        isinstance(raw, bool)
        or not isinstance(raw, (Real, Decimal, str))
        or getattr(getattr(raw, "dtype", None), "kind", "f") not in "iuf"
    ):
        raise BasisError(f"invalid {label}")
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise BasisError(f"invalid {label}") from exc
    if not isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise BasisError(f"invalid {label}")
    return value


def _key(text: str) -> str:
    """Matching key for valid text: NFKC, casefolded, letters and digits only.

    Spaces, tabs, hyphens and underscores therefore never make two names
    differ. Return "" for unprintable text or text without letters or digits.
    """
    text = "".join(normalize("NFKC", text).split())
    if not text.isprintable():
        return ""
    return "".join(c for c in text.casefold() if c.isalnum())


# Strict-scope categories by key prefix. NREL's ATB slides name the same
# fixed-bottom costs "Construction financing" and "Decommissioning" (slide 37)
# and "Construction finance" and "Decommissioning bond" (slide 65), so a
# category is matched by its stem, not by one spelling.
SCOPE_STEMS = {
    "lease": "leaseprice",
    "constructionfinanc": "constructionfinancing",
    "decommission": "decommissioning",
    "transmission": "transmissionassets",
}


def _category(name: str) -> str:
    """Strict-scope category of a ``_key`` name, or the name itself."""
    for stem, category in SCOPE_STEMS.items():
        if name.startswith(stem):
            return category
    return name


def _row(fig, step, kind, item, input_value, factor, value, unit, source, note):
    if not source or not source.strip():
        raise BasisError(f"missing source for {item} in {fig['id']}")
    return {
        "strict_scope_usd_per_kw": "",
        "figure_id": fig["id"],
        "step": step,
        "kind": kind,
        "item": item,
        "input_value": input_value,
        "factor": factor,
        "value_after": value,
        "unit_after": unit,
        "source": source,
        "note": note,
    }


def convert_figure(fig: dict, target: dict, indices: dict, fx: dict) -> list[dict]:
    """Convert a per-kW or per-MW figure to USD/kW using the four input dictionaries.

    Years are positive integers. Costs, indices and rates must be positive,
    adjustments nonnegative (see ``_number``). Identifiers, labels and sources
    are nonblank UTF-8 text; the identifier must be printable apart from
    whitespace. Identifiers and scope names are compared with ``_key``, so case,
    whitespace and punctuation never make them differ. A scope name that
    starts with a ``SCOPE_STEMS`` stem counts as that category. Each scope
    step needs a distinct category unless it reports missing evidence.
    Unidentified unsourced steps retain the subtotal and never establish a
    strict cost.
    """
    if not all(isinstance(arg, dict) for arg in (fig, target, indices, fx)):
        raise BasisError("expected figure, target, price indices and exchange rates")
    if not all(
        _valid_text(fig.get(key)) for key in ("id", "label", "currency", "unit")
    ):
        raise BasisError("invalid figure identity or units")
    # A variant spelling of the IRENA identifier must not skip its
    # transmission evidence.
    figure_key = _key(fig["id"])
    if not figure_key:
        raise BasisError("invalid figure identity or units")
    if not isinstance(fig.get("scope_steps"), (list, tuple)):
        raise BasisError("expected a list of scope steps")
    for record in (fig, *fig["scope_steps"]):
        if not isinstance(record, dict) or not _valid_text(record.get("source")):
            raise BasisError(f"missing source in {fig['id']}")
        note = record.get("note", "")
        if not isinstance(note, str) or (note and not _valid_text(note)):
            raise BasisError(f"invalid note in {fig['id']}")
    rows = []
    value = _number(fig["value"], "cost")
    unit = fig["unit"]
    currency = fig["currency"]
    if (
        not _valid_text(target.get("currency"))
        or target["currency"] != "USD"
        or unit not in (f"{currency}/kW", f"{currency}/MW")
    ):
        raise BasisError(f"unsupported basis for {fig['id']}")
    for year in (fig["price_year"], target["price_year"]):
        if not isinstance(year, Integral):
            raise BasisError("invalid price year")
        _number(year, "price year")
    step = 0
    rows.append(
        _row(
            fig,
            step,
            "source",
            fig["label"],
            value,
            1.0,
            value,
            unit,
            fig["source"],
            fig.get("note", ""),
        )
    )
    required = {"leaseprice", "constructionfinancing", "decommissioning"}
    if figure_key == "irenaglobal2024":
        required.add("transmissionassets")
    seen = set()
    for item in fig["scope_steps"]:
        action = item.get("action")
        if not _valid_text(action):
            raise BasisError(f"invalid scope action in {fig['id']}")
        label = item.get("item")
        if _valid_text(label):
            name = _key(label)
            if not name or name == _key(UNKNOWN):
                raise BasisError(f"invalid scope item in {fig['id']}")
            name = _category(name)
            if name in seen:
                raise BasisError(f"duplicate scope item {name!r} in {fig['id']}")
            seen.add(name)
        elif action == "unsourced" and (
            label is None
            or (isinstance(label, str) and not label.strip())
            or (
                isinstance(label, Real)
                and not isinstance(label, Integral)
                and isnan(label)
            )
        ):
            label = UNKNOWN
        else:
            raise BasisError(f"missing or invalid scope item in {fig['id']}")
        step += 1
        if action in ("remove", "add"):
            before = value
            amount = _number(item["value"], "scope amount", allow_zero=True)
            value += amount if action == "add" else -amount
            if not isfinite(value) or value <= 0:
                raise BasisError(f"invalid scope amount for {fig['id']}")
            # The deduction is additive. Show its equivalent multiplier on
            # the immediately preceding subtotal, never on the original total.
            factor = value / before
        elif action == "none":
            amount, factor = "", 1.0
        elif action == "unsourced":
            amount = factor = UNKNOWN
        else:
            raise BasisError(f"unknown scope action {action!r} in {fig['id']}")
        rows.append(
            _row(
                fig,
                step,
                f"scope_{action}",
                label,
                amount,
                factor,
                value,
                unit,
                item["source"],
                item.get("note", ""),
            )
        )
    if unit.endswith("/MW"):
        step += 1
        value = value / 1000.0
        unit = unit[: -len("/MW")] + "/kW"
        rows.append(
            _row(
                fig,
                step,
                "unit",
                "per MW to per kW",
                "",
                0.001,
                value,
                unit,
                "SI prefixes, 1 MW = 1,000 kW",
                "divide by 1000",
            )
        )
    if fig["price_year"] != target["price_year"]:
        index = indices.get(currency)
        if (
            not isinstance(index, dict)
            or not isinstance(index.get("values"), dict)
            or not _valid_text(index.get("name"))
            or not _valid_text(index.get("source"))
        ):
            raise BasisError(
                f"no price index for {currency}; {fig['id']} stays unconverted"
            )
        step += 1
        try:
            a = index["values"][str(fig["price_year"])]
            b = index["values"][str(target["price_year"])]
        except KeyError as exc:
            raise BasisError(f"missing {currency} index for {exc}") from exc
        factor = _number(b, "price index") / _number(a, "price index")
        value = value * factor
        rows.append(
            _row(
                fig,
                step,
                "price_index",
                index["name"],
                f"{a} to {b}",
                factor,
                value,
                unit,
                index["source"],
                f"{fig['price_year']} to {target['price_year']}",
            )
        )
    else:
        step += 1
        rows.append(
            _row(
                fig,
                step,
                "price_index",
                "same price year",
                "",
                1.0,
                value,
                unit,
                fig["source"],
                f"figure is already in {target['price_year']} prices",
            )
        )
    if currency != target["currency"]:
        rate = fx.get(currency)
        if (
            not isinstance(rate, dict)
            or not _valid_text(rate.get("source"))
            or not isinstance(rate.get("year"), Integral)
            or _number(rate["year"], "exchange rate year") != target["price_year"]
        ):
            raise BasisError(f"no {target['price_year']} exchange rate for {currency}")
        units_per_usd = _number(rate["units_per_usd"], "exchange rate")
        step += 1
        value = value / units_per_usd
        unit = unit.replace(currency, target["currency"])
        rows.append(
            _row(
                fig,
                step,
                "exchange_rate",
                f"{currency} per USD, {rate['year']} average",
                rate["units_per_usd"],
                1.0 / units_per_usd,
                value,
                unit,
                rate["source"],
                "divide by units of currency per USD",
            )
        )
    unresolved = not required.issubset(seen) or any(
        r["kind"] == "scope_unsourced" for r in rows
    )
    rows[-1]["strict_scope_usd_per_kw"] = UNKNOWN if unresolved else value
    return rows


def build_cost_basis(inputs: dict) -> list[dict]:
    """All rows for all figures, in the order of the input file."""
    rows = []
    for fig in inputs["figures"]:
        rows.extend(
            convert_figure(
                fig, inputs["target"], inputs["price_indices"], inputs["exchange_rates"]
            )
        )
    return rows


def final_values(rows: list[dict]) -> dict:
    """Reported totals after identifiable adjustments, including unresolved cases."""
    out = {}
    for r in rows:
        out[r["figure_id"]] = r["value_after"]
    return out


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            r = dict(r)
            for key in ("value_after", "strict_scope_usd_per_kw", "factor"):
                if isinstance(r[key], float):
                    r[key] = f"{r[key]:.12g}" if key == "factor" else f"{r[key]:.1f}"
            w.writerow(r)


def main(argv: list[str]) -> int:
    data = Path(argv[1])
    inputs = json.loads((data / INPUTS_FILE).read_text(encoding="utf-8"))
    if inputs["target"]["price_year"] != 2024:
        raise BasisError(f"{OUTPUT_FILE} requires a 2024 target price year")
    rows = build_cost_basis(inputs)
    write_csv(rows, data / OUTPUT_FILE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
