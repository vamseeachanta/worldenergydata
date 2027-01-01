"""Shared scheduler output paths and timestamped copies (issue #271)."""

import os
import re
import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from worldenergydata.common.paths import is_link

# Staging folders for manifest publication. One may remain if its cleanup
# fails after the manifest is published; it is never payload.
MANIFEST_STAGING_PREFIX = ".manifest-"
MANIFEST_STAGING_MARKER = ".scheduler-manifest-stage"


def _is_manifest_stage(path: Path) -> bool:
    """Only skip marked staging folders with no unexpected payload."""
    if is_link(path) or not path.name.startswith(MANIFEST_STAGING_PREFIX):
        return False
    if not (path / MANIFEST_STAGING_MARKER).is_file():
        return False
    for entry in path.iterdir():
        if (
            entry.name not in {MANIFEST_STAGING_MARKER, "manifest.json"}
            or is_link(entry)
            or not entry.is_file()
        ):
            raise ValueError(
                f"Unexpected entry in manifest staging folder: {entry.name}"
            )
    return True


def validate_output_dir(value: object) -> None:
    """Reject ambiguous destinations instead of writing into the working directory."""
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError("output_dir must be a non-empty path")
    if "\0" in str(value):
        raise ValueError("output_dir holds a NUL character")


DATA_DIR_VARIABLE = "WORLDENERGYDATA_DATA_DIR"


class DataDirError(RuntimeError):
    """A refresh was asked to write somewhere that will not last."""


def _git_checkout_containing(path: Path) -> Path | None:
    """Return the nearest folder at or above ``path`` that holds ``.git``."""
    for folder in (path, *path.parents):
        if (folder / ".git").exists():
            return folder
    return None


def require_data_dir(repo_root: Path | None = None, environ=None) -> Path:
    """Return the permanent data folder for a refresh, or stop with a message.

    A refresh must write outside every Git checkout. Job checkouts are deleted
    when the job ends, and the tables written inside one are lost with it (the
    18 Dec 2026 refresh lost its loaded tables that way).

    Accepted input: ``repo_root`` is None or a non-empty ``str``/``Path``
    (checked with ``validate_output_dir``). The variable must be unset, blank
    (both stop with DataDirError) or a ``str``/``Path`` that is an absolute
    path exactly as written; any other type (bool, NumPy scalar, NaN,
    timedelta, datetime, complex) or text with a NUL raises ValueError.
    ``resolve_output_dir`` uses the raw value as given and joins a relative
    one to the repo root, so DataDirError also stops a relative value, a value
    starting with ``~`` (never expanded by the jobs) and a value with leading
    or trailing whitespace (never stripped by the jobs): each would make the
    jobs write somewhere other than the folder this check returns.
    """
    environ = os.environ if environ is None else environ
    raw = environ.get(DATA_DIR_VARIABLE)
    if raw is not None and not (isinstance(raw, str) and not raw.strip()):
        validate_output_dir(raw)
    value = str(raw or "").strip()
    if not value:
        raise DataDirError(
            f"{DATA_DIR_VARIABLE} is not set. A refresh writes its tables to the "
            "permanent data folder, never into a checkout, which is deleted when "
            f"the job ends. Set it first, for example: export {DATA_DIR_VARIABLE}="
            "/path/to/permanent/data"
        )
    if value != str(raw):
        raise DataDirError(
            f"{DATA_DIR_VARIABLE}={str(raw)!r} has leading or trailing whitespace. "
            "The jobs use the value as written. Remove the whitespace."
        )
    if value.startswith("~"):
        raise DataDirError(
            f"{DATA_DIR_VARIABLE}={value} starts with ~, which the jobs do not "
            "expand, so they would write inside the checkout. Give the absolute path."
        )
    path = Path(value)
    if not path.is_absolute():
        # resolve_output_dir joins a relative value to the config's repo root,
        # not the current folder, so it would land inside the checkout.
        raise DataDirError(
            f"{DATA_DIR_VARIABLE}={value} is a relative path. The jobs resolve it "
            "inside the checkout. Give the absolute path of the permanent data folder."
        )
    path = path.resolve()
    inside = None
    if repo_root is not None:
        validate_output_dir(repo_root)
        root = Path(repo_root).resolve()
        if path == root or root in path.parents:
            inside = root
    inside = inside or _git_checkout_containing(path)
    if inside is not None:
        raise DataDirError(
            f"{DATA_DIR_VARIABLE}={value} points inside the checkout {inside}. "
            "Checkouts are deleted when the job ends, and the tables with them. "
            "Point it to the permanent data folder outside every checkout."
        )
    return path


# Jobs that update tables tracked in this checkout. They keep their configured
# folder below the repo root and are never moved below the data folder:
# cost_reference_refresh rewrites data/modules/cost/curated, which the
# crosswalk pins by checksum in the same checkout.
CHECKOUT_JOBS = frozenset({"cost_reference_refresh"})


