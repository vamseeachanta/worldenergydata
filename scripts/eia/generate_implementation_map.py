"""Refresh the curated EIA US map from a single Git tree without importing it.

Review family membership, relations, targets, overlap rows and search signals
in the JSON. Run with --revision REF --write to advance, or --check to replay
the recorded pin. New definitions and unreviewed outside hits require review.
"""

import argparse
import ast
import hashlib
import json
import re
import subprocess
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "packages/worldenergydata-eia_us/src/worldenergydata/eia_us/"
MAP = ROOT / PACKAGE / "docs/implementation-map.json"
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


@cache
def source(revision, path):
    content = git("show", f"{revision}:{path}")
    tree = ast.parse(content, filename=path)
    symbols = {}

    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (*FUNCTION, ast.ClassDef)):
                name = prefix + child.name
                symbols[name] = child
                if isinstance(child, ast.ClassDef):
                    visit(child, name + ".")
            else:
                visit(child, prefix)

    visit(tree)
    return content, symbols


def refresh_row(revision, row):
    content, symbols = source(revision, row["path"])
    node = symbols[row["symbol"]]
    row.update(
        line=node.lineno,
        end_line=node.end_lineno,
        file_sha256=hashlib.sha256(content).hexdigest(),
    )


def enclosing_hits(revision, path, signals):
    """Group matching lines by the innermost enclosing definition."""
    content, symbols = source(revision, path)
    text = content.decode()
    hits = {}
    for pattern in signals:
        for match in re.finditer(pattern, text):
            line = text.count("\n", 0, match.start()) + 1
            enclosing = [
                name
                for name, node in symbols.items()
                if node.lineno <= line <= node.end_lineno
            ]
            name = max(enclosing, key=len, default="<module>")
            hits.setdefault(name, set()).add(line)
    return hits


def package_hits(revision, paths, family):
    """Assign regex hits to the smallest containing method, class or module."""
    roles = {(r["path"], r["symbol"]): r["relation"] for r in family["implementations"]}
    signals = [
        signal["pattern"]
        for signal in family["search_signals"]
        if not re.search(signal["pattern"], "eia_us", re.IGNORECASE)
    ]
    for path in paths:
        _, symbols = source(revision, path)
        for name, lines in enclosing_hits(revision, path, signals).items():
            role = roles.get((path, name), "reference")
            if name != "<module>" and isinstance(symbols[name], ast.ClassDef):
                role = "class"
            yield dict(path=path, symbol=name, lines=sorted(lines), classification=role)


def discover(revision, family, overlaps):
    """Retain explicit review of outside callers and imports across regeneration."""
    pattern = "|".join(signal["pattern"] for signal in family["search_signals"])
    output = git("grep", "-l", "-E", pattern, revision, "--", "*.py")
    previous = {r["path"]: r["classification"] for r in family["search"]["results"]}
    reviewed = {r["path"] for r in overlaps if r["family"] == family["id"]}
    results = []
    for line in output.decode().splitlines():
        path = line.removeprefix(revision + ":")
        if path.startswith(PACKAGE):
            role = "in_package"
        elif path.startswith("tests/"):
            role = "test_consumer"
        elif path in reviewed:
            role = "reviewed_overlap"
        elif previous.get(path) in {"caller", "reference"}:
            role = previous[path]
        else:
            raise ValueError(f"Review {family['id']} search hit: {path}")
        result = {"path": path, "classification": role}
        if role in {"caller", "reference", "reviewed_overlap"}:
            result["symbols"] = sorted(enclosing_hits(revision, path, [pattern]))
        results.append(result)
    return {
        "pattern": pattern,
        "command": "git grep -l -E <pattern> <revision> -- '*.py'",
        "results": results,
    }


def regenerate(inventory, revision):
    inventory["revision"] = revision
    paths = git("ls-tree", "-r", "--name-only", revision, "--", PACKAGE).decode()
    paths = [path for path in paths.splitlines() if path.endswith(".py")]
    expected = {
        (path, name)
        for path in paths
        for name, node in source(revision, path)[1].items()
        if isinstance(node, FUNCTION)
    }
    families = inventory["families"]
    rows = [r for family in families for r in family["implementations"]]
    mapped = {(row["path"], row["symbol"]) for row in rows}
    if expected != mapped or len(mapped) != len(rows):
        raise ValueError(
            f"Review membership or duplicates: {sorted(expected ^ mapped)}"
        )
    for row in rows + inventory["overlaps"]:
        refresh_row(revision, row)
    # All outside implementations are in overlaps. Stable ties use map order.
    ranked = sorted(families, key=lambda family: -len(family["implementations"]))
    for family in families:
        family["counted"] = family in ranked[:3] and bool(family["implementations"])
        search = discover(revision, family, inventory["overlaps"])
        search["package_hits"] = list(package_hits(revision, paths, family))
        family["search"] = search
        print(
            family["id"],
            len(family["implementations"]),
            "methods,",
            len(search["results"]),
            "files,",
            len(search["package_hits"]),
            "package hits",
            "(counted)" if family["counted"] else "(supplemental)",
        )
    return json.dumps(inventory, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", help="Git revision (defaults to the map pin)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="refresh the checked-in map")
    mode.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    current = MAP.read_text(encoding="utf-8")
    inventory = json.loads(current)
    ref = args.revision or inventory["revision"]
    revision = (
        git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .decode()
        .strip()
    )
    generated = regenerate(inventory, revision)
    if args.write:
        MAP.write_text(generated, encoding="utf-8")
    elif generated != current:
        raise SystemExit(
            "Stale EIA US evidence. Review the map and rerun with --write."
        )


if __name__ == "__main__":
    main()
