"""Fetch, fingerprint and check the public incident-analysis inputs.

Raw payloads remain outside the repository. Counts describe rows, not unique
worldwide events. GISIS is deliberately excluded from this collection.
"""

import argparse
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd
from requests import HTTPError, RequestException, get

from worldenergydata.common.validation import EnumRule

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = REPO_ROOT / "config/marine_safety_input_manifest.json"
UNKNOWN = "NOT_EVALUATED"
SOURCES = (
    {
        "id": "canadian_tsb",
        "path": "canadian_tsb/occurrence.csv",
        "url": "https://www.tsb.gc.ca/sites/default/files/stats/"
        "MARSISdb_MDOTW_VW_OCCURRENCE_PUBLIC.csv",
        "landing_url": "https://open.canada.ca/data/en/dataset/"
        "ad8d1b73-df09-4521-9bdb-61c529328218",
        "license": "Open Government Licence - Canada",
        "license_url": "https://open.canada.ca/en/open-government-licence-canada",
        "license_evidence_url": "https://open.canada.ca/data/en/dataset/"
        "ad8d1b73-df09-4521-9bdb-61c529328218",
    },
    {
        "id": "dlp_historical",
        "path": "dlp_historical/Accidents_1995-2012.csv",
        "url": "https://raw.githubusercontent.com/data-liberation-project/"
        "boating-accident-reports-1995-2012-muckrock/"
        "e637c182915bdc441e63a13641eaaf9a2c541463/data/converted/Accidents.csv",
        "landing_url": "https://github.com/data-liberation-project/"
        "boating-accident-reports-1995-2012-muckrock",
        "upstream_name": "Accidents.csv",
        "count_reconciliation": {
            "issue": 1529,
            "previously_reported_rows": 93237,
            "cause": "NOT_ESTABLISHED",
            "note": "The measured 80,340 records do not reproduce the 93,237 "
            "reported in #1529. Different exports or line versus record counts "
            "are possible explanations, not established causes. The archived "
            "historical filename does not establish equivalence.",
        },
        "license": "CC0-1.0 (converted CSV); public domain (original records)",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "license_evidence_url": "https://raw.githubusercontent.com/"
        "data-liberation-project/boating-accident-reports-1995-2012-muckrock/"
        "e637c182915bdc441e63a13641eaaf9a2c541463/README.md",
    },
)
REQUIRED_COLUMNS = {
    "canadian_tsb": {
        "OccID",
        "OccDate",
        "Summary",
        "AccIncTypeDisplayEng",
        "TotalDeaths",
    },
    "dlp_historical": {
        "BARDID",
        "Date",
        "Redactednarrative",
        "AccidentEvent1",
        "Numberdeaths",
    },
}
SOURCE_ID = EnumRule("source_id", set(REQUIRED_COLUMNS))


