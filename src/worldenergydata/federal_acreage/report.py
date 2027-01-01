"""Deterministic, escaped HTML and JSON twins from the result contract."""

import os
import re
import time
from collections.abc import Iterable
from contextlib import ExitStack
from datetime import date
from html import escape
from pathlib import Path
from shutil import copy2, rmtree
from tempfile import mkdtemp

from .models import AcreageEvidenceResult, SourcedValue

CSS = """
body{font:16px system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#172b39}
h1{margin-top:0}section{margin:2rem 0}table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;padding:.6rem;border-bottom:1px solid #ccd6df;vertical-align:top}
.banner{padding:1rem;background:#e6eff7;border-left:6px solid #235978}
.fixture,.gap{padding:1rem;background:#fff0cd;border-left:6px solid #996100}
.bar{height:12px;background:#235978;max-width:100%}caption{text-align:left;padding:.8rem}
"""


def text(value: object) -> str:
    if value is None:
        value = "not stated"
    elif isinstance(value, list):
        value = ", ".join(str(item) for item in value)
    elif isinstance(value, date):
        value = value.isoformat()
    return escape(str(value), quote=True)


def _sourced_area(item: SourcedValue) -> str:
    if item.value is not None:
        return f"{item.value:.3f}"
    return f"unavailable ({item.status}: {item.note})"


def _table(headers: list[str], rows: Iterable[Iterable[object]], caption: str) -> str:
    heading = "".join(f"<th>{text(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{text(v)}</td>" for v in row) + "</tr>" for row in rows
    )
    return (
        f"<table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody>"
        f"<caption>{text(caption)}</caption></table>"
    )


def _acreage(result: AcreageEvidenceResult) -> str:
    rows, bars = [], []
    for key in type(result.acreage).model_fields:
        item = getattr(result.acreage, key)
        value = _sourced_area(item)
        rows.append([key, value, item.status, item.source_id, item.note])
        if (
            key in {"leased_acres", "expired_or_nonleased_acres", "no_record_acres"}
            and item.value is not None
        ):
            width = 100 * item.value / result.tract.gross_area_acres
            bars.append(
                f"<p>{text(key)}: {value} acres</p>"
                f'<div class="bar" style="width:{width:.3f}%"></div>'
            )
    return _table(
        ["Metric", "Area (acres)", "Status", "Source ID", "Note"],
        rows,
        "Table 1. Quarter-quarter screening acreage.",
    ) + "".join(bars)


def _records(result: AcreageEvidenceResult) -> str:
    rows = [
        [
            r.record_serial,
            r.record_type,
            r.record_status,
            r.effective_date,
            r.expiration_date,
            r.public_lessee,
            r.public_operator,
            f"{r.area.value:.3f} {r.area.unit}",
            _sourced_area(r.area_acres),
            _sourced_area(r.intersect_acres),
            r.source_id,
            r.retrieved_at.isoformat(),
        ]
        for r in result.records
    ]
    return _table(
        [
            "Serial",
            "Type",
            "Status",
            "Effective date",
            "Expiration date",
            "Lessee",
            "Operator",
            "Reported area",
            "Converted area (acres)",
            "Intersection (acres)",
            "Source ID",
            "Retrieved at",
        ],
        rows,
        "Table 2. Federal record evidence.",
    )


