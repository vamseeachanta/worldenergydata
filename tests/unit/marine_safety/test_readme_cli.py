"""Every ``marine-safety`` example in the module README parses against the Click CLI.

The README of ``worldenergydata.marine_safety`` documented options the CLI does not
have (``--start-year`` on the importers, ``export excel``, ``db seed --sample-size``),
found by the README check of #2445. These tests parse each example with Click's own
argument parser, without running the command, so a renamed or removed command or
option fails here. A path that does not exist on the test host is accepted: the
examples name files the reader downloads.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import click
import pytest

import worldenergydata.marine_safety as marine_safety
from worldenergydata.marine_safety.cli import cli

README = Path(marine_safety.__file__).with_name("README.md")
PROGRAM = "marine-safety"


def readme_examples(text: str) -> list[str]:
    """Return each ``marine-safety`` command line inside a fenced bash block."""
    lines: list[str] = []
    for block in re.findall(r"```bash\n(.*?)```", text, re.S):
        for line in block.splitlines():
            line = line.strip()
            if line == PROGRAM or line.startswith(PROGRAM + " "):
                lines.append(line)
    return lines


def parse_example(line: str) -> None:
    """Resolve the command path and parse its options; raise ``click.UsageError``."""
    args = shlex.split(line, comments=True)[1:]
    command: click.Command = cli
    path = [PROGRAM]
    while isinstance(command, click.Group) and args and not args[0].startswith("-"):
        sub = command.get_command(click.Context(command), args[0])
        if sub is None:
            raise click.UsageError(f"no command {' '.join(path)} {args[0]}")
        path.append(args.pop(0))
        command = sub
    try:
        command.make_context(" ".join(path), args)
    except click.exceptions.Exit:
        pass
    except click.BadParameter as error:
        if "does not exist" not in error.format_message():
            raise


EXAMPLES = readme_examples(README.read_text(encoding="utf-8"))


def test_readme_has_examples() -> None:
    assert len(EXAMPLES) >= 20


@pytest.mark.parametrize("line", EXAMPLES)
def test_readme_example_parses(line: str) -> None:
    parse_example(line)


@pytest.mark.parametrize(
    "line",
    [
        "marine-safety import ntsb --start-year 2018 data.csv",
        "marine-safety export excel --output report.xlsx",
        "marine-safety db seed --sample-size 500",
        "marine-safety import nothing",
    ],
)
def test_parser_refuses_wrong_examples(line: str) -> None:
    """The check fails on the kinds of error the old README held."""
    with pytest.raises(click.UsageError):
        parse_example(line)
