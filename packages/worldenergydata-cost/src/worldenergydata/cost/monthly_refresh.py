"""Refresh the public cost series and publish five validated products together."""

import argparse
import hashlib
import json
import os
import shutil
from contextlib import ExitStack, redirect_stderr
from datetime import date, datetime, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from worldenergydata.cost import escalation, outturn_check
from worldenergydata.cost import project_field_crosswalk as crosswalk
from worldenergydata.cost.timeseries import refresh as reference
from worldenergydata.cost.timeseries.reference_series import FRED_PAGE, REFERENCE_SERIES

CURATED = crosswalk.CURATED
INDEX = CURATED / "cost_component_timeseries.csv"
DERIVED = CURATED / "sanctioned_projects_2026.csv"
REPORT = Path("reports/cost/sanction_vs_outturn.csv")
REFERENCE = CURATED / reference.MANIFEST_NAME
PROJECTS = CURATED / "sanctioned_projects.csv"
YEARS = CURATED / "sanctioned_project_cost_years.csv"
TRAILS = CURATED / "cost_revision_trails.csv"
QUALIFIERS = CURATED / "cost_revision_trail_qualifiers.csv"
PRODUCTS = (INDEX, REFERENCE, DERIVED, crosswalk.MANIFEST, REPORT)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _plain(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("symlinked destinations or inputs are unsupported")


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot(root):
    paths = {root / crosswalk.CATALOG, root / crosswalk.FIELD_IDENTITIES, root / REPORT}
    for folder in ("curated", "staging"):
        _plain(root / crosswalk.COST / folder)
        for path in (root / crosswalk.COST / folder).rglob("*"):
            if not path.is_dir() or path.is_symlink():
                paths.add(path)
    for path in paths:
        _plain(path)
    return {
        p.relative_to(root).as_posix(): _digest(p) if p.is_file() else None
        for p in sorted(paths)
    }


def _labels(root):
    # The inventory groups repeated labels, so also compare each derived row.
    return (
        crosswalk.input_paths(root),
        crosswalk.load_cost_projects(root),
        [row["PROJECT"] for row in crosswalk.read_csv(root / DERIVED)[1]],
    )


def _research(root):
    header, rows = crosswalk.read_csv(root / INDEX)
    for column in ("SOURCE_URL", "COMPONENT"):
        _require(column in header, f"{INDEX.name} missing column {column}")
    owned = {
        (FRED_PAGE.format(series_id=s.series_id), s.component.value)
        for s in REFERENCE_SERIES
    }
    return sorted(
        tuple(sorted(r.items()))
        for r in rows
        if (r["SOURCE_URL"], r["COMPONENT"]) not in owned
    )


def _run(module, **paths):
    args = []
    for name, path in paths.items():
        args.extend(("--" + name.replace("_", "-"), str(path)))
    # Preserve diagnostics from CLI steps in the scheduler's failure record.
    with redirect_stderr(StringIO()) as errors:
        status = module.main(args)
    _require(status == 0, errors.getvalue().strip() or module.__name__ + " failed")


def prepare(root, stage, fetch, accessed_date, *, source_revision=None):
    """Return a read-back PREPARED receipt; partial stages remain caller-owned."""
    root, stage = Path(root).absolute(), Path(stage).absolute()
    _plain(root)
    _plain(stage)
    root, stage = root.resolve(), stage.resolve()
    _require(
        root != stage and root not in stage.parents and stage not in root.parents,
        "source and stage must be disjoint",
    )
    _require(not stage.exists(), "stage must be a fresh directory")
    started = datetime.now(timezone.utc).isoformat()
    before = _snapshot(root)
    required = (*PRODUCTS[:4], crosswalk.CROSSWALK, YEARS, QUALIFIERS)
    _require(all((root / p).is_file() for p in required), "required input missing")
    try:
        crosswalk.validate_repository(root)
    except ValueError as error:
        raise ValueError(f"crosswalk review required: {error}") from error
    labels, research = _labels(root), _research(root)
    stage.mkdir(parents=True)
    for relative, digest in before.items():
        if digest is not None and relative != REPORT.as_posix():
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / relative, target)
    expected = dict(before, **{REPORT.as_posix(): None})
    _require(_snapshot(stage) == expected, "source changed while copying")
    result = reference.refresh(stage / INDEX, accessed_date, fetch=fetch)
    # Pin each output as it is produced, before later steps can change it.
    products = {p.as_posix(): _digest(stage / p) for p in (INDEX, REFERENCE)}
    _run(
        escalation,
        projects=stage / PROJECTS,
        indices=stage / INDEX,
        statement_years=stage / YEARS,
        output=stage / DERIVED,
    )
    changed = _snapshot(stage)
    mutable = {p.as_posix() for p in PRODUCTS[:3]}
    _require(
        changed.keys() == expected.keys()
        and all(changed[p] == expected[p] for p in expected if p not in mutable),
        "review required: input inventory or protected bytes changed",
    )
    products[DERIVED.as_posix()] = changed[DERIVED.as_posix()]
    _require(
        _labels(stage) == labels and _research(stage) == research,
        "review required: project labels or research rows changed",
    )
    (stage / crosswalk.MANIFEST).write_text(
        json.dumps(crosswalk.build_manifest(stage), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    products[crosswalk.MANIFEST.as_posix()] = _digest(stage / crosswalk.MANIFEST)
    crosswalk.validate_repository(stage)
    _run(
        outturn_check,
        trails=stage / TRAILS,
        indices=stage / INDEX,
        qualifiers=stage / QUALIFIERS,
        output=stage / REPORT,
    )
    products[REPORT.as_posix()] = _digest(stage / REPORT)
    problems = reference.check_freshness(stage / INDEX, accessed_date)
    _require(not problems, "; ".join(problems))
    for path in PRODUCTS:
        if path.suffix == ".csv":
            _require(crosswalk.read_csv(stage / path)[1], "empty prepared product")
        else:
            json.loads((stage / path).read_text(encoding="utf-8"))
    receipt = dict(
        disposition="PREPARED",
        promoted=False,
        source_revision=source_revision,
        reference_rows=result.reference_rows,
        started_utc=started,
        finished_utc=datetime.now(timezone.utc).isoformat(),
        inputs=before,
        products=products,
        retention="Caller-owned stage; retain for review or discard explicitly.",
    )
    _require(_snapshot(root) == before, "source changed during preparation")
    pending = stage / "refresh-prepared.pending"
    try:
        pending.write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        readback = json.loads(pending.read_text(encoding="utf-8"))
        _require(readback == receipt, "receipt readback mismatch")
        for p, digest in readback["products"].items():
            _require(_digest(stage / p) == digest, "product readback mismatch")
        # Last check before the rename, so a source edit during readback fails.
        _require(_snapshot(root) == before, "source changed before receipt publication")
        pending.rename(stage / "refresh-prepared.json")
    except Exception:
        pending.unlink(missing_ok=True)
        raise
    return readback


def _publish(root, stage, receipt):
    """Serialize publishers and restore earlier replacements on a write error."""
    lock = root / crosswalk.COST / ".monthly-refresh.lock"
    with ExitStack() as cleanup, ExitStack() as rollback:
        try:
            lock.mkdir()
        except FileExistsError:
            raise RuntimeError("cost refresh publication is locked") from None
        cleanup.callback(lock.rmdir)
        _require(
            _snapshot(root) == receipt["inputs"], "source changed before publication"
        )
        replacements = []
        for relative in PRODUCTS:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            # Stage beside the target so replacement works across filesystems.
            work = Path(cleanup.enter_context(TemporaryDirectory(dir=target.parent)))
            pending, previous = work / "pending", work / "previous"
            shutil.copyfile(stage / relative, pending)
            _require(
                _digest(pending) == receipt["products"][relative.as_posix()],
                f"prepared product changed: {relative.name}",
            )
            if target.exists():
                shutil.copy2(target, previous)
                shutil.copymode(target, pending)
            replacements.append((pending, target, previous))

        for pending, target, previous in replacements:
            os.replace(pending, target)
            if previous.exists():
                rollback.callback(os.replace, previous, target)
            else:
                rollback.callback(target.unlink)
        rollback.pop_all()


def run_refresh(
    root: Path,
    *,
    fetch: reference.Fetch | None = None,
    accessed_date: date | None = None,
) -> int:
    """Prepare and publish a monthly refresh, returning the reference row count."""
    root = Path(root).absolute()
    if accessed_date is None:
        accessed_date = datetime.now(timezone.utc).date()
    if fetch is None:
        fetch = reference.fetch_fred_series
    with TemporaryDirectory(prefix="cost-refresh-") as directory:
        stage = Path(directory).resolve() / "stage"
        receipt = prepare(root, stage, fetch, accessed_date)
        _publish(root, stage, receipt)
        return receipt["reference_rows"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare", action="store_true", help="stage only, without publishing"
    )
    parser.add_argument(
        "--stage", type=Path, help="fresh external directory for --prepare"
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    if args.prepare != (args.stage is not None):
        parser.error("--prepare and --stage must be used together")
    try:
        if args.prepare:
            prepare(
                args.root,
                args.stage,
                reference.fetch_fred_series,
                datetime.now(timezone.utc).date(),
            )
            print("PREPARED; promoted: false")
        else:
            rows = run_refresh(args.root)
            print(f"Published monthly cost refresh with {rows} reference rows")
    except (ValueError, OSError, RuntimeError) as error:
        action = "preparation" if args.prepare else "monthly cost refresh"
        parser.exit(2, f"{action} failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
