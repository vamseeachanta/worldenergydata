"""Count new-well permits by rig type and incident investigations from BSEE raw data.

Downloads two public raw data files from the BSEE Data Center
(https://www.data.bsee.gov/Main/RawData.aspx), US federal government data:

- Application for Permit to Drill (APDRawData.zip)
- Incident Investigations (IncInvRawData.zip)

and prints the counts as JSON. With ``--out`` it also writes the counts as CSV.

Counting rules
- A new-well permit is counted once per well (API well number): the permit with the
  lowest SN_APD among the "New Well" permits of that well in the Gulf of Mexico region
  (REGION_CODE "G"), by the year of its requested spud date, with the rig type that
  permit names. SN_APD order is taken as submission order. Wells whose first permit
  gives no readable requested spud date are left out and counted in ``no_spud_date``
  across all years. Eligible rows without an API well number are excluded and counted
  as rows (not wells) in ``no_api_well_number``.
- Non-finite depths are excluded from water-depth statistics and counted in
  ``nonfinite_water_depth``. The permits still count toward rig totals.
- Rig types: JACKUP, DRILLSHIP, SEMISUBMERSIBLE, DP SEMISUBMERSIBLE, PLATFORM and
  SUBMERSIBLE are named after trimming and upper-casing RIG_TYPE_CODE.
  Every other value, including a blank or unknown code, is grouped as "Other", and the
  grouped codes are printed in ``other_grouped``. No share threshold is computed.
- Investigations are counted by kind (DISTRICT or PANEL) and status (as listed).
  Pending panel investigations are listed by incident date; pending district
  investigations are counted by incident year.

Usage (standard library only; network is needed only when a file is not in --data-dir):

    python examples/bsee/rawdata_fact_check/count_rawdata.py --data-dir bsee-raw
    python examples/bsee/rawdata_fact_check/count_rawdata.py --out bsee-out
    python examples/bsee/rawdata_fact_check/count_rawdata.py --self-test
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

FILES = {
    "APDRawData.zip": "https://www.data.bsee.gov/Well/Files/APDRawData.zip",
    "IncInvRawData.zip": "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
}
APD_MEMBER = "mv_apd_main_all.txt"
INV_MEMBER = "mv_acc_investigations.txt"
REQUIRED_FIELDS = {
    APD_MEMBER: {
        "SN_APD",
        "API_WELL_NUMBER",
        "PERMIT_TYPE",
        "REGION_CODE",
        "REQ_SPUD_DATE",
        "RIG_TYPE_CODE",
        "WATER_DEPTH",
    },
    INV_MEMBER: {"DATE_OCCURRED", "PANEL_DISTRICT", "STATUS"},
}

# RIG_TYPE_CODE value -> label; every other value is grouped as "Other"
MAJOR = {
    "JACKUP": "Jack-up",
    "DRILLSHIP": "Drillship",
    "SEMISUBMERSIBLE": "Semisubmersible",
    "DP SEMISUBMERSIBLE": "DP semisubmersible",
    "PLATFORM": "Platform rig",
    "SUBMERSIBLE": "Submersible",
}
LABELS = list(MAJOR.values()) + ["Other"]
DATE = re.compile(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})")
# A quoted field (RFC 4180, section 2, rules 5-7): it starts a field, doubles any
# inner quote and ends a field. Embedded commas and line breaks are allowed.
QUOTED_FIELD = re.compile(r'(?:^|(?<=[,\r\n]))"(?:[^"]|"")*"(?=[,\r\n]|\Z)')


def mdy(text):
    """Return (year, month, day) from an m/d/yyyy string, or None."""
    m = DATE.match(text or "")
    if not m:
        return None
    month, day, year = map(int, m.groups())
    try:
        date(year, month, day)
    except ValueError:
        return None
    return year, month, day


def fetch(data_dir: Path) -> dict:
    """Download any file not yet in data_dir; return name -> (path, sha256, retrieved)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, url in FILES.items():
        path = data_dir / name
        retrieved = "already in data dir"
        if not path.exists():
            with urllib.request.urlopen(
                url, timeout=300
            ) as resp:  # nosec B310 (fixed https URL)
                path.write_bytes(resp.read())
            retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        out[name] = {
            "path": path.as_posix(),
            "sha256": digest,
            "retrieved_utc": retrieved,
        }
    return out


