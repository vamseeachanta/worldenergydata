#!/usr/bin/env python3
"""Expand reviewed batches or render an HSE inventory in a repository checkout.

    python scripts/reusable/data_batches.py inventory --dry
    python scripts/reusable/data_batches.py build observations.yml --dry
    python scripts/reusable/data_batches.py build riser_components.yml --dry

A build file contains reviewed: true, a unique batch slug and ONE of:

* observations: a list of {source, configurations} mappings. Put source_url,
  source_document, retrieved_on and confidence in source. Each configuration
  has equipment_class and a readings list. Each reading supplies observation_id,
  parameter, value, unit, range, status, source_locator and notes. Also supply
  top-level revision: {id, date, note}. Use the literal status as a gap value.
* riser_components: a list of {common, variants} mappings using the CSV's
  uppercase columns. Put COMPONENT_TYPE and DATA_SOURCE in common or in
  each variant. Each variant needs its own COMPONENT_ID and the combined
  row needs NOTES. Omit unknown cells. Optional family scale, e.g.
  WEIGHT_AIR_KIPS: {by: LENGTH_FT, factor: "0.30"}, multiplies an explicit
  cell by the reviewed decimal factor, without rounding or chaining.

Use a new batch name for each addition. Existing IDs must match exactly.
Inventory uses the recorded decisions directly and dates the summary by the
latest check or pull. Review the diff before writing.

Accepted input: every cell is printable text without surrounding spaces and
is not a pandas or YAML missing-value marker (MISSING). The YAML loader keeps
numbers and dates as text. The expander converts CASING_SHEAR_RAM booleans
to "True" or "False". Other boolean cells and nulls are refused. A ft_in
value is "F ft I in" with I below 12 and a positive total.
A write refuses stale outputs and needs hard-link support. It moves each
existing target aside before linking the new file in. If any target changed
since the build read it, or appears during publication, the write restores
every target, keeps the intervening edit and exits with an error.
"""

from __future__ import annotations

import argparse
import ast
import csv
import difflib
import io
import json
import os
import re
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import yaml

FLEET = Path("packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet")
CURATED = FLEET / "_data/curated"
CHECKS = Path("tests/unit/vessel_fleet/loaders")
INVENTORY = Path("data/modules/hse/source_inventory.yml")
OBS = """observation_id equipment_class parameter value unit range status source_url
source_document source_locator retrieved_on confidence notes""".split()
RISER = """COMPONENT_ID COMPONENT_TYPE MANUFACTURER MODEL OD_IN ID_IN WALL_THICKNESS_IN
LENGTH_FT WEIGHT_AIR_KIPS WEIGHT_WATER_KIPS GRADE CONNECTION_TYPE BUOYANCY_COVERAGE_PCT
BUOYANCY_OD_IN PRESSURE_RATING_PSI BOP_TYPE BORE_SIZE_IN HEIGHT_FT ANNULAR_COUNT
SHEAR_RAM_COUNT PIPE_RAM_COUNT CASING_SHEAR_RAM MAX_ANGLE_DEG STIFFNESS_FT_KIP_PER_DEG
POSITION STROKE_FT OUTER_BARREL_LENGTH_FT INNER_BARREL_LENGTH_FT CONNECTOR_TYPE
DATA_SOURCE NOTES""".split()
# Default pandas 2.3 missing-value markers (read_csv na_values,
# https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.read_csv.html)
# and YAML 1.1 null and NaN spellings, which ReviewedLoader keeps as text.
MISSING = frozenset(
    {"#N/A N/A", *"#N/A #NA -1.#IND -1.#QNAN -NaN -nan 1.#IND 1.#QNAN <NA>".split()}
    | set("N/A NA NULL NaN None n/a nan null ~ Null .nan .NaN .NAN".split())
)
NUMERIC = {
    k
    for k in RISER
    if k.endswith(("_IN", "_FT", "_KIPS", "_PCT", "_PSI", "_COUNT", "_DEG"))
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


class ReviewedLoader(yaml.SafeLoader):
    """Reject duplicate keys and retain lexical IDs, dates and decimal places."""

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep=deep)
        require(len(result) == len(node.value), f"duplicate key at {node.start_mark}")
        require(all(isinstance(k, str) for k in result), "expected text keys")
        return result


