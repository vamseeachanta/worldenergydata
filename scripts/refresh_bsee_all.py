#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas>=2.3.3,<3", "requests>=2.32,<3", "openpyxl>=3.1.5,<4"]
# ///
"""Refresh or verify the BOEM/BSEE binary cache using the URL registry.

Usage:
    make data                                         # Full refresh
    make data-dry                                     # Show plan only
    uv run scripts/refresh_bsee_all.py --workers 2     # Limit parallelism
    uv run scripts/refresh_bsee_all.py --dir war       # Single directory
    uv run scripts/refresh_bsee_all.py --skip-ogor     # Skip OGOR-A yearly
    uv run scripts/refresh_bsee_all.py --force --write-digests baseline.json
    uv run scripts/refresh_bsee_all.py --verify baseline.json
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import pickle
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

    from worldenergydata.bsee.data.refresh.url_registry import DatasetSpec

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
log = logging.getLogger("bsee-refresh")

PROGRESS_EVERY_BYTES = 5 * 1024 * 1024  # log every 5 MB
CHUNK_SIZE = 32 * 1024  # 32 KB download chunks
MAX_RETRIES = 3
INITIAL_BACKOFF_S = 10
LFS_SIGNATURE = b"version https://git-lfs"

# Minimum inputs for the WAR join and borehole milestone consumers.
REQUIRED_COLUMNS = {
    ("war", "mv_war_main.bin"): (
        "SN_WAR",
        "API_WELL_NUMBER",
        "WAR_START_DT",
        "WAR_END_DT",
    ),
    ("war", "mv_war_main_prop.bin"): ("SN_WAR", "WELL_ACTIVITY_CD"),
    ("borehole", "mv_boreholes_all.bin"): (
        "API_WELL_NUMBER",
        "WELL_SPUD_DATE",
        "TOTAL_DEPTH_DATE",
        "BOREHOLE_STAT_CD",
    ),
}


def _get_requests():
    """Import requests lazily so --help/module import stays lightweight."""
    import requests

    return requests


# ── Result dataclass ──────────────────────────────────────────────


@dataclass
class RefreshResult:
    bin_dir: str
    status: str  # "success", "failed", "skipped"
    bins_written: int = 0
    rows_total: int = 0
    bytes_downloaded: int = 0
    error: str = ""
    duration_s: float = 0.0
    digests: dict[str, str] = field(default_factory=dict)
    bins_planned: int = 0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


# ── Helpers ───────────────────────────────────────────────────────


def _slug(name: str) -> str:
    """Sanitize a ZIP-member stem or worksheet name into a bin-name token.

    BOEM workbook names carry spaces, commas, and mixed case
    ("2023 - Table 4 Final"); bins need stable filesystem-safe names.
    """
    import re

    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def is_lfs_stub(path: Path) -> bool:
    """Return True if *path* is a Git LFS pointer file."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(40)
        return header.startswith(LFS_SIGNATURE)
    except OSError:
        return False


def _has_cached_data(path: Path) -> bool:
    """Check cache presence without deserializing an untrusted pickle."""
    return path.is_file() and path.stat().st_size > 0 and not is_lfs_stub(path)


def backup_bin(target: Path, run_tag: str) -> Path | None:
    """Move *target* aside to <name>.bak-<run_tag> before a forced overwrite.

    Returns the backup path, or None if *target* did not exist.  Keeps the
    prior (possibly golden-baseline) data recoverable across a --force run.
    """
    if not target.exists():
        return None
    bak = target.with_name(f"{target.name}.bak-{run_tag}")
    target.rename(bak)
    return bak


# ── Orchestrator ──────────────────────────────────────────────────


