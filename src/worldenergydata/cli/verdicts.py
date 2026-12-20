"""Closing lines for CLI commands that must not report success on missing results (PRO-123)."""

from __future__ import annotations

from typing import Iterable


def completion_line(action: str, requested: Iterable[str], done: Iterable[str]) -> str:
    """Return a closing line that counts requested items left pending.

    ``action`` names the work (e.g. "Data collection"). The green success line
    appears only when every requested item is done; otherwise the line states
    how many of the requested items are pending and names them.
    """
    requested = list(requested)
    done = set(done)
    pending = [item for item in requested if item not in done]
    if not requested:
        return f"\n[yellow]{action} not performed: nothing was requested[/yellow]"
    if pending:
        return (
            f"\n[yellow]{action} incomplete: {len(pending)} of {len(requested)} "
            f"not completed ({', '.join(pending)})[/yellow]"
        )
    return f"\n[green]{action} completed successfully[/green]"
