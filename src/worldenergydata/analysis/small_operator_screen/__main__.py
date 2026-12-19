"""Run the JSON screen; persist evidence even when the validation gate fails.

With ``--ogor-csv``, well and registry inputs are built from BSEE OGOR-A
extracts and only ``config`` (plus optional pressure and validation cases) is
read from ``--input``. ``--report`` writes the top ranked rows with their inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .ogor_input import read_ogor_csv, screen_data_from_ogor
from .report import top_rows_markdown
from .screen import run_screen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ogor-csv", type=Path, nargs="+", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()
    sources = [args.input, *(args.ogor_csv or [])]
    targets = [args.output, *([args.report] if args.report else [])]
    if {path.resolve() for path in sources} & {path.resolve() for path in targets}:
        parser.error("output must differ from input")
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.read_bytes())
    payload = json.loads(args.input.read_bytes())
    data = dict(payload.get("data", {}))
    if args.ogor_csv:
        data.update(
            screen_data_from_ogor(
                read_ogor_csv(args.ogor_csv), payload["config"]["as_of"]
            )
        )
    result = run_screen(data, payload["config"])
    result["input_sha256"] = digest.hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            top_rows_markdown(result, args.top, args.top), encoding="utf-8"
        )
    # Exit codes are protocol values: zero success, two unevaluated, one failed.
    return {"PASS": 0, "NOT_EVALUATED": 2, "FAIL": 1}[result["validation"]["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