class BSEERefreshOrchestrator:
    BIN_ROOT = Path("data/modules/bsee/bin")  # relative to project root

    def __init__(
        self,
        project_root: Path,
        workers: int = 4,
        dry_run: bool = False,
        force: bool = False,
    ):
        self.project_root = project_root
        self.bin_root = project_root / self.BIN_ROOT
        self.workers = workers
        self.dry_run = dry_run
        self._record_digests = False
        # When force=True, overwrite real data instead of skipping it, moving
        # each replaced bin aside to <name>.bak-<run_tag> first.
        self.force = force
        self.run_tag = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
        requests = _get_requests()
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "WorldEnergyData/1.0 (BSEE Data Refresh)",
                "Accept": "application/zip, application/octet-stream, */*",
            }
        )
        self.results: list[RefreshResult] = []

    # ── download ──────────────────────────────────────────────────

    def _download_zip(self, url: str, timeout_s: int) -> bytes | None:
        """Download *url* with retry and exponential backoff.

        Returns the raw bytes of the response, or None on total failure.
        """
        backoff = INITIAL_BACKOFF_S
        current_timeout = timeout_s

        requests = _get_requests()
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                log.info(
                    "  [attempt %d/%d] GET %s (timeout %ds)",
                    attempt,
                    MAX_RETRIES,
                    url,
                    current_timeout,
                )
                resp = self.session.get(
                    url,
                    stream=True,
                    timeout=current_timeout,
                )
                resp.raise_for_status()

                chunks: list[bytes] = []
                downloaded = 0
                last_logged = 0
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    chunks.append(chunk)
                    downloaded += len(chunk)
                    if downloaded - last_logged >= PROGRESS_EVERY_BYTES:
                        log.info(
                            "    ... %.1f MB downloaded",
                            downloaded / (1024 * 1024),
                        )
                        last_logged = downloaded

                data = b"".join(chunks)
                log.info(
                    "  download complete: %.2f MB",
                    len(data) / (1024 * 1024),
                )
                return data

            except (requests.RequestException, OSError) as exc:
                log.warning("  attempt %d failed: %s", attempt, exc)
                if attempt < MAX_RETRIES:
                    log.info("  retrying in %ds ...", backoff)
                    time.sleep(backoff)
                    backoff *= 2
                    current_timeout = int(current_timeout * 1.5)

        log.error("  all %d download attempts failed for %s", MAX_RETRIES, url)
        return None

    # ── zip → bins ────────────────────────────────────────────────

    def _process_zip_to_bins(
        self,
        zip_bytes: bytes,
        spec: "DatasetSpec",
    ) -> RefreshResult:
        """Convert ZIP bytes for a registry DatasetSpec into cached DataFrames.

        OGOR-A members must contain well records in the published field order.
        Other delimited datasets use header inference.
        """
        t0 = time.monotonic()
        bin_dir_path = self.bin_root / spec.bin_dir
        bin_dir_path.mkdir(parents=True, exist_ok=True)

        bins_written = 0
        rows_total = 0
        written_bins: set[str] = set()
        digests: dict[str, str] = {}
        errors: list[str] = []

        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                data_files = [
                    n
                    for n in zf.namelist()
                    if n.lower().endswith((".txt", ".csv", ".xlsx"))
                ]
                if not data_files:
                    return RefreshResult(
                        bin_dir=spec.bin_dir,
                        status="failed",
                        error="ZIP contains no .txt/.csv/.xlsx files",
                        bytes_downloaded=len(zip_bytes),
                        duration_s=time.monotonic() - t0,
                    )

                def _skip(bin_name: str) -> bool:
                    # Protect real (non-stub) data: skip BEFORE parsing so
                    # idempotent re-runs don't pay the parse cost. --force
                    # never skips (backup happens at write time below).
                    target = bin_dir_path / bin_name
                    if target.exists() and not target.is_file():
                        errors.append(f"Not a regular file: {bin_name}")
                        return True
                    if not self.force and _has_cached_data(target):
                        log.info("    skip %s (already real data)", bin_name)
                        return True
                    return False

                for filename in data_files:
                    raw = zf.read(filename)

                    if spec.is_ogor_a:
                        from worldenergydata.bsee.data.ogor import read_ogor_records

                        name = Path(filename).stem + ".bin"
                        if _skip(name):
                            continue
                        try:
                            frames = [(name, read_ogor_records(raw))]
                        except ValueError as exc:
                            errors.append(f"Invalid OGOR-A table {name}: {exc}")
                            continue
                    else:
                        frames = self._member_frames(filename, raw, _skip)

                    for bin_name, df in frames:
                        target = bin_dir_path / bin_name

                        if bin_name in spec.expected_bins:
                            columns = REQUIRED_COLUMNS.get((spec.bin_dir, bin_name), ())
                            missing_columns = sorted(set(columns) - set(df.columns))
                            problems = []
                            if len(df) == 0:
                                problems.append("no rows")
                            if missing_columns:
                                problems.append(
                                    "missing columns: " + ", ".join(missing_columns)
                                )
                            if problems:
                                error = (
                                    f"Invalid required table {bin_name}: "
                                    + "; ".join(problems)
                                )
                                errors.append(error)
                                log.error("    %s", error)
                                continue

                        # Serialize beside the destination before replacing it.
                        # An interrupted pickle must never become a final bin.
                        temporary = None
                        try:
                            with tempfile.NamedTemporaryFile(
                                dir=bin_dir_path,
                                prefix=f".{bin_name}.",
                                suffix=".tmp",
                                delete=False,
                            ) as fh:
                                temporary = Path(fh.name)
                                pickle.dump(df, fh)
                            if self._record_digests and bin_name in spec.expected_bins:
                                key = f"{spec.bin_dir}/{bin_name}"
                                digests[key] = _sha256(temporary)
                            if target.exists() and not is_lfs_stub(target):
                                bak = backup_bin(target, self.run_tag)
                                if bak is not None:
                                    log.info(
                                        "    backed up %s -> %s", bin_name, bak.name
                                    )
                            temporary.replace(target)
                        finally:
                            if temporary is not None:
                                temporary.unlink(missing_ok=True)

                        rows_total += len(df)
                        bins_written += 1
                        written_bins.add(bin_name)
                        log.info(
                            "    wrote %s (%d rows)",
                            bin_name,
                            len(df),
                        )

        except zipfile.BadZipFile as exc:
            return RefreshResult(
                bin_dir=spec.bin_dir,
                status="failed",
                error=f"Bad ZIP: {exc}",
                bytes_downloaded=len(zip_bytes),
                duration_s=time.monotonic() - t0,
            )

        missing_bins = [
            name
            for name in spec.expected_bins
            if not _has_cached_data(bin_dir_path / name)
        ]
        if missing_bins:
            errors.append(
                "Missing, empty or LFS stub required outputs: "
                + ", ".join(missing_bins)
            )
        if self.force:
            not_rewritten = sorted(set(spec.expected_bins) - written_bins)
            if not_rewritten:
                errors.append(
                    "Required outputs not rewritten: " + ", ".join(not_rewritten)
                )
        return RefreshResult(
            bin_dir=spec.bin_dir,
            status="failed" if errors else "success",
            bins_written=bins_written,
            digests=digests if not errors else {},
            rows_total=rows_total,
            bytes_downloaded=len(zip_bytes),
            error="; ".join(errors),
            duration_s=time.monotonic() - t0,
        )

    def _member_frames(self, filename: str, raw: bytes, skip=None):
        """Yield ``(bin_name, DataFrame)`` pairs for one ZIP member.

        Delimited members (.txt/.csv) keep their historical behavior: one
        bin named after the member stem, parsed with header inference.
        Workbook members (.xlsx — BOEM FieldReserves tables, #847) yield
        one bin per sheet, named ``<stem-slug>__<sheet-slug>.bin`` and
        pickled as the raw ``header=None`` grid: the sheets carry
        multi-row human headers, so downstream parsers own header
        detection (see scripts/field_development/build_lt_reserves_discovery.py).

        *skip* is an optional ``skip(bin_name) -> bool`` predicate checked
        BEFORE parsing, so idempotent re-runs over already-real bins do
        not pay the parse cost.
        """
        import pandas as pd

        skip = skip or (lambda _name: False)
        stem = Path(filename).stem
        if filename.lower().endswith(".xlsx"):
            xf = pd.ExcelFile(io.BytesIO(raw))
            for sheet_name in xf.sheet_names:
                bin_name = f"{_slug(stem)}__{_slug(sheet_name)}.bin"
                if skip(bin_name):
                    continue
                yield bin_name, xf.parse(sheet_name, header=None)
            return

        bin_name = f"{stem}.bin"
        if skip(bin_name):
            return

        # Try utf-8 first, fall back to latin-1
        for encoding in ("utf-8", "latin-1"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="replace")

        # Detect delimiter: comma vs pipe
        df = self._read_csv_text(
            text, preserve_war_key=stem in ("mv_war_main", "mv_war_main_prop")
        )
        if df is None:
            log.warning("    could not parse %s — skipping", filename)
            return
        yield bin_name, df

    @staticmethod
    def _read_csv_text(
        text: str, *, preserve_war_key: bool = False
    ) -> "pd.DataFrame | None":
        """Parse CSV text, trying comma then pipe delimiter."""
        import pandas as pd

        single_column = None
        for sep in (",", "|"):
            try:
                df = pd.read_csv(
                    io.StringIO(text),
                    sep=sep,
                    low_memory=False,
                    encoding_errors="replace",
                    # WAR join identifiers are text, including leading zeroes.
                    dtype={"SN_WAR": str} if preserve_war_key else None,
                )
                # Heuristic: a valid parse should produce >1 column for most
                # BSEE datasets (unless it is genuinely single-column).
                if len(df.columns) > 1:
                    return df
                if single_column is None:
                    single_column = df
            except Exception:
                continue
        return single_column

    # ── single spec refresh ───────────────────────────────────────

    def refresh_single(self, spec: "DatasetSpec") -> RefreshResult:
        """Download and process one DatasetSpec."""
        t0 = time.monotonic()
        bin_dir_path = self.bin_root / spec.bin_dir
        pending = [
            name
            for name in spec.expected_bins
            if self.force or not _has_cached_data(bin_dir_path / name)
        ]
        if not pending:
            log.info("[%s] already cached — skipping %s", spec.bin_dir, spec.zip_url)
            return RefreshResult(
                bin_dir=spec.bin_dir,
                status="skipped",
                duration_s=time.monotonic() - t0,
            )

        if self.dry_run:
            reason = "bins to rewrite" if self.force else "missing, empty or stub bins"
            log.info(
                "[%s] DRY-RUN: would download %s → %d %s: %s",
                spec.bin_dir,
                spec.zip_url,
                len(pending),
                reason,
                ", ".join(pending),
            )
            return RefreshResult(
                bin_dir=spec.bin_dir,
                status="skipped",
                bins_planned=len(pending),
                duration_s=time.monotonic() - t0,
            )

        # Download
        log.info("[%s] starting refresh  %s", spec.bin_dir, spec.zip_url)
        zip_bytes = self._download_zip(spec.zip_url, spec.timeout_s)
        if zip_bytes is None:
            return RefreshResult(
                bin_dir=spec.bin_dir,
                status="failed",
                error=f"Download failed after {MAX_RETRIES} retries",
                duration_s=time.monotonic() - t0,
            )

        # Process
        result = self._process_zip_to_bins(zip_bytes, spec)
        result.duration_s = time.monotonic() - t0
        return result

    # ── bulk refresh ──────────────────────────────────────────────

    def refresh_all(
        self,
        specs: list["DatasetSpec"],
        *,
        digest_path: Path | None = None,
    ) -> list[RefreshResult]:
        """Run refresh in two phases: regular first, then OGOR-A."""
        if self.dry_run:
            digest_path = None
        self._record_digests = digest_path is not None
        if digest_path is not None:
            if digest_path.exists():
                raise FileExistsError(digest_path)
            if digest_path.resolve().is_relative_to(self.bin_root.resolve()):
                raise ValueError("store refresh digests outside the cache")
            if not digest_path.parent.is_dir():
                raise FileNotFoundError(digest_path.parent)
        regular = [s for s in specs if not s.is_ogor_a]
        ogor_a = [s for s in specs if s.is_ogor_a]

        results: list[RefreshResult] = []

        # Phase 1 — regular specs
        if regular:
            log.info(
                "=== Phase 1: %d regular datasets (%d workers) ===",
                len(regular),
                self.workers,
            )
            results.extend(self._run_pool(regular, self.workers))

        # Phase 2 — OGOR-A (gentler on BSEE)
        if ogor_a:
            ogor_workers = max(self.workers - 1, 1)
            log.info(
                "=== Phase 2: %d OGOR-A datasets (%d workers) ===",
                len(ogor_a),
                ogor_workers,
            )
            results.extend(self._run_pool(ogor_a, ogor_workers))

        self.results = results
        if digest_path is not None and not any(r.status == "failed" for r in results):
            self._write_digests(digest_path, results)
        return results

    def _write_digests(self, path: Path, results: list[RefreshResult]) -> None:
        """Only attest to bytes staged by this refresh and still present."""
        verified = {}
        for result in results:
            for name, expected in result.digests.items():
                if name in verified:
                    raise ValueError(f"duplicate refresh output: {name}")
                if _sha256(self.bin_root / name) != expected:
                    raise ValueError(f"refresh output changed before audit: {name}")
                verified[name] = expected
        if not verified:
            log.warning("No registered tables rewritten. No digest file created.")
            return
        with path.open("x", encoding="utf-8") as stream:
            json.dump(verified, stream, sort_keys=True, indent=2)
            stream.write("\n")
        log.info("Recorded %d refresh digests in %s", len(verified), path)

    def _run_pool(
        self,
        specs: list["DatasetSpec"],
        workers: int,
    ) -> list[RefreshResult]:
        results: list[RefreshResult] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(self.refresh_single, spec): spec for spec in specs}
            for future in as_completed(futures):
                spec = futures[future]
                try:
                    result = future.result()
                except Exception as exc:
                    result = RefreshResult(
                        bin_dir=spec.bin_dir,
                        status="failed",
                        error=str(exc),
                    )
                results.append(result)
                if self.dry_run:
                    continue  # The plan already includes one line per archive.
                log.info(
                    "[%s] %s  bins=%d  rows=%d  %.1fs",
                    result.bin_dir,
                    result.status,
                    result.bins_written,
                    result.rows_total,
                    result.duration_s,
                )
        return results

    # ── summary ───────────────────────────────────────────────────

    def print_summary(self, results: list[RefreshResult]) -> None:
        total = len(results)
        success = sum(1 for r in results if r.status == "success")
        failed = sum(1 for r in results if r.status == "failed")
        skipped = sum(1 for r in results if r.status == "skipped")
        bins_written = sum(r.bins_written for r in results)
        total_bytes = sum(r.bytes_downloaded for r in results)
        total_rows = sum(r.rows_total for r in results)
        total_duration = sum(r.duration_s for r in results)

        minutes = int(total_duration) // 60
        seconds = int(total_duration) % 60

        print()
        print("=== BSEE DATA REFRESH SUMMARY ===")
        if self.dry_run:
            downloads = sum(r.bins_planned > 0 for r in results)
            print(f"Planned downloads: {downloads}/{total} | Failed: {failed}")
            print(f"Registered bins to write: {sum(r.bins_planned for r in results)}")
        else:
            print(f"Success: {success}/{total} | Failed: {failed} | Skipped: {skipped}")
        print(f"Bins written: {bins_written}")
        print(f"Rows loaded:  {total_rows:,}")
        print(f"Total downloaded: {total_bytes / (1024 * 1024):.1f} MB")
        print(f"Duration: {minutes}m {seconds}s")

        failures = [r for r in results if r.status == "failed"]
        if failures:
            print()
            print("FAILURES:")
            for r in failures:
                print(f"  {r.bin_dir}: {r.error}")


