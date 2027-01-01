"""Filesystem checks shared by packaged fixtures and scheduler payloads."""

import stat
from pathlib import Path


def is_link(path: Path) -> bool:
    """Check a local Path for a symlink or a Windows directory junction."""
    if not isinstance(path, Path) or "\x00" in str(path):
        raise ValueError("Expected a filesystem path")
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if is_junction is not None:
        return is_junction()
    # Python 3.10 and 3.11 on Windows expose junctions only through lstat.
    if hasattr(stat, "IO_REPARSE_TAG_MOUNT_POINT"):
        try:
            return (
                getattr(path.lstat(), "st_reparse_tag", None)
                == stat.IO_REPARSE_TAG_MOUNT_POINT
            )
        except FileNotFoundError:
            return False
    return False
