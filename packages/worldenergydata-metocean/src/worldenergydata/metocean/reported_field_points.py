"""Read dated, reported metocean field points (storm observations) offline.

Rows are evidence records, not design values. A row is ``published`` only when a
primary source states it; anything else is ``reported, not verified``.
"""

import json
from importlib.resources import files

PUBLISHED = "published"
REPORTED = "reported, not verified"
UNKNOWN = "unknown"
_METADATA = (
    "wind_averaging_period",
    "wind_height",
    "wave_record_length",
    "wave_measurement_location",
)


def load_field_points() -> dict:
    resource = files("worldenergydata.metocean").joinpath(
        "data/reported_field_points.json"
    )
    return json.loads(resource.read_text(encoding="utf-8"))


def quantity(row: dict, symbol: str) -> dict:
    for item in row["quantities"]:
        if item["symbol"] == symbol:
            return item
    raise KeyError(f"{row['id']}: no quantity {symbol}")


def hmax_over_hs(row: dict) -> float:
    """Return Hmax/Hs rounded to two decimals."""
    hmax, hs = quantity(row, "Hmax"), quantity(row, "Hs")
    if hmax["unit"] != hs["unit"]:
        raise ValueError(f"{row['id']}: Hmax and Hs units differ")
    return round(hmax["value"] / hs["value"], 2)


def validate_field_points(data: dict) -> None:
    allowed = {PUBLISHED, REPORTED}
    ids = [row["id"] for row in data["field_points"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate field point id")
    for row in data["field_points"]:
        rid = row["id"]
        if not str(row.get("source_url", "")).startswith("https://"):
            raise ValueError(f"{rid}: source_url must be https")
        if not row.get("source_publisher") or not row.get("retrieval_date"):
            raise ValueError(f"{rid}: source_publisher and retrieval_date required")
        if row["status"] not in allowed:
            raise ValueError(f"{rid}: bad status {row['status']!r}")
        for key in _METADATA:
            if not row.get(key):
                raise ValueError(f"{rid}: {key} must be a value or {UNKNOWN!r}")
        for item in row["quantities"]:
            if item["status"] not in allowed:
                raise ValueError(f"{rid}: bad quantity status {item['status']!r}")
            if item["status"] == PUBLISHED and row["status"] != PUBLISHED:
                raise ValueError(f"{rid}: published quantity in unverified row")
        if row["status"] == PUBLISHED and row["source_url"].startswith(
            "https://github.com/"
        ):
            # An issue or repo page transcribes a claim; it is not a primary source.
            raise ValueError(f"{rid}: published row needs a primary source URL")
        if "hmax_over_hs_stated" in row and row["hmax_over_hs_stated"] != hmax_over_hs(row):
            raise ValueError(f"{rid}: stated Hmax/Hs does not match the values")