def read_member(zip_path: Path, member: str) -> list[dict]:
    """Read a CSV from a BSEE ZIP archive by its unique, printable basename.

    Only the two counting inputs have required columns. Other callers, such
    as r15, inspect additional members with their own column rules.
    """
    if not isinstance(zip_path, Path) or not isinstance(member, str):
        raise TypeError("zip_path must be a Path and member must be text")
    if not member.strip() or not member.isprintable():
        raise ValueError("member must be a nonblank printable filename")
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == member]
        if len(names) != 1:
            raise SystemExit(f"{member} not found once in {zip_path.name}: {names}")
        raw = zf.read(names[0]).decode("utf-8-sig", errors="replace")
    # The csv module reads a quote inside an unquoted field as text, even with
    # strict=True, so `Pending"` would not count as Pending. RFC 4180 (section 2,
    # rule 5) allows quotes only in quoted fields: reject any other quote.
    if '"' in QUOTED_FIELD.sub("", raw):
        raise SystemExit(f"{member}: malformed CSV: quote in an unquoted field")
    # strict=True raises csv.Error on bad quoting, e.g. an unterminated field.
    reader = csv.DictReader(io.StringIO(raw, newline=""), strict=True)
    try:
        fields = reader.fieldnames or []
        if any(fields.count(key) != 1 for key in REQUIRED_FIELDS.get(member, ())):
            raise SystemExit(f"{member}: missing or duplicate required column")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise SystemExit(
                    f"{member}: wrong field count on line {reader.line_num}"
                )
            rows.append(row)
    except csv.Error as exc:
        raise SystemExit(f"{member}: malformed CSV: {exc}") from exc
    return rows


def is_gulf_new_well(row: dict) -> bool:
    return (
        row["PERMIT_TYPE"].strip() == "New Well" and row["REGION_CODE"].strip() == "G"
    )


def first_new_well_permits(apd_rows: list[dict]) -> list[dict]:
    """One permit per well: the lowest SN_APD among its Gulf of Mexico New Well permits."""
    best = {}
    for r in apd_rows:
        if not is_gulf_new_well(r):
            continue
        api = r["API_WELL_NUMBER"].strip()
        if not api:
            continue
        sn = int(r["SN_APD"])
        if api not in best or sn < int(best[api]["SN_APD"]):
            best[api] = r
    return list(best.values())


def rig_label(code: str) -> str:
    return MAJOR.get((code or "").strip().upper(), "Other")


def count_permits(permits: list[dict], first_year: int, last_year: int) -> dict:
    """Permits per requested spud year and rig type, with water depth by rig type."""
    years = range(first_year, last_year + 1)
    table = {y: collections.Counter() for y in years}
    depth = collections.defaultdict(list)
    other_codes = collections.Counter()
    no_spud_date = 0
    nonfinite_water_depth = 0
    for r in permits:
        d = mdy(r["REQ_SPUD_DATE"])
        if not d:
            no_spud_date += 1
            continue
        if d[0] not in table:
            continue
        label = rig_label(r["RIG_TYPE_CODE"])
        table[d[0]][label] += 1
        if label == "Other":
            other_codes[r["RIG_TYPE_CODE"].strip().upper() or "(blank)"] += 1
        if r["WATER_DEPTH"].strip():
            feet = float(r["WATER_DEPTH"])
            if math.isfinite(feet):
                depth[label].append(feet)
            else:
                nonfinite_water_depth += 1
    rows = [
        {"year": y, "total": sum(table[y].values()), **{k: table[y][k] for k in LABELS}}
        for y in years
    ]
    totals = {k: sum(row[k] for row in rows) for k in LABELS}
    water = {
        k: {
            "n": len(v),
            "median_ft": statistics.median(v),
            "min_ft": min(v),
            "max_ft": max(v),
        }
        for k, v in depth.items()
    }
    return {
        "years": [first_year, last_year],
        "by_year": rows,
        "totals": totals,
        "all": sum(totals.values()),
        "water_depth": water,
        "nonfinite_water_depth": nonfinite_water_depth,
        "other_grouped": dict(other_codes),
        "no_spud_date": no_spud_date,
    }


def count_investigations(inv_rows: list[dict]) -> dict:
    dates = sorted(d for d in (mdy(r["DATE_OCCURRED"]) for r in inv_rows) if d)
    kind_status = collections.Counter(
        f'{r["PANEL_DISTRICT"].strip()} {r["STATUS"].strip()}' for r in inv_rows
    )
    pending = [
        (r["PANEL_DISTRICT"].strip(), mdy(r["DATE_OCCURRED"]))
        for r in inv_rows
        if r["STATUS"].strip() == "Pending"
    ]
    return {
        "records": len(inv_rows),
        "fields": list(inv_rows[0].keys()) if inv_rows else [],
        "first_incident": dates[0] if dates else None,
        "last_incident": dates[-1] if dates else None,
        "by_kind_and_status": dict(sorted(kind_status.items())),
        "pending_panel_incidents": sorted(
            d for kind, d in pending if kind == "PANEL" and d
        ),
        "pending_district_by_year": dict(
            sorted(
                collections.Counter(
                    d[0] for kind, d in pending if kind == "DISTRICT" and d
                ).items()
            )
        ),
        "pending_without_date": sum(1 for _, d in pending if not d),
    }


