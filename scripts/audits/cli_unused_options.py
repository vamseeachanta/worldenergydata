#!/usr/bin/env python3
"""Offline, opt-in audit: command-line options that a command never reads (#2506).

Builds every Typer command of ``worldenergydata`` and, for each option or
argument, checks whether the command function reads the parameter (its name as
a load in the function body). An option the body never reads changes nothing.
A second pass invokes each command with ``--zz-misspelled-option`` and records
whether Click refuses it (exit code 2). Prints CSV to stdout.
"""

from __future__ import annotations

import ast
import csv
import inspect
import sys
import textwrap

import click
import typer
from click.testing import CliRunner


def commands(group, path=()):
    """Every leaf command, loading lazy groups through Click's own interface."""
    ctx = (
        group.context_class(group)
        if hasattr(group, "context_class")
        else click.Context(group)
    )
    for name in sorted(group.list_commands(ctx)):
        try:
            cmd = group.get_command(ctx, name)
            if hasattr(cmd, "_load"):  # LazyFamilyProxy: load the real family
                cmd = cmd._load()
        except Exception as exc:  # noqa: BLE001 - an unloadable module is a finding
            yield path + (name,), exc
            continue
        if hasattr(cmd, "list_commands"):  # a group, from Click or Typer's own copy
            yield from commands(cmd, path + (name,))
        elif cmd is not None:
            yield path + (name,), cmd


def unread(fn, names):
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return None
    body = tree.body[0]
    loads = {
        n.id
        for n in ast.walk(body)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }
    return [n for n in names if n not in loads]


def main():
    from worldenergydata.cli.main import app

    root = app if hasattr(app, "list_commands") else typer.main.get_command(app)
    runner = CliRunner()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("command", "input", "change", "effect", "status"))
    for path, cmd in commands(root):
        label = " ".join(path)
        if isinstance(cmd, Exception):
            out.writerow(
                (label, "", "load", f"not loaded ({type(cmd).__name__})", "not run")
            )
            continue
        fn = getattr(cmd.callback, "__wrapped__", cmd.callback)
        names = [p.name for p in cmd.params if p.name not in ("help",)]
        missing = unread(fn, names)
        for name in names:
            if missing is None:
                effect = "source not read"
            elif name in missing:
                effect = "never read by the command"
            else:
                effect = "read"
            out.writerow(
                (
                    label,
                    name,
                    "inspected",
                    effect,
                    "open" if effect != "read" else "used",
                )
            )
        result = runner.invoke(root, [*path, "--zz-misspelled-option", "1"])
        effect = (
            "refused (exit 2)"
            if result.exit_code == 2
            else f"accepted (exit {result.exit_code})"
        )
        out.writerow(
            (
                label,
                "--zz-misspelled-option",
                "added",
                effect,
                "refused" if result.exit_code == 2 else "open",
            )
        )


if __name__ == "__main__":
    main()