for tag in ("float", "int", "timestamp"):
    ReviewedLoader.add_constructor(
        "tag:yaml.org,2002:" + tag, ReviewedLoader.construct_scalar
    )


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), f"expected mapping with {sorted(required)}")
    missing = set(required) - obj.keys()
    unknown = obj.keys() - set(required) - set(optional)
    require(not missing, f"missing fields {sorted(missing)}")
    require(not unknown, f"unexpected fields {sorted(unknown)}")


def items(obj, key):
    values = obj[key]
    require(isinstance(values, list) and values, f"expected nonempty list for {key}")
    for entry in values:
        require(isinstance(entry, dict), f"expected mapping in {key}")
        yield entry


def cell(value, name):
    """Return nonblank printable text; refuse other types and missing markers."""
    require(
        isinstance(value, str)
        and value.strip() == value
        and value
        and value.isprintable(),
        f"invalid or blank {name}",
    )
    require(value not in MISSING, f"missing value {value!r} in {name}")
    return value


def url(value):
    parts = urlsplit(cell(value, "URL"))
    require(
        parts.scheme == "https"
        and parts.hostname
        and not parts.username
        and not re.search(r"[\s|<>]", value),
        f"invalid HTTPS URL {value}",
    )


def iso(value):
    require(
        date.fromisoformat(cell(value, "date")).isoformat() == value,
        f"bad date {value}",
    )
    return value


def decimal(value, field):
    require(
        re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", cell(value, field)),
        f"bad decimal {field}",
    )
    return Decimal(value)


def observations(data):
    for group in items(data, "observations"):
        fields(group, ["source", "configurations"])
        source = group["source"]
        fields(source, ["source_url", "source_document", "retrieved_on", "confidence"])
        for config in items(group, "configurations"):
            fields(config, ["equipment_class", "readings"])
            common = dict(source, equipment_class=config["equipment_class"])
            for reading in items(config, "readings"):
                fields(reading, set(OBS) - common.keys())
                row = common | reading
                yield {key: row[key] for key in OBS}


def check_observation(row):
    fields(row, OBS)
    for key in OBS:
        cell(row[key], key)
    url(row["source_url"])
    iso(row["retrieved_on"])
    status, value = row["status"], row["value"]
    require(row["range"] == "NOT_REPORTED", "unexpected observation range")
    if status == "REPORTED":
        require(
            row["confidence"] in ("A", "B"),
            "bad reported confidence",
        )
        if row["confidence"] == "B":
            require(
                urlsplit(row["source_url"]).netloc == "www.bsee.gov", "bad B source"
            )
        if row["unit"] == "ft_in":
            parts = re.fullmatch(r"([0-9]+) ft ([0-9]+) in", value)
            require(parts, "invalid ft_in transcription")
            feet, inches = (int(part) for part in parts.groups())
            require(inches < 12, "ft_in inches must be below 12")
            require(12 * feet + inches > 0, "expected a positive reported value")
        else:
            require(decimal(value, "value") > 0, "expected a positive reported value")
    else:
        require(
            status in ("NOT_FOUND", "NOT_TRANSCRIBED")
            and value == status
            and row["confidence"] == "NOT_EVALUATED",
            "inconsistent evidence gap",
        )


def components(data):
    for family in items(data, "riser_components"):
        fields(family, ["common", "variants"], ["scale"])
        common, rules = family["common"], family.get("scale", {})
        fields(common, [], RISER[1:])
        fields(rules, [], NUMERIC)
        for variant in items(family, "variants"):
            fields(variant, ["COMPONENT_ID"], set(RISER) - common.keys() - rules.keys())
            row = common | variant
            require(not rules.keys() & row.keys(), "scaled column also supplied")
            for target, rule in rules.items():
                fields(rule, ["by", "factor"])
                by = cell(rule["by"], "by")
                require(
                    by in NUMERIC and by in row and by not in rules,
                    f"invalid scale input {by}",
                )
                with localcontext() as ctx:
                    factor = decimal(rule["factor"], "factor")
                    source = decimal(row[by], by)
                    ctx.prec = len(rule["factor"]) + len(row[by])
                    result = format(source * factor, "f")
                if "." in result:
                    result = result.rstrip("0")
                    if result.endswith("."):
                        result += "0"
                row[target] = result
            if isinstance(row.get("CASING_SHEAR_RAM"), bool):
                row["CASING_SHEAR_RAM"] = str(row["CASING_SHEAR_RAM"])
            for key, value in row.items():
                cell(value, key)
            yield {k: row.get(k, "") for k in RISER}


