"""Opt-in HSE report review using the union of two explicit policy sources.

Issue 420 defines the matching policy; no engineering acceptance is inferred.
Only relative report locations and severity are emitted, never matched text.
"""

import argparse
import os
import re
import stat
import sys
from bisect import bisect_right
from html import unescape
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[2]
# Keep link targets, entities and HTML literal in the emphasis pass.
_MARKDOWN = MarkdownIt("commonmark").disable(
    ["link", "image", "autolink", "entity", "html_inline"]
)

# Leading block quote markers, nested or not, and an odd trailing backslash run.
_QUOTE_MARKERS = re.compile(r"^(?:[ \t]*>[ ]?)+")
_HARD_BREAK = re.compile(r"(?<!\\)((?:\\\\)*)\\$")


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate keys throughout the policy, including merged mappings."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ValueError("duplicate policy key")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def load_rules(path):
    """Read workspace-compatible literal entries and explicit regex extensions."""
    loader = UniqueKeyLoader(path.read_text(encoding="utf-8"))
    try:
        policy = loader.get_single_data()
    finally:
        loader.dispose()
    if not isinstance(policy, dict):
        raise TypeError("policy must be a mapping")
    default = policy.get("default_severity", "block")
    if default not in ("block", "warn"):
        raise ValueError("invalid default severity")
    rules = []
    sections = 0
    metadata = {"version", "updated", "sources", "exclusions", "default_severity"}
    for key, entries in policy.items():
        if key in metadata:
            continue
        sections += 1
        if not isinstance(entries, list):
            raise TypeError("rule section must be a list")
        for entry in entries:
            if not isinstance(entry, dict):
                raise TypeError("rule must be a mapping")
            if entry.keys() - {
                "pattern",
                "severity",
                "case_sensitive",
                "regex",
                "description",
            }:
                raise ValueError("unknown rule field")
            pattern = entry.get("pattern")
            severity = entry.get("severity", default)
            sensitive = entry.get("case_sensitive", False)
            regex = entry.get("regex", False)
            if not isinstance(pattern, str) or not pattern.strip():
                raise ValueError("pattern must be nonempty text")
            if severity not in ("block", "warn"):
                raise ValueError("invalid severity")
            if type(sensitive) is not bool or type(regex) is not bool:
                raise ValueError("matching flags must be Boolean")
            expression = (
                pattern
                if regex
                else r"\s+".join(re.escape(part) for part in pattern.split())
            )
            if sensitive and not regex:
                uppercase = r"\s+".join(
                    re.escape(part) for part in pattern.upper().split()
                )
                expression = f"{expression}|{uppercase}"
            expression = r"(?<!\w)(?:" + expression + r")(?!\w)"
            rules.append(
                (re.compile(expression, 0 if sensitive else re.IGNORECASE), severity)
            )
    if not sections or not rules:
        raise ValueError("policy has no rules")
    return rules


def is_link(metadata):
    """Include Windows reparse points, such as directory junctions."""
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def report_files(directory):
    """Enumerate explicitly so directory-read and entry-stat errors propagate."""
    for path in directory.iterdir():
        metadata = path.lstat()
        if is_link(metadata):
            raise ValueError("linked report input")
        if stat.S_ISDIR(metadata.st_mode):
            yield from report_files(path)
        elif stat.S_ISREG(metadata.st_mode):
            yield path
        else:
            raise ValueError("unsupported report input")


