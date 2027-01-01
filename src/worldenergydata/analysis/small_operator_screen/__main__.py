"""Run the JSON screen; persist evidence even when the validation gate fails.

With ``--ogor-csv``, well and registry inputs are built from BSEE OGOR-A
extracts and only ``config`` (plus optional well dates, pressure and validation cases) is
read from ``--input``. ``--report`` writes the top ranked rows with their inputs.

Every input is frozen before it is parsed (issue #1048): ``input_sha256`` is
the SHA-256 of the frozen bytes of ``--input`` followed by each ``--ogor-csv``
file in the given order, concatenated without a separator. The screen parses
the same frozen bytes. An input changed or removed while the screen runs raises
``InputIntegrityError`` and nothing is written; outputs are staged and replace
the canonical files only after that closing check.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path

from worldenergydata.common.artifact_snapshot import (
    build_artifacts,
    publish_artifacts,
)

from .ogor_input import read_ogor_csv, screen_data_from_ogor
from .report import top_rows_markdown
from .screen import run_screen
from .validation import unique_object


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ogor-csv", type=Path, nargs="+", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()
    sources = {"input": args.input}
    sources.update(
        {f"ogor-csv:{i}": path for i, path in enumerate(args.ogor_csv or [])}
    )
    targets = {"output": args.output}
    if args.report:
        targets["report"] = args.report
    if {path.resolve() for path in sources.values()} & {
        path.resolve() for path in targets.values()
    }:
        parser.error("output must differ from input")
    if len({path.resolve() for path in targets.values()}) != len(targets):
        parser.error("report must differ from output")
    status = {}

    def render(frozen, stage) -> None:
        digest = hashlib.sha256()
        for identity in sources:
            digest.update(frozen.bytes[identity])
        payload = json.loads(frozen.bytes["input"], object_pairs_hook=unique_object)
        data = dict(payload.get("data", {}))
        if args.ogor_csv:
            tables = [io.BytesIO(frozen.bytes[i]) for i in sources if i != "input"]
            data.update(
                screen_data_from_ogor(
                    read_ogor_csv(tables),
                    payload["config"]["as_of"],
                    well_first_production_dates=data.get("well_first_production_dates"),
                )
            )
        result = run_screen(data, payload["config"])
        result["input_sha256"] = digest.hexdigest()
        text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        stage.write("output", text.encode("utf-8"))
        if args.report:
            markdown = top_rows_markdown(result, args.top, args.top)
            stage.write("report", markdown.encode("utf-8"))
        status["value"] = result["validation"]["status"]

    publish_artifacts(build_artifacts(sources, tuple(targets), render), targets)
    # Exit codes are protocol values: zero success, two unevaluated, one failed.
    return {"PASS": 0, "NOT_EVALUATED": 2, "FAIL": 1}[status["value"]]


if __name__ == "__main__":
    raise SystemExit(main())