def check_component(row):
    fields(row, RISER)
    for key in RISER:
        # An empty string is an omitted optional cell; anything else is checked.
        if not (isinstance(row[key], str) and row[key] == ""):
            cell(row[key], key)
    for key in ["COMPONENT_ID", "COMPONENT_TYPE", "DATA_SOURCE", "NOTES"]:
        cell(row[key], key)
    require(
        re.fullmatch(r"[a-z][a-z0-9_]*", row["COMPONENT_TYPE"]), "bad component type"
    )
    for key in ("DATA_SOURCE", "NOTES"):
        require(
            row[key].lower() not in {"null", "na", "nan", "n/a", "none"},
            f"missing {key}",
        )
    for key in sorted(NUMERIC):
        if row[key]:
            value = decimal(row[key], key)
            require(key == "WEIGHT_WATER_KIPS" or value >= 0, f"negative {key}")
            if key.endswith("_COUNT"):
                require(row[key].isdigit(), f"non-integer {key}")
    require(
        row["CASING_SHEAR_RAM"] in ("", "True", "False"), "invalid CASING_SHEAR_RAM"
    )


def register_types(text, rows):
    """Edit only the loader's literal type tuple. Never import a target checkout."""
    matches = list(re.finditer(r"^VALID_COMPONENT_TYPES = \(\n([^)]*)^\)", text, re.M))
    require(len(matches) == 1, "missing or ambiguous VALID_COMPONENT_TYPES")
    block = matches[0]
    types = ast.literal_eval(block.group().split("=", 1)[1].strip())
    require(
        isinstance(types, tuple) and block[1].rstrip().endswith(","),
        "invalid type tuple",
    )
    missing = sorted({r["COMPONENT_TYPE"] for r in rows} - set(types))
    additions = "".join(f'    "{name}",\n' for name in missing)
    updated = text[: block.end(1)] + additions + text[block.end(1) :]
    ast.parse(updated)
    return updated


def replace_once(pattern, replacement, text):
    updated, count = re.subn(pattern, lambda _: replacement, text, flags=re.M)
    require(count == 1, f"expected one Markdown match for {pattern}")
    return updated


def observation_doc(text, rows, revision):
    fields(revision, ["id", "date", "note"])
    for key, value in revision.items():
        require("|" not in cell(value, key), f"invalid revision {key}")
    iso(revision["date"])
    counts = Counter(r["status"] for r in rows)
    observation_label = "observation" if counts["REPORTED"] == 1 else "observations"
    gap_label = "gap" if counts["NOT_FOUND"] == 1 else "gaps"
    entry_label = "entry" if counts["NOT_TRANSCRIBED"] == 1 else "entries"
    summary = (
        f"{counts['REPORTED']} public-source {observation_label}, "
        f"{counts['NOT_TRANSCRIBED']} untranscribed research {entry_label} and "
        f"{counts['NOT_FOUND']} explicit {gap_label}."
    )
    text = replace_once(
        r"(?<=observations\.csv` records )[\w ,\n-]+explicit gaps?\.", summary, text
    )
    header = "## Revision history\n"
    end = "\n## Dataset contract"
    require(
        text.count(header) == text.count(end) == 1,
        "missing revision history boundaries",
    )
    start, history = text.split(header)
    require(
        end in history and "| Revision | Date | Change and reason |" in history,
        "invalid revision history",
    )
    history, rest = history.split(end)
    entry = "| {id} | {date} | {note} |".format(**revision)
    existing = [
        line
        for line in history.splitlines()
        if line.startswith(f"| {revision['id']} |")
    ]
    require(not existing or existing == [entry], "conflicting revision")
    if not existing:
        history = history.rstrip() + "\n" + entry + "\n"
    return start + header + history + end + rest