def scan_reports(reports: Path, rules: list[tuple[re.Pattern, str]]) -> int:
    """Scan a directory Path of unlinked UTF-8 files with a nonempty load_rules list.

    At least one file is required. Each rule pairs a compiled text pattern
    with the severity 'block' or 'warn'.
    """
    if not isinstance(reports, Path) or not isinstance(rules, list):
        raise TypeError("expected a report directory Path and a list of rules")
    metadata = reports.lstat()
    if is_link(metadata) or not stat.S_ISDIR(metadata.st_mode):
        raise ValueError("report directory missing or linked")
    files = sorted(report_files(reports))
    if not files:
        raise ValueError("report directory is empty")
    if not rules:
        raise ValueError("no report rules supplied")
    for rule in rules:
        if (
            not isinstance(rule, tuple)
            or len(rule) != 2
            or not isinstance(rule[0], re.Pattern)
            or not isinstance(rule[0].pattern, str)
            or not isinstance(rule[1], str)
            or rule[1] not in ("block", "warn")
        ):
            raise TypeError("expected a compiled text pattern and a valid severity")
    blocked = False
    for path in files:
        text = path.read_text(encoding="utf-8")
        if "\x00" in text:
            raise ValueError("binary report input")
        lines = text.split("\n")
        if path.suffix.lower() in (".html", ".htm"):
            lines = [unescape(line) for line in lines]
        # Keep raw policy matches too, including literal Markdown punctuation.
        variants = [lines]
        if path.suffix.lower() in (".md", ".markdown"):
            # Per physical line, so line numbers survive: drop block quote
            # markers and the backslash of a hard break (CommonMark 5.1, 6.7).
            source = "\n".join(
                _HARD_BREAK.sub(r"\1", _QUOTE_MARKERS.sub("", line))
                for line in text.split("\n")
            )
            plain_lines = source.split("\n")
            # Inline-parse each paragraph, heading or HTML block separately, as
            # the block parser bounds it. Code blocks stay raw, so a blank line
            # inside a fence cannot pair two fences (CommonMark 4.5).
            for block in _MARKDOWN.parse(text):
                if block.type not in ("inline", "html_block") or not block.map:
                    continue
                start, end = block.map
                # read_text normalized all line endings to LF. Use CR as
                # whitespace here so even code spans cannot fold LF to a space.
                tokens = []
                _MARKDOWN.inline.parse(
                    "\r".join(plain_lines[start:end]), _MARKDOWN, {}, tokens
                )
                rendered = "".join(token.content for token in tokens).split("\r")
                if len(rendered) != end - start:
                    raise ValueError("Markdown line map changed")
                plain_lines[start:end] = rendered
            plain = "\n".join(plain_lines)
            if plain != text:
                variants.append(plain.split("\n"))
        findings = {}
        for variant in variants:
            # Entity-encoded newlines retain the original physical source location.
            line_starts = [0]
            for line in variant[:-1]:
                line_starts.append(line_starts[-1] + len(line) + 1)
            text = "\n".join(variant)
            for pattern, severity in rules:
                for match in pattern.finditer(text):
                    number = bisect_right(line_starts, match.start())
                    findings.setdefault(number, set()).add(severity)
        for number, severities in sorted(findings.items()):
            severity = "block" if "block" in severities else "warn"
            print(f"{severity.upper()} {path.relative_to(reports).as_posix()}:{number}")
            blocked |= severity == "block"
    print(
        f"Scanned {len(files)} report files; {'BLOCK' if blocked else 'no blocking matches'}"
    )
    return int(blocked)


def default_workspace_policy():
    """Honor explicit paths even if invalid, so a missing policy stops the scan."""
    name = ".legal-deny-list.yaml"
    if "WORKSPACE_DENYLIST" in os.environ:
        return Path(os.environ["WORKSPACE_DENYLIST"])
    if "FLEET_OPS_ROOT" in os.environ:
        root = os.environ["FLEET_OPS_ROOT"]
        if not root:
            raise ValueError("empty policy root")
        return Path(root) / name
    parent = ROOT.parent / name
    if parent.exists() or parent.is_symlink():
        return parent
    for root in (ROOT.parent, Path.home() / "ws", Path.home()):
        policy = root / "fleet-ops" / name
        if policy.exists() or policy.is_symlink():
            return policy
    raise FileNotFoundError("shared policy not found")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=ROOT / "reports/hse")
    parser.add_argument(
        "--workspace-denylist",
        type=Path,
        help=(
            "Defaults to WORKSPACE_DENYLIST, FLEET_OPS_ROOT, "
            "the parent policy or a fleet-ops checkout."
        ),
    )
    parser.add_argument(
        "--operator-denylist",
        type=Path,
        default=ROOT / "data/modules/bsee/operator-aggregation-denylist.yaml",
    )
    args = parser.parse_args()
    try:
        workspace = args.workspace_denylist
        if workspace is None:
            workspace = default_workspace_policy()
        rules = load_rules(workspace) + load_rules(args.operator_denylist)
        return scan_reports(args.reports, rules)
    except (OSError, UnicodeError, TypeError, ValueError, yaml.YAMLError, re.error):
        # Exception strings can contain restricted patterns or absolute paths.
        print(
            "ERROR: invalid or unreadable policy/report input; review inputs locally",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
