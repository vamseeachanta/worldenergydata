"""Explicit royalty inputs using the calculation-output citation contract v1.

The citation and its errors are the shared ``worldenergydata.citations`` types
(#361); this module adds the royalty-specific path and evidence checks.

No statutory or lease-specific rate is supplied by this module. A caller owns
the source selection and applicability decision; resolution verifies metadata
and the stated fraction, not the legal interpretation of a source document.
"""

from dataclasses import dataclass
from math import isfinite
from numbers import Real
from pathlib import Path

import yaml

from worldenergydata.citations import (
    Citation,
    CitationResolutionError,
    CitationValidationError,
)


__all__ = ["Citation", "CitationResolutionError", "CitedRoyalty"]


def _resolution_error(citation: Citation, reason: str) -> CitationResolutionError:
    return CitationResolutionError(
        code_id=citation.code_id, wiki_path=citation.wiki_path, reason=reason
    )


def _check_royalty_wiki_path(wiki_path: str) -> None:
    """Rules on top of the shared schema: no "." segment and no sources/ page.

    Royalty evidence must be a reviewed page, not a raw source copy.
    """
    if any(part.casefold() in (".", "sources") for part in wiki_path.split("/")):
        raise CitationValidationError(
            f"wiki_path must identify a nonsource page under wikis/: got {wiki_path!r}"
        )


def _read_evidence(citation: Citation, wiki_root: Path) -> dict:
    """Resolve only within the explicitly supplied root, including symlinks."""
    try:
        root = Path(wiki_root).resolve()
        page = (root / citation.wiki_path).resolve()
        if not page.is_relative_to(root):
            raise ValueError("outside_root")
        if any(part.casefold() == "sources" for part in page.relative_to(root).parts):
            raise ValueError("source_page")
        lines = page.read_text(encoding="utf-8").splitlines()
        if not lines or lines[0] != "---":
            raise ValueError("frontmatter_missing")
        end = lines.index("---", 1)
        frontmatter = "\n".join(lines[1:end])
        node = yaml.compose(frontmatter)
        if not isinstance(node, yaml.MappingNode):
            raise TypeError("frontmatter_not_mapping")
        if any(not isinstance(key, yaml.ScalarNode) for key, _ in node.value):
            raise ValueError("frontmatter_nonscalar_key")
        keys = [key.value for key, _ in node.value]
        if len(keys) != len(set(keys)):
            raise ValueError("frontmatter_duplicate_key")
        metadata = yaml.safe_load(frontmatter)
    except (
        OSError,
        UnicodeError,
        ValueError,
        TypeError,
        RuntimeError,
        yaml.YAMLError,
    ) as exc:
        # Do not leak the resolved filesystem path through the public error.
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise _resolution_error(citation, reason) from None
    for field in (
        "code_id",
        "publisher",
        "revision",
        "source_sibling",
        "source_project",
    ):
        if metadata.get(field) != getattr(citation, field):
            raise _resolution_error(citation, f"frontmatter_mismatch:{field}")
    return metadata


@dataclass(frozen=True)
class CitedRoyalty:
    """Required fraction of gross revenue, bound to caller-selected evidence."""

    rate: float
    citation: Citation

    def __post_init__(self):
        # A dimensionless fraction lies in [0, 1]; these are domain boundaries.
        if (
            isinstance(self.rate, bool)
            or not isinstance(self.rate, Real)
            or not isfinite(self.rate)
            or not 0 <= self.rate <= 1
        ):
            raise ValueError("royalty rate must be a finite fraction in [0, 1]")
        if not isinstance(self.citation, Citation):
            raise TypeError("citation must be a worldenergydata.citations.Citation")
        _check_royalty_wiki_path(self.citation.wiki_path)

    def validate(self, wiki_root: Path) -> None:
        """Fail closed on missing, mismatched or ambiguous rate evidence."""
        metadata = _read_evidence(self.citation, wiki_root)
        value = metadata.get("royalty_rate")
        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
            or not isfinite(value)
            or value != self.rate
        ):
            raise _resolution_error(self.citation, "royalty_rate_mismatch")