def regression_test(filename, rows, riser):
    """Freeze the reviewed rows independently of the catalog being tested."""
    imports = extra = ""
    if riser:
        imports = """
from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    VALID_COMPONENT_TYPES,
    DrillingRiserLoader,
)
"""
        extra = """
    loader = DrillingRiserLoader(DATA.parent)
    kind = expected["COMPONENT_TYPE"]
    assert kind in VALID_COMPONENT_TYPES
    assert loader.get_by_id(identifier)["COMPONENT_ID"] == identifier
    assert identifier in loader.get_by_type(kind)["COMPONENT_ID"].tolist()
"""
    # JSON string escaping keeps source notes inert in the generated Python.
    literals = ["["]
    for row in rows:
        literals.append("    {")
        for key, value in row.items():
            literals.append(
                f'        "{key}": {json.dumps(value, ensure_ascii=False)},'
            )
        literals.append("    },")
    literals.append("]")
    expected = "\n".join(literals)
    identity = "COMPONENT_ID" if riser else "observation_id"
    return (
        f'''"""Reviewed {filename} batch. Generated by data_batches."""

import csv
from pathlib import Path

import pytest
{imports}
DATA = (
    Path(__file__).resolve().parents[4]
    / "{FLEET.as_posix()}"
    / "_data/curated/{filename}"
)
ID = "{identity}"
EXPECTED = {expected}


@pytest.mark.parametrize("expected", EXPECTED, ids=lambda row: row[ID])
def test_reviewed_record(expected):
    identifier = expected[ID]
    with DATA.open(encoding="utf-8-sig", newline="") as stream:
        matches = [r for r in csv.DictReader(stream) if r[ID] == identifier]
    assert matches == [expected]
'''
        + extra
    )


def read(path):
    return path.read_bytes().decode("utf-8")


def build(root, data):
    riser = "riser_components" in data
    fields(
        data,
        ["reviewed", "batch"]
        + (["riser_components"] if riser else ["observations", "revision"]),
    )
    require(data["reviewed"] is True, "build requires reviewed: true")
    slug = cell(data["batch"], "batch")
    require(
        re.fullmatch("[a-z0-9_]+", slug),
        "use lowercase letters, digits or underscores in batch",
    )
    if riser:
        path, keys = root / CURATED / "drilling_riser_components.csv", RISER
        batch, validate = list(components(data)), check_component
    else:
        path, keys = root / CURATED / "subsea_equipment_observations.csv", OBS
        batch, validate = list(observations(data)), check_observation
    original = read(path)
    reader = csv.DictReader(
        io.StringIO(original.removeprefix("\ufeff"), newline=""), strict=True
    )
    require(reader.fieldnames == keys, f"unexpected CSV header in {path.name}")
    catalog, seen = {}, set()
    additions = io.StringIO(newline="")
    eol = "\r\n" if "\r\n" in original else "\n"
    writer = csv.DictWriter(additions, fieldnames=keys, lineterminator=eol)
    for row in reader:
        require(
            None not in row and None not in row.values(),
            f"bad CSV width at {reader.line_num}",
        )
        validate(row)
        identifier = row[keys[0]]
        require(identifier not in catalog, f"duplicate catalog ID {identifier}")
        catalog[identifier] = row
    for row in batch:
        validate(row)
        identifier = row[keys[0]]
        require(identifier not in seen, f"duplicate batch ID {identifier}")
        seen.add(identifier)
        if identifier in catalog:
            require(row == catalog[identifier], f"conflicting existing ID {identifier}")
        else:
            catalog[identifier] = row
            writer.writerow(row)

    test = root / CHECKS / f"test_data_batch_{slug}.py"
    checks = regression_test(path.name, batch, riser)
    base = current(test)
    require(base in (None, checks), f"existing test differs: {test.name}")
    outputs = {test: (base, checks)}
    if additions.tell():
        outputs[path] = (
            original,
            original + ("" if original.endswith("\n") else eol) + additions.getvalue(),
        )
    if riser:
        loader = root / FLEET / "loaders/drilling_riser_loader.py"
        base = read(loader)
        outputs[loader] = (base, register_types(base, batch))
    else:
        doc = path.with_suffix(".md")
        base = read(doc)
        outputs[doc] = (
            base,
            observation_doc(base, catalog.values(), data["revision"]),
        )
    return outputs


REQUIRED = """id group authority what url terms format access held refresh
refresh_script last_run decision""".split()
OPTIONAL = """checked latest_report_date held_where held_records held_records_basis
held_records_status held_latest_date held_note""".split()
CATEGORIES = {
    "held": ("yes", "partial", "links_only", "no"),
    "refresh": ("monthly", "manual", "none"),
    "decision": ("owner", "none"),
    "access": ("public_bulk", "public_docs", "blocked", "login", "paid"),
}