def sha256(path):
    """Hash the retained bytes without loading a large export into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_source(path: str | Path, source_id: str) -> pd.DataFrame:
    """Read a nonempty local CSV path for canadian_tsb or dlp_historical."""
    if not isinstance(source_id, str) or not SOURCE_ID.validate(source_id).is_valid:
        raise ValueError("Unknown incident source")
    if not isinstance(path, (str, Path)) or not Path(path).is_file():
        raise ValueError("Expected a local incident CSV path")
    # A blank in a column of YYYYMMDD dates must not turn the rest into floats.
    frame = pd.read_csv(
        path,
        encoding="utf-8-sig",
        low_memory=False,
        dtype={"OccDate": "string", "Date": "string"},
    )
    missing = REQUIRED_COLUMNS[source_id] - set(frame.columns)
    if missing:
        raise ValueError(f"Required columns missing for {source_id}: {sorted(missing)}")
    if frame.empty:
        raise ValueError(f"Incident input has no records: {source_id}")
    return frame


def normalize(frame: pd.DataFrame, source_id: str) -> pd.DataFrame:
    """Normalize a Canadian TSB or historical DLP CSV frame from read_source.

    Keep every row. Accept YYYY-MM-DD, YYYYMMDD and month-first M/D/YY or
    M/D/YYYY text with an optional local time after T or spaces/tabs:
    H:MM[:SS[.f]] with optional AM/PM, or compact 24-hour HHMM or
    HHMMSS[.f] (20200131T235959). A clock may end in Z, ±HH, ±HHMM or
    ±HH:MM. Offset hours are 00-23. Minutes and seconds are 00-59. Keep the written local day.
    YY 69-99 is 19YY and 00-68 is 20YY. Every other value, including
    non-text, a clock with no date, month 13, hour 24 and second 60, has no
    incident month. Missing casualty counts remain unknown.
    """
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("Expected an incident DataFrame")
    if not isinstance(source_id, str) or not SOURCE_ID.validate(source_id).is_valid:
        raise ValueError("Unknown incident source")
    tsb = source_id == "canadian_tsb"

    def column(name, default=""):
        return frame[name].fillna(default) if name in frame else default

    def number(name):
        return pd.to_numeric(frame.get(name, float("nan")), errors="raise")

    dates = frame["OccDate" if tsb else "Date"]
    text = dates.where(dates.map(lambda value: isinstance(value, str))).astype("string")
    # Require a written day. Keep the local clock and drop any offset, because
    # converting to UTC can move the incident into a different month.
    part = text.str.extract(
        r"^\s*(?:(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})"
        r"|(?P<cy>\d{4})(?P<cm>\d{2})(?P<cd>\d{2})"
        r"|(?P<um>\d{1,2})/(?P<ud>\d{1,2})/(?P<uy>\d{4}|\d{2}))"
        r"(?:(?:[Tt]|[ \t]+)(?:(?P<H>\d{1,2}):(?P<M>[0-5]\d)"
        r"(?::(?P<S>[0-5]\d)(?:[.,](?P<f>\d+))?)?"
        r"(?:\s*(?P<p>[AaPp])\.?[Mm]\.?)?"
        # Compact 24-hour clock: HHMM or HHMMSS[.f], as in 20200131T235959.
        r"|(?P<cH>[01]\d|2[0-3])(?P<cM>[0-5]\d)"
        r"(?:(?P<cS>[0-5]\d)(?:[.,](?P<cf>\d+))?)?)"
        r"(?:[Zz]|\s*[+-](?:[01]\d|2[0-3])(?::?[0-5]\d)?)?)?\s*$"
    )
    short = part["uy"].str.len().eq(2)
    pivot = part["uy"].where(~short, part["uy"].astype("Int64").lt(69).map(
        {True: "20", False: "19"}, na_action="ignore"
    ) + part["uy"])
    year = part["y"].fillna(part["cy"]).fillna(pivot)
    month = part["m"].fillna(part["cm"]).fillna(part["um"])
    day = part["d"].fillna(part["cd"]).fillna(part["ud"])
    for name in "HMSf":
        part[name] = part[name].fillna(part["c" + name])
    # A 12-hour clock needs hour 1-12; anything else becomes 99 and fails.
    hour = part["H"].fillna("0").astype("Int64")
    meridiem = part["p"].str.lower()
    twelve = hour.mod(12) + meridiem.eq("p").astype("Int64") * 12
    hour = hour.where(meridiem.isna(), twelve.where(hour.between(1, 12), 99))
    local = (
        year + "-" + month + "-" + day + " " + hour.astype("string") + ":"
        + part["M"].fillna("00") + ":" + part["S"].fillna("00") + "."
        + part["f"].fillna("0").str[:6]
    )
    # One strict format checks every field: month 13 or day 32 has no month.
    stamp = pd.to_datetime(local, errors="coerce", format="%Y-%m-%d %H:%M:%S.%f")

    return pd.DataFrame(
        {
            "incident_id": column("OccID" if tsb else "BARDID"),
            "date": stamp,
            "vessel_name": "",
            "description": column("Summary" if tsb else "Redactednarrative"),
            "severity": column("OccClassDisplayEng", "Unknown") if tsb else "Unknown",
            "location": column("ProvinceDisplayEng") if tsb else column("State"),
            "fatalities": number("TotalDeaths" if tsb else "Numberdeaths"),
            "injuries": (
                number("TotalMinorInjuries") + number("TotalSeriousInjuries")
                if tsb
                else number("Numberinjured")
            ),
            "incident_type": column(
                "AccIncTypeDisplayEng" if tsb else "AccidentEvent1"
            ),
            "source": "Canadian TSB" if tsb else "DLP Historical",
        },
        index=frame.index,
    )


def analyse_frames(frames):
    combined = pd.concat(
        [normalize(frame, source_id) for source_id, frame in frames.items()],
        ignore_index=True,
    )
    retained = combined[combined["description"].str.strip().ne("")].copy()
    foundering = retained[
        retained["incident_type"].str.contains(
            "founder|capsiz|sinking", case=False, na=False
        )
    ]
    fatality = retained[retained["fatalities"] > 0]
    counts = {
        "input_rows": len(combined),
        "excluded_empty_description_rows": len(combined) - len(retained),
        "analysed_rows": len(retained),
        "foundering_rows": len(foundering),
        "fatal_incident_rows": len(fatality),
    }
    return {
        "all_incidents": retained,
        "hatch": retained,
        "foundering": foundering,
        "fatality": fatality,
        "counts": counts,
    }


def load_inputs(raw_dir, manifest_path=DEFAULT_MANIFEST):
    """Require both files, their recorded digests and exact count agreement."""
    if raw_dir is None:
        raise FileNotFoundError("Required incident input directory: supply --input-dir")
    from worldenergydata.marine_safety.synthetic import refuse_synthetic

    root = refuse_synthetic(Path(raw_dir).resolve())
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    sources = manifest["sources"]
    if sorted(source["id"] for source in sources) != sorted(REQUIRED_COLUMNS):
        raise ValueError("Manifest must contain exactly the two public sources")
    frames = {}
    for source in sources:
        path = (root / source["path"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Input path must remain inside the raw input directory")
        if not path.is_file():
            raise FileNotFoundError(
                f"Required incident input missing: {source['path']}"
            )
        refuse_synthetic(path)
        if source["status"] != "FETCHED":
            raise ValueError(
                f"Input is NOT_EVALUATED: {source['id']}; run the fetch script"
            )
        if sha256(path) != source["sha256"]:
            raise ValueError(f"SHA-256 mismatch: {source['id']}")
        frame = read_source(path, source["id"])
        if len(frame) != source["row_count"]:
            raise ValueError(f"Count agreement failed: {source['id']} row_count")
        frames[source["id"]] = frame
    result = analyse_frames(frames)
    if result["counts"] != manifest["counts"]:
        raise ValueError("Count agreement failed: analysis differs from manifest")
    result["manifest"] = manifest
    return result


def download_input(source, temporary):
    """Retry an HTTP access rejection once with an explicit application agent."""
    source["attempts"] = []
    for attempt in range(2):
        headers = {"User-Agent": "PublicIncidentInputs/1.0"} if attempt else {}
        record = {"user_agent": headers.get("User-Agent", "requests default")}
        source["attempts"].append(record)
        try:
            with get(
                source["url"], timeout=60, stream=True, headers=headers
            ) as response:
                status = response.status_code
                layer = "http-access" if status in (401, 403) else "http"
                record.update(http_status=status, response_layer=layer)
                source["response_layer"] = layer
                response.raise_for_status()
                with temporary.open("wb") as stream:
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        stream.write(chunk)
            return
        except HTTPError as error:
            status = error.response.status_code
            layer = "http-access" if status in (401, 403) else "http"
            record.update(http_status=status, response_layer=layer)
            source["response_layer"] = layer
            if status != 403 or attempt:
                raise
        except (RequestException, TimeoutError):
            record["response_layer"] = source["response_layer"] = "network"
            raise


def reuse_verified_archive(root, source, previous):
    """Preserve provenance only when the previous bytes and row count verify."""
    if previous.get("status") != "FETCHED" or previous.get("url") != source["url"]:
        return None
    path = (root / previous["path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        source["archive_error"] = "Previous archive missing or outside input directory"
        return None
    if sha256(path) != previous["sha256"]:
        source["archive_error"] = "Previous archive digest mismatch"
        return None
    frame = read_source(path, source["id"])
    if len(frame) != previous["row_count"]:
        source["archive_error"] = "Previous archive row count mismatch"
        return None
    for key in ("status", "path", "sha256", "row_count", "download_date_utc"):
        source[key] = previous[key]
    if "retrieval_method" in previous:
        # Reused bytes keep how they were obtained (e.g. a browser download).
        source["retrieval_method"] = previous["retrieval_method"]
    return frame


def verified_frame(root, source):
    """Return a source frame only when it verifies as load_inputs requires."""
    if source.get("status") != "FETCHED":
        return None
    path = (root / str(source["path"])).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    if sha256(path) != source.get("sha256"):
        return None
    try:
        frame = read_source(path, source["id"])
    except ValueError:
        return None
    if len(frame) != source.get("row_count"):
        return None
    return frame


def fetch_inputs(raw_dir, manifest_path=DEFAULT_MANIFEST):
    """Retain immutable downloads and record unavailable sources explicitly."""
    root = Path(raw_dir).resolve()
    if root == REPO_ROOT or REPO_ROOT in root.parents:
        raise ValueError("Raw input directory must be outside the repository")
    output = Path(manifest_path)
    previous = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    prior_sources = {source["id"]: source for source in previous.get("sources", [])}
    manifest = {
        "schema_version": 1,
        "dataset": "public-marine-incident-inputs",
        "method_version": "public-input-row-counts-v1",
        "units": "records",
        "readiness": "unavailable",
        "sources": [],
        "excluded_sources": [
            {
                "id": "imo_gisis",
                "reason": "Requires an account and manual export; excluded.",
            }
        ],
        "counts": UNKNOWN,
        "revisions": previous.get(
            "revisions",
            json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8")).get(
                "revisions", []
            ),
        ),
    }
    frames = {}
    root.mkdir(parents=True, exist_ok=True)
    for definition in SOURCES:
        source = dict(definition)
        source.update(
            dict.fromkeys(("download_date_utc", "sha256", "row_count"), UNKNOWN)
        )
        source["status"] = UNKNOWN
        source["attempted_at_utc"] = (
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        )
        try:
            # Keep even partial payloads in the approved external archive,
            # independently of TMPDIR/TEMP or the caller's working directory.
            with tempfile.TemporaryDirectory(
                prefix="marine-input-", dir=root
            ) as scratch:
                temporary = Path(scratch) / "input.csv"
                download_input(source, temporary)
                frame = read_source(temporary, source["id"])
                digest = sha256(temporary)
                relative = Path("sha256") / digest / Path(source["path"]).name
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    if sha256(destination) != digest:
                        raise ValueError("Retained input digest mismatch")
                else:
                    with (
                        destination.open("xb") as stream,
                        temporary.open("rb") as incoming,
                    ):
                        shutil.copyfileobj(incoming, stream)
                if sha256(destination) != digest:
                    raise ValueError("Saved input digest mismatch")
                source.update(
                    status="FETCHED",
                    path=relative.as_posix(),
                    sha256=digest,
                    download_date_utc=datetime.now(timezone.utc)
                    .isoformat()
                    .replace("+00:00", "Z"),
                    row_count=len(frame),
                )
                frames[source["id"]] = frame
        except HTTPError as error:
            source["error"] = (
                f"HTTP {error.response.status_code}: {error.response.reason}"
            )
        except (RequestException, TimeoutError):
            source["error"] = "Network request failed or timed out"
        if source["status"] != "FETCHED":
            frame = reuse_verified_archive(
                root, source, prior_sources.get(source["id"], {})
            )
            if frame is not None:
                frames[source["id"]] = frame
        manifest["sources"].append(source)
    if len(frames) == len(SOURCES):
        manifest["counts"] = analyse_frames(frames)["counts"]
        manifest["readiness"] = "count-agreement-only"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    if json.loads(output.read_text(encoding="utf-8")) != manifest:
        raise ValueError("Saved manifest readback failed")
    return manifest


def record_manual_input(raw_dir, source_id, download, retrieved_utc, manifest_path):
    """Record a file fetched in a browser when the host refuses scripts (#1529).

    The bytes are kept content-addressed outside the repository; the manifest
    gains the digest, row count and stated retrieval time, and counts are
    re-derived only when every source verifies. Nothing is written on error.
    """
    root = Path(raw_dir).resolve()
    if root == REPO_ROOT or REPO_ROOT in root.parents:
        raise ValueError("Raw input directory must be outside the repository")
    if source_id not in REQUIRED_COLUMNS:
        raise ValueError(f"Unknown incident input: {source_id}")
    try:
        stamp = datetime.fromisoformat(retrieved_utc.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Retrieval time must be ISO 8601 UTC") from error
    if stamp.utcoffset() is None or stamp.utcoffset().total_seconds():
        raise ValueError("Retrieval time must be ISO 8601 UTC")
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    frame = read_source(download, source_id)
    source = next(s for s in manifest["sources"] if s["id"] == source_id)
    digest = sha256(download)
    relative = Path("sha256") / digest / Path(source["path"]).name
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        shutil.copyfile(download, destination)
    if sha256(destination) != digest:
        raise ValueError("Retained input digest mismatch")
    source.pop("error", None)
    source.update(
        status="FETCHED",
        path=relative.as_posix(),
        sha256=digest,
        row_count=int(len(frame)),
        download_date_utc=retrieved_utc,
        retrieval_method="manual-browser",
    )
    # Counts derived from earlier bytes never stand beside a new input.
    manifest["counts"] = UNKNOWN
    manifest["readiness"] = "unavailable"
    frames = {}
    for item in manifest["sources"]:
        frame = verified_frame(root, item)
        if frame is not None:
            frames[item["id"]] = frame
    if sorted(frames) == sorted(REQUIRED_COLUMNS):
        manifest["counts"] = analyse_frames(frames)["counts"]
        manifest["readiness"] = "count-agreement-only"
    Path(manifest_path).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def provenance_html(manifest):
    """Render the same provenance and count definitions used by agreement checks."""
    revisions = "".join(
        "<tr>"
        + "".join(
            f"<td>{escape(str(revision[key]))}</td>"
            for key in ("revision", "date", "changes")
        )
        + "</tr>"
        for revision in manifest.get("revisions", [])
    )
    rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{escape(str(source[key]))}</td>"
            for key in (
                "id",
                "url",
                "download_date_utc",
                "sha256",
                "row_count",
                "status",
            )
        )
        + "</tr>"
        for source in manifest["sources"]
    )
    counts = manifest["counts"]
    count_text = (
        "NOT_EVALUATED — not yet re-derived; both public inputs are required."
        if counts == UNKNOWN
        else escape(json.dumps(counts, sort_keys=True))
    )
    return f"""<section class="section" id="input-provenance">
<h2>Public-input analysis basis</h2>
<p>Summary: combined and filtered record counts: {count_text}</p>
<h3>Revision history</h3>
<table><tr><th>Revision</th><th>Date</th><th>What changed and why</th></tr>
{revisions}</table>
<h3>Sources and counts</h3>
<table><tr><th>Source</th><th>Download URL</th><th>Downloaded (UTC)</th>
<th>SHA-256</th><th>Records</th><th>Status</th></tr>{rows}</table>
<p>IMO GISIS is excluded because it requires an account and manual export.
A blocked download has no measured count or digest. Earlier charts on this page
remain unverified; they are not results of this public-input run.</p>
<p>Method: concatenate public records without deduplication or date filtering;
remove missing, empty and whitespace-only descriptions; select foundering rows
by case-insensitive founder|capsiz|sinking in the incident type; select fatal
incident rows by deaths greater than zero. Missing death and injury counts
remain unknown. Only reported deaths enter fatality statistics. Counts are records,
not unique global events. Hatch detection and detailed charts remain unverified.</p>
</section>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify retained inputs without downloading",
    )
    parser.add_argument(
        "--record-manual",
        metavar="SOURCE_ID=PATH",
        help="Record a file downloaded in a browser (needs --retrieved-utc)",
    )
    parser.add_argument("--retrieved-utc", help="Browser download time, ISO 8601 UTC")
    args = parser.parse_args()
    if args.record_manual:
        if not args.retrieved_utc:
            parser.error("--record-manual needs --retrieved-utc")
        source_id, _, path = args.record_manual.partition("=")
        manifest = record_manual_input(
            args.raw_dir, source_id, Path(path), args.retrieved_utc, args.manifest
        )
        print(json.dumps(manifest["counts"], indent=2))
        return 0 if manifest["counts"] != UNKNOWN else 1
    if args.check:
        result = load_inputs(args.raw_dir, args.manifest)
        print(json.dumps(result["counts"], indent=2))
        return 0
    manifest = fetch_inputs(args.raw_dir, args.manifest)
    for source in manifest["sources"]:
        print(
            f"{source['id']}: {source['status']}; {source.get('error', 'downloaded')}"
        )
    return 0 if manifest["counts"] != UNKNOWN else 1


if __name__ == "__main__":
    raise SystemExit(main())
