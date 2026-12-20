"""Refuse command-line options that a command accepts but does not use (#2506).

A filter, date or output option that changes nothing gave a result that looked
filtered or written. A command lists the options it does not use; supplying
one stops with a message that names it.
"""

from __future__ import annotations

from typing import Any


def refuse_unused_options(
    ctx: Any, names: tuple[str, ...] | list[str], reason: str
) -> None:
    """Raise ``BadParameter`` for the first of *names* given on the command line.

    *ctx* is the Click or Typer context; an option left at its default passes.
    """
    import typer

    for name in names:
        source = ctx.get_parameter_source(name)
        if source is None or source.name in ("DEFAULT", "DEFAULT_MAP"):
            continue
        param = next((p for p in ctx.command.params if p.name == name), None)
        flag = param.opts[0] if param is not None and param.opts else name
        raise typer.BadParameter(f"{flag} is not used: {reason}", ctx=ctx, param=param)