def source_row(source):
    fields(source, REQUIRED, OPTIONAL)
    for key, value in source.items():
        cell(value, key)
    name = source["id"]
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), f"invalid source ID {name}")
    for key, allowed in CATEGORIES.items():
        require(source[key] in allowed, f"{name}: invalid {key}")
    url(source["url"])
    if source["access"] in ("login", "paid"):
        require(
            source["decision"] == "owner" and source["refresh"] != "monthly",
            f"{name}: access needs an owner decision",
        )
    count = source.get("held_records", "-")
    latest = source.get("held_latest_date", "-")
    if source["held"] == "no":
        require(
            "held_records" not in source and "held_latest_date" not in source,
            f"{name}: records without holdings",
        )
    if re.fullmatch("[0-9]+", count):
        status = source.get("held_records_status")
        require(
            status in ("unverified", "repeatable_from_repository")
            and len(source.get("held_records_basis", "").split()) >= 6,
            f"{name}: count needs a basis and status",
        )
        if status == "unverified":
            count += " (u)"
    else:
        require(
            count in ("-", "not confirmed")
            and "held_records_basis" not in source
            and "held_records_status" not in source,
            f"{name}: invalid count",
        )
    if latest not in ("-", "not confirmed") and not re.fullmatch("[0-9]{4}", latest):
        iso(latest)
    if (
        "latest_report_date" in source
        and source["latest_report_date"] != "not confirmed"
    ):
        iso(source["latest_report_date"])
    link = f"[`{name}`]({source['url']})"
    cells = [
        link,
        source["authority"],
        source["access"],
        source["held"],
        count,
        latest,
        source["refresh"],
        source["last_run"],
        source["decision"],
    ]
    return "| " + " | ".join(c.replace("|", r"\|") for c in cells) + " |"


def inventory(root, data):
    fields(data, ["schema_version", "checked", "sources"])
    require(data["schema_version"] == "1", "expected inventory schema 1")
    sources = list(items(data, "sources"))
    lines = [source_row(s) for s in sources]
    n = len(lines)
    require(len({s["id"] for s in sources}) == n, "duplicate source ID")
    dates = [iso(data["checked"])]
    for source in sources:
        if "checked" in source:
            dates.append(iso(source["checked"]))
        if source["last_run"] not in ("none", "not confirmed"):
            dates.append(iso(source["last_run"]))
    day = date.fromisoformat(max(dates))
    held = Counter(s["held"] for s in sources)
    refresh = Counter(s["refresh"] for s in sources)
    decisions = sum(s["decision"] == "owner" for s in sources)
    sources_label = "source" if n == 1 else "sources"
    monthly = "has" if refresh["monthly"] == 1 else "have"
    manual = "needs" if refresh["manual"] == 1 else "need"
    decision = "awaits" if decisions == 1 else "await"
    summary = (
        f"On {day.day} {day:%B %Y} the inventory covers {n} {sources_label}. "
        f"We hold {held['yes']} in full and "
        f"{held['partial'] + held['links_only']} in part or as links. "
        f"Of the {n} {sources_label}, {refresh['monthly']} {monthly} monthly refreshes, "
        f"{refresh['manual']} {manual} a manual download and "
        f"{decisions} {decision} an access or terms decision."
    )
    path = root / "docs/hse/source-inventory.md"
    base = read(path)
    text = replace_once(
        r"(?<=^## Summary\n\n)On [^\n]*?access or terms decision\.", summary, base
    )
    header = (
        "## Sources\n\n| Source | Authority | Access | Held | Records held | Latest date held "
        "| Refresh | Last pull | Decision |\n|---|---|---|---|---|---|---|---|---|\n"
    )
    text = replace_once(
        "^" + re.escape(header) + r"(?:^\| [^\n]*\|\n)+(?=\n|\Z)",
        header + "\n".join(lines) + "\n",
        text,
    )
    return {path: (base, text)}


def current(path):
    return read(path) if path.exists() else None


def stale(outputs):
    """Refuse outputs whose target changed after they were built from it."""
    for path, (base, content) in outputs.items():
        now = current(path)
        require(
            now in (base, content),
            f"{path.name} changed since the build read it; build again",
        )


def holds(path, text):
    return path.read_bytes() == text.encode("utf-8")


