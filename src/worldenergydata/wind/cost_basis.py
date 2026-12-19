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
from pathlib import Path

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
)


class BasisError(ValueError):
    """The inputs cannot be put on the target basis without guessing."""


def _row(fig, step, kind, item, input_value, factor, value, unit, source, note):
    return {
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
    """Return the rows (one per step) that carry one figure to the target basis."""
    rows = []
    value = float(fig["value"])
    unit = fig["unit"]
    currency = fig["currency"]
    step = 0
    rows.append(
        _row(
            fig,
            step,
            "source",
            fig["label"],
            value,
            "",
            value,
            unit,
            fig["source"],
            fig.get("note", ""),
        )
    )
    for item in fig["scope_steps"]:
        step += 1
        action = item["action"]
        if action == "remove":
            value = value - float(item["value"])
            rows.append(
                _row(
                    fig,
                    step,
                    "scope_remove",
                    item["item"],
                    item["value"],
                    "",
                    value,
                    unit,
                    item["source"],
                    item.get("note", ""),
                )
            )
        elif action == "add":
            value = value + float(item["value"])
            rows.append(
                _row(
                    fig,
                    step,
                    "scope_add",
                    item["item"],
                    item["value"],
                    "",
                    value,
                    unit,
                    item["source"],
                    item.get("note", ""),
                )
            )
        elif action in ("none", "unsourced"):
            kind = "scope_none" if action == "none" else "scope_unsourced"
            rows.append(
                _row(
                    fig,
                    step,
                    kind,
                    item["item"],
                    "",
                    "",
                    value,
                    unit,
                    item.get("source", ""),
                    item["note"],
                )
            )
        else:
            raise BasisError(f"unknown scope action {action!r} in {fig['id']}")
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
                "arithmetic",
                "divide by 1000",
            )
        )
    if fig["price_year"] != target["price_year"]:
        index = indices.get(currency)
        if not index:
            raise BasisError(
                f"no price index for {currency}; {fig['id']} stays unconverted"
            )
        step += 1
        a, b = (
            index["values"][str(fig["price_year"])],
            index["values"][str(target["price_year"])],
        )
        factor = b / a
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
                "",
                f"figure is already in {target['price_year']} prices",
            )
        )
    if currency != target["currency"]:
        rate = fx.get(currency)
        if not rate:
            raise BasisError(f"no exchange rate for {currency}")
        step += 1
        value = value / rate["units_per_usd"]
        unit = unit.replace(currency, target["currency"])
        rows.append(
            _row(
                fig,
                step,
                "exchange_rate",
                f"{currency} per USD, {rate['year']} average",
                rate["units_per_usd"],
                1.0 / rate["units_per_usd"],
                value,
                unit,
                rate["source"],
                "divide by units of currency per USD",
            )
        )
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
    """The last ``value_after`` of each figure."""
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
            for key in ("value_after", "factor"):
                if isinstance(r[key], float):
                    r[key] = f"{r[key]:.6g}" if key == "factor" else f"{r[key]:.1f}"
            w.writerow(r)


def main(argv: list[str]) -> int:
    data = Path(argv[1])
    inputs = json.loads((data / INPUTS_FILE).read_text(encoding="utf-8"))
    rows = build_cost_basis(inputs)
    write_csv(rows, data / OUTPUT_FILE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