# ── CLI ───────────────────────────────────────────────────────────


def _find_project_root() -> Path:
    """Walk up from this script's location looking for pyproject.toml."""
    current = Path(__file__).resolve().parent
    while current != current.parent:
        if (current / "pyproject.toml").exists():
            return current
        current = current.parent
    # Fallback: assume scripts/ is one level below project root
    return Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fill missing, empty or LFS placeholder BOEM/BSEE binaries "
        "or verify the cache against trusted SHA-256 digests.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show download plan without executing.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of parallel download threads (default: 4).",
    )
    parser.add_argument(
        "--dir",
        type=str,
        default=None,
        help="Refresh only this bin subdirectory (e.g. 'platstruc').",
    )
    parser.add_argument(
        "--skip-ogor",
        action="store_true",
        help="Skip OGOR-A yearly production files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Refresh datasets that are already real data (not just LFS "
        "stubs).  Each replaced bin is backed up to <name>.bak-<UTCstamp>. "
        "OGOR-A years run from 1996 to OGOR_A_LAST_FINALIZED_YEAR in "
        "url_registry.py; ogoradelimit is the year in progress.  For the "
        "recent years only, use scripts/refresh_bsee_ogor_recent.py.",
    )
    parser.add_argument(
        "--write-digests",
        type=Path,
        metavar="FILE",
        help="New audit JSON outside the cache for registered bins written this run.",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        metavar="FILE",
        help="Check selected bins against trusted digest JSON offline. "
        "Print a JSON report and exit 1 unless every bin matches.",
    )
    args = parser.parse_args()
    if args.verify is not None and (args.force or args.dry_run or args.write_digests):
        parser.error(
            "--verify cannot be combined with --force, --dry-run or --write-digests"
        )

    project_root = _find_project_root()
    log.info("Project root: %s", project_root)

    from workspace_bootstrap import bootstrap_workspace

    bootstrap_workspace(project_root)

    from worldenergydata.bsee.data.refresh.url_registry import (
        get_all_specs,
        get_regular_specs,
        get_specs_for_dir,
    )

    # Build spec list based on CLI flags
    if args.dir is not None:
        specs = get_specs_for_dir(args.dir)
        if not specs:
            message = f"No specs found for directory '{args.dir}'"
            if args.verify is not None:
                parser.error(message)
            log.error(message)
            sys.exit(1)
        log.info("Filtered to %d spec(s) for dir '%s'", len(specs), args.dir)
    elif args.skip_ogor:
        specs = list(get_regular_specs())
        log.info("Skipping OGOR-A: %d regular specs", len(specs))
    else:
        specs = list(get_all_specs())
        log.info("Full registry: %d total specs", len(specs))

    if args.verify is not None:
        from bsee.audit_registry_cache import audit

        try:
            report = audit(
                specs, project_root / BSEERefreshOrchestrator.BIN_ROOT, args.verify
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(report, indent=2))
        if not report["all_files_match"]:
            sys.exit(1)
        return

    orchestrator = BSEERefreshOrchestrator(
        project_root=project_root,
        workers=args.workers,
        dry_run=args.dry_run,
        force=args.force,
    )
    if args.force and not args.dry_run:
        log.info("FORCE mode: existing bins backed up to .bak-%s", orchestrator.run_tag)

    try:
        results = orchestrator.refresh_all(specs, digest_path=args.write_digests)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    orchestrator.print_summary(results)

    if any(r.status == "failed" for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