def publish(root, staged, bases):
    """Link each staged file to its target, or restore every target.

    An existing target is first moved aside, so an independent save made at
    any moment lands either in the displaced copy, which must still match the
    text the build read, or as a new target, which the exclusive link refuses.
    New tests are claimed before existing files change.
    """
    linked, displaced = [], {}
    try:
        for path in sorted(staged, key=lambda p: bases[p] is not None):
            if bases[path] is not None:
                with NamedTemporaryFile(
                    dir=path.parent, prefix=f".{path.name}.", delete=False
                ) as stream:
                    aside = Path(stream.name)
                try:
                    os.replace(path, aside)
                except FileNotFoundError:
                    aside.unlink()
                    raise
                displaced[path] = aside
                require(
                    holds(aside, bases[path]),
                    f"{path.name} changed since the build read it; build again",
                )
            path.hardlink_to(staged[path])
            linked.append(path)
        for path, aside in displaced.items():  # A writer can hold the file open.
            require(
                holds(aside, bases[path]),
                f"{path.name} changed since the build read it; build again",
            )
    except BaseException as error:
        kept = []
        for path in linked:
            if path.exists() and path.samefile(staged[path]):
                path.unlink()
        for path, aside in displaced.items():
            try:
                os.link(aside, path)
            except FileExistsError:
                if not holds(aside, bases[path]):
                    kept.append(aside.name)
                    continue
            aside.unlink()
        if kept:
            raise ValueError(
                f"intervening edits kept; displaced copies saved as {', '.join(kept)}"
            ) from error
        raise
    for path in linked:
        if path in displaced:
            displaced[path].unlink()
        print(f"Updated {path.relative_to(root).as_posix()}")


def write(root, outputs, dry):
    """Publish build or inventory outputs under a resolved checkout directory.

    Map resolved Paths to (original text or None for absence, new text).
    File text must be nonblank UTF-8 without NULs or a lone missing marker.
    A Python bool selects whether to preview the diff instead of writing.
    """
    require(
        isinstance(root, Path) and root.resolve() == root and root.is_dir(),
        "expected a resolved checkout root",
    )
    require(isinstance(dry, bool), "dry must be a boolean")
    require(isinstance(outputs, dict), "expected build outputs")
    changes = {}
    for path, pair in outputs.items():
        require(
            isinstance(path, Path) and root in path.parents and path.resolve() == path,
            f"unsafe output path {path}",
        )
        require(isinstance(pair, tuple) and len(pair) == 2, f"bad output {path}")
        base, content = pair
        for field, text in (("base", base), ("content", content)):
            if field == "base" and text is None:
                continue
            require(
                isinstance(text, str)
                and text.strip() not in MISSING | {""}
                and not re.search(r"[\x00\ud800-\udfff]", text),
                f"bad {field} {path}",
            )
        before = current(path)
        if before != content:
            changes[path] = (before or "", content)
    stale(outputs)
    # Stage every file before replacing any target. A validation or staging
    # failure must leave the catalog, documentation and tests in sync.
    with ExitStack() as cleanup:
        staged = {}
        for path, (before, content) in changes.items():
            name = path.relative_to(root).as_posix()
            if dry:
                sys.stdout.writelines(
                    difflib.unified_diff(
                        before.splitlines(True),
                        content.splitlines(True),
                        fromfile=name,
                        tofile=name,
                    )
                )
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                cleanup.callback(temp.unlink, missing_ok=True)
                stream.write(content.encode("utf-8"))
            if path.exists():
                temp.chmod(path.stat().st_mode & 0o777)
            staged[path] = temp
        # Claim the checkout atomically for the final check and publication.
        if staged:
            lock = root / ".data_batches.lock"
            lock.mkdir()
            cleanup.callback(lock.rmdir)
        stale(outputs)
        publish(root, staged, {path: outputs[path][0] for path in staged})
    if not changes:
        print("No changes")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(required=True)
    for func, description in [
        (build, "Expand reviewed observations or riser components"),
        (inventory, "Refresh the HSE Markdown inventory"),
    ]:
        command = commands.add_parser(
            func.__name__, help=description, description=description
        )
        command.add_argument(
            "input",
            type=Path,
            **({"nargs": "?"} if func is inventory else {}),
            help="YAML input path",
        )
        command.add_argument(
            "--root",
            type=Path,
            default=Path(__file__).resolve().parents[2],
            help="repository checkout to update",
        )
        command.add_argument(
            "--dry", action="store_true", help="print diffs without writing files"
        )
        command.set_defaults(render=func)
    args = parser.parse_args(argv)
    source = args.input or args.root / INVENTORY
    try:
        root = args.root.resolve()
        require(source.is_file(), "missing YAML input file")
        data = yaml.load(read(source), Loader=ReviewedLoader)
        require(isinstance(data, dict), "expected a YAML mapping")
        outputs = args.render(root, data)
        require(source.resolve() not in outputs, "input would be overwritten")
        write(root, outputs, args.dry)
    except (
        ValueError,
        KeyError,
        OSError,
        csv.Error,
        yaml.YAMLError,
        SyntaxError,
        RecursionError,
    ) as exc:
        print(f"{source}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
