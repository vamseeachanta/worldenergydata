# ABOUTME: Guards for writing a grounded card: a failed run never touches the published file.
# ABOUTME: Shared by the mooring and riser card generators.

"""Write a grounded card only when both of its halves are real.

A card has an engineering result and a list of recorded incidents. If either is
missing the generator stops with an error and leaves the existing file as it is.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RISER_CARD = "reports/hse/riser-fatigue-grounded-card.html"
MOORING_CARD = "reports/hse/mooring-fatigue-grounded-card.html"


def is_published(out: Path) -> bool:
    """True when the destination resolves to either tracked fatigue card."""
    target = out.resolve()
    return any(target == (REPO / card).resolve() for card in (RISER_CARD, MOORING_CARD))


def failure_text(exc: Exception) -> str:
    """The reason for a failed live run, with the solver's own last error line."""
    if isinstance(exc, subprocess.CalledProcessError):
        raw = exc.stderr or exc.stdout or b""
        text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        detail = lines[-1] if lines else "no error text"
        return f"digitalmodel exited with status {exc.returncode}: {detail}"
    return f"{type(exc).__name__}: {exc}"


def write_card(out: Path, html_doc: str) -> None:
    """Replace ``out`` in one step, so an interrupted write leaves the old card."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.")
    partial = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(html_doc)
        partial.chmod(0o644)
        partial.replace(out)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