def resolve_output_dir(job_name: str, config: dict) -> Path:
    """Resolve configured paths, data-root overrides, or the module convention.

    Accept a scheduler identifier and a dict with nonblank str or Path
    values for output_dir and _scheduler_repo_root when present.
    The convention and environment override follow the repository plan for
    issue #271. WED_DATA_ROOT remains supported as the existing data-root name.
    Overrides must be absolute paths outside all checkouts at execution.
    Explicit absolute paths win. Relative paths beginning with ``data`` are
    relocated below the data-root override, except for the jobs in
    ``CHECKOUT_JOBS``; other paths use the repository root.
    """
    if not isinstance(job_name, str) or not job_name.isidentifier():
        raise ValueError("job_name must be a scheduler identifier")
    if not isinstance(config, dict):
        raise ValueError("expected a job configuration dictionary")
    source = (
        "eia" if job_name == "eia_us_refresh" else job_name.removesuffix("_refresh")
    )
    value = config.get("output_dir", Path("data") / "modules" / source)
    validate_output_dir(value)
    path = Path(value)
    root = config.get("_scheduler_repo_root", Path.cwd())
    validate_output_dir(root)
    repo_root = Path(root)
    if path.is_absolute():
        return path
    if job_name in CHECKOUT_JOBS:
        return (repo_root / path).resolve()
    data_root = os.environ.get(DATA_DIR_VARIABLE, os.environ.get("WED_DATA_ROOT"))
    if data_root is not None and path.parts and path.parts[0] == "data":
        # Repeat the permanent-folder guard after startup. Either the root
        # itself or a job subdirectory can now link into a checkout.
        base = require_data_dir(environ={DATA_DIR_VARIABLE: data_root})
        destination = base / Path(*path.parts[1:])
        return require_data_dir(environ={DATA_DIR_VARIABLE: destination})
    return (repo_root / path).resolve()


def current_output_files(output_dir: Path) -> Iterator[Path]:
    """Yield live files under a local output Path, skipping links and history."""
    validate_output_dir(output_dir)
    if is_link(output_dir):
        return
    for directory, subdirs, filenames in os.walk(output_dir, followlinks=False):
        parent = Path(directory)
        # os.walk can follow junctions even with followlinks disabled.
        subdirs[:] = [
            name
            for name in subdirs
            if not is_link(parent / name)
            and not (
                parent == output_dir
                and (name == "runs" or _is_manifest_stage(parent / name))
            )
        ]
        for name in filenames:
            path = parent / name
            if not is_link(path):
                yield path


def completed_snapshot(folder: Path) -> Path | None:
    """Find the published run for a local scheduler output Path, ignoring links."""
    validate_output_dir(folder)
    if is_link(folder):
        return None
    manifest = folder / "manifest.json"
    if not manifest.is_file() or is_link(manifest):
        return None
    payload = manifest.read_bytes()
    runs = folder / "runs"
    if is_link(runs) or not runs.is_dir():
        return None
    for snapshot in runs.iterdir():
        if is_link(snapshot) or not re.fullmatch(
            r"[0-9]{8}T[0-9]{6}\.[0-9]{6}-[0-9a-f]{32}Z", snapshot.name
        ):
            continue
        receipt = snapshot / "manifest.json"
        if (
            not is_link(receipt)
            and receipt.is_file()
            and receipt.read_bytes() == payload
        ):
            return snapshot
    return None


def snapshot_outputs(output_dir: Path) -> Path:
    """Copy the current payload to a unique UTC-named run directory.

    Stable filenames remain available to incremental ingestors and consumers.
    Prior runs and scheduler health manifests are excluded from the copy.
    The output Path, history and payload must be free of symlinks and junctions.
    A manifest is added by the scheduler only after this copy succeeds.
    """
    validate_output_dir(output_dir)
    if is_link(output_dir) or is_link(output_dir / "runs"):
        raise ValueError("Snapshot directories must not be symlinks or junctions")
    runs = output_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    # UTC calendar fields and microseconds identify the execution, not a
    # scientific coefficient or an acceptance threshold (issue #271).
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%f")
    snapshot = runs / f"{timestamp}-{uuid4().hex}Z"
    snapshot.mkdir()
    for entry in output_dir.iterdir():
        if entry.name in {"runs", "manifest.json"}:
            continue
        # Reject links before any name-based exclusion, so a link named like
        # a staging folder is not silently skipped.
        if is_link(entry):
            raise ValueError("Snapshot payload must not contain symlinks or junctions")
        if entry.is_dir():
            if _is_manifest_stage(entry):
                continue
            # Check each directory before opening it. Recursive globbing can
            # traverse a junction before its children are checked.
            pending = [entry]
            while pending:
                for child in pending.pop().iterdir():
                    if is_link(child):
                        raise ValueError(
                            "Snapshot payload must not contain symlinks or junctions"
                        )
                    if child.is_dir():
                        pending.append(child)
            shutil.copytree(entry, snapshot / entry.name, copy_function=shutil.copy2)
        elif entry.is_file():
            shutil.copy2(entry, snapshot / entry.name)
    return snapshot