def render_html(result: AcreageEvidenceResult) -> str:
    fixture = (
        '<p class="fixture">FIXTURE-DATA — synthetic screening demonstration.</p>'
        if any(s.kind == "fixture" for s in result.sources)
        else ""
    )
    tract = _table(
        ["Input", "Value"], result.tract.model_dump().items(), "Table 3. Input echo."
    )
    exceptions = _table(
        ["Kind", "Serials", "Area (acres)", "Detail"],
        [
            [e.kind, ", ".join(e.record_serials), e.acres, e.detail]
            for e in result.exceptions
        ],
        "Table 4. Screening exceptions.",
    )
    sources = _table(
        ["Source ID", "Dataset", "Kind", "Retrieved at", "Licence", "URL"],
        [
            [
                s.source_id,
                s.dataset,
                s.kind,
                s.retrieved_at.isoformat(),
                s.license_note,
                s.url,
            ]
            for s in result.sources
        ],
        "Table 5. Provenance appendix.",
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Federal acreage evidence</title>
<style>{CSS}</style></head><body>
<div class="banner"><h1>{text(result.screening_status)}</h1>
<p>{text(', '.join(result.screening_reasons))}</p></div>{fixture}
<p>Data as of {text(result.data_as_of.isoformat())}. This is the data date.</p>
<section><h2>Tract input</h2>{tract}</section>
<section><h2>Acreage rollup</h2>{_acreage(result)}</section>
<section><h2>Federal records</h2>{_records(result)}</section>
<section><h2>Exceptions</h2>{exceptions}</section>
<section class="gap"><h2>County recorder / title-chain gap: not_evaluated</h2>
<p>{text(result.title_chain_gap.statement)}</p></section>
<p>Pilot geometry assumes exactly 40 acres per quarter-quarter in one section.
Lots, irregular surveys and multi-section tracts are not evaluated.</p>
<section><h2>Provenance</h2>{sources}</section></body></html>
"""


def write_outputs(
    result: AcreageEvidenceResult,
    result_folder: str | Path,
    label: str,
    *,
    fixture: str | Path | None = None,
) -> dict[str, Path]:
    """Publish a validated acreage result to a nonblank directory path.

    Labels contain only ASCII letters, digits, underscores and hyphens.
    Writers for the same pair wait up to 30 seconds for the previous export.
    If rollback fails, the exception identifies the saved JSON for recovery.
    ``fixture`` (a string, Path or None) names an input file that neither
    output may replace; a collision is refused before any lock or staging.
    """
    if not isinstance(result, AcreageEvidenceResult):
        raise TypeError("Expected an AcreageEvidenceResult")
    if not isinstance(result_folder, (str, Path)):
        raise TypeError("Output folder must be a string or Path")
    if not str(result_folder).strip() or "\x00" in str(result_folder):
        raise ValueError("Output folder must be a nonblank directory path")
    if not isinstance(label, str):
        raise TypeError("Output label must be a string")
    if fixture is not None and not isinstance(fixture, (str, Path)):
        raise TypeError("Fixture must be a string, Path or None")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise ValueError("Output label must be a simple filename slug")
    folder = Path(result_folder)
    folder.mkdir(parents=True, exist_ok=True)
    outputs = {
        "result_json": folder / f"{label}_result.json",
        "report_html": folder / f"{label}_report.html",
    }
    if fixture is not None:
        for path in outputs.values():
            if path.exists() and path.samefile(fixture):
                raise ValueError("Output would overwrite the input fixture")
    data, html = outputs["result_json"], outputs["report_html"]
    # Atomic directory creation coordinates threads and processes, including
    # on Windows. Hold it from the first destination check through rollback.
    lock = folder / f".{label}.lock"
    deadline = time.monotonic() + 30
    with ExitStack() as release, ExitStack() as cleanup:
        while True:
            try:
                lock.mkdir()
                break
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Export lock still held: {lock}")
                time.sleep(0.05)
        release.callback(lock.rmdir)
        stage = Path(mkdtemp(dir=folder))
        cleanup.callback(rmtree, stage)
        for target, content in (
            (data, result.model_dump_json(indent=2) + "\n"),
            (html, render_html(result)),
        ):
            staged = stage / target.name
            staged.write_text(content, encoding="utf-8")
            if target.exists():
                # A directory rename can otherwise bypass a read-only file.
                mode = target.stat().st_mode
                if not mode & 0o222 or not os.access(target, os.W_OK):
                    raise PermissionError(target)
                staged.chmod(mode & 0o777)

        # Only the first replacement needs undoing if the second fails.
        backup = stage / "previous.json"
        had_data = data.exists()
        if had_data:
            copy2(data, backup)
        (stage / data.name).replace(data)
        try:
            (stage / html.name).replace(html)
        except OSError:
            if had_data:
                try:
                    backup.replace(data)
                except OSError as error:
                    # Keep this writer's private staging directory intact.
                    cleanup.pop_all()
                    raise OSError(
                        f"Could not restore {data}. Previous JSON saved at {backup}"
                    ) from error
            else:
                data.unlink()
            raise
    return outputs
