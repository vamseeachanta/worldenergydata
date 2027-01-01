"""Engine router for the offline federal-acreage fixture workflow."""

from pathlib import Path
from typing import Any

from worldenergydata.common.config_keys import refuse_unknown_keys

from .evidence import evaluate
from .models import TractOfInterest
from .provider import FixtureRecordProvider
from .report import write_outputs

# Top-level keys of the workflow file; the engine checks them before it
# merges configuration and command-line options (#2506). ``tract`` is
# validated by ``TractOfInterest``, which refuses unknown fields itself.
TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "data",
    "tract",
    "federal_acreage",
}
_DATA = {"source", "file"}


class FederalAcreage:
    def router(self, cfg: dict[str, Any]) -> dict[str, Any]:
        # A misspelled data key was accepted without a message (#2506).
        refuse_unknown_keys(cfg.get("data"), _DATA, "federal_acreage data")
        if cfg["data"]["source"] != "fixture":
            raise ValueError("Federal acreage pilot requires data.source=fixture")
        root = Path(cfg["Analysis"]["analysis_root_folder"])
        fixture = root / cfg["data"]["file"]
        provider = FixtureRecordProvider(fixture)
        tract = (
            TractOfInterest.model_validate(cfg["tract"])
            if "tract" in cfg
            else provider.tract
        )
        result = evaluate(tract, *provider.records_for_tract(tract))
        outputs = write_outputs(
            result,
            cfg["Analysis"]["result_folder"],
            cfg.get("meta", {}).get("label", "federal_acreage_evidence"),
            fixture=fixture,
        )
        cfg.setdefault("federal_acreage", {}).update(
            status="completed",
            outputs={key: str(path) for key, path in outputs.items()},
        )
        return cfg