def write_csv(out_dir: Path, result: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = result["permits"]["by_year"]
    with open(
        out_dir / "new-well-permits-by-rig-type.csv",
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with open(out_dir / "counts.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=1)
        f.write("\n")


def check(ok: bool, what: str) -> None:
    """Fail the self-test; unlike assert, this also runs under python -O."""
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    """Hand-worked synthetic case; no files or network needed."""

    def apd(sn, api, ptype, region, spud, rig, wd):
        return {
            "SN_APD": str(sn),
            "API_WELL_NUMBER": api,
            "PERMIT_TYPE": ptype,
            "REGION_CODE": region,
            "REQ_SPUD_DATE": spud,
            "RIG_TYPE_CODE": rig,
            "WATER_DEPTH": wd,
        }

    rows = [
        apd(5, "A", "New Well", "G", "3/1/2005", "JACKUP", "100"),
        apd(
            2, "A", "New Well", "G", "1/1/2005", "JACKUP", "90"
        ),  # lower SN_APD wins for A
        apd(3, "B", "New Well", "G", "6/1/2005", "DRILLSHIP", "5000"),
        apd(
            4, "C", "Revised New Well", "G", "6/1/2005", "JACKUP", "80"
        ),  # not a New Well
        apd(6, "D", "New Well", "P", "6/1/2005", "JACKUP", "80"),  # Pacific region
        apd(7, "E", "New Well", "G", "2/2/2006", "Barge Rig", "12"),  # grouped as Other
        apd(
            8, "F", "New Well", "G", "", "JACKUP", "50"
        ),  # no requested spud date: left out
    ]
    p = count_permits(first_new_well_permits(rows), 2005, 2006)
    # Hand count: 2005 holds A (jack-up, 90 ft) and B (drillship); 2006 holds E (Other).
    y2005, y2006 = p["by_year"]
    check(y2005["total"] == 2 and y2005["Jack-up"] == 1, "2005 total and jack-up")
    check(y2005["Drillship"] == 1 and y2006["Other"] == 1, "2005 drillship, 2006 other")
    jackup_depth = p["water_depth"]["Jack-up"]["median_ft"]
    check(jackup_depth == 90.0, "lowest SN_APD chosen (90 ft, not 100 ft)")
    check(p["other_grouped"] == {"BARGE RIG": 1}, "Other grouping")
    check(p["all"] == 3, "permit total")
    check(p["no_spud_date"] == 1, "well F left out for no spud date")
    inv = count_investigations(
        [
            {
                "DATE_OCCURRED": "7/26/2020",
                "PANEL_DISTRICT": "PANEL",
                "STATUS": "Pending",
            },
            {
                "DATE_OCCURRED": "1/4/1995",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Complete",
            },
            {
                "DATE_OCCURRED": "3/9/2024",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Pending",
            },
            {
                "DATE_OCCURRED": "",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Pending",
            },  # no incident date: counted apart, not dropped silently
        ]
    )
    check(inv["records"] == 4, "investigation records")
    check(inv["first_incident"] == (1995, 1, 4), "first incident date")
    check(inv["pending_panel_incidents"] == [(2020, 7, 26)], "pending panel dates")
    check(inv["pending_district_by_year"] == {2024: 1}, "pending district by year")
    check(inv["pending_without_date"] == 1, "pending without a date")
    print("self-test passed")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--data-dir",
        type=Path,
        default=Path("bsee-raw"),
        help="folder for the two zip files; missing files are downloaded",
    )
    ap.add_argument("--out", type=Path, help="folder for the CSV and JSON outputs")
    ap.add_argument("--first-year", type=int, default=2005)
    ap.add_argument("--last-year", type=int, default=datetime.now(timezone.utc).year)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.first_year > a.last_year:
        ap.error("--first-year must not exceed --last-year")
    sys.stdout.reconfigure(encoding="utf-8")
    if a.self_test:
        self_test()
        return 0
    files = fetch(a.data_dir)
    apd_rows = read_member(Path(files["APDRawData.zip"]["path"]), APD_MEMBER)
    permits = count_permits(first_new_well_permits(apd_rows), a.first_year, a.last_year)
    permits["no_api_well_number"] = sum(
        1 for r in apd_rows if is_gulf_new_well(r) and not r["API_WELL_NUMBER"].strip()
    )
    result = {
        "files": files,
        "permits": permits,
        "investigations": count_investigations(
            read_member(Path(files["IncInvRawData.zip"]["path"]), INV_MEMBER)
        ),
    }
    if a.out:
        write_csv(a.out, result)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
