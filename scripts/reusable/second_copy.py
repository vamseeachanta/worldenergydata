"""Second copy of data sets on a backup disk, checked by checksum. It never deletes.

The list of sets is private and stays with the data: a TSV with two columns,
unique name and nonblank source path, one set per line. Each set is copied with rsync at low
priority (nice 19, ionice idle) to DEST_ROOT/<name>, then compared file by file
by checksum (rsync -c dry run). One line per set is appended to the record TSV:

    name  machine  source  copy  time(UTC)  checksum  ok | FAILED ...

Usage:
  python -I scripts/reusable/second_copy.py copy  --list L.tsv --dest-root D --record R.tsv --machine M
  python -I scripts/reusable/second_copy.py check --record R.tsv --machine M [--only NAME ...]

copy   copies each listed set and checks it. It refuses (exit 2), before copying,
       an empty list, a source without regular files, links in a source tree,
       a single-file symlink, or a destination overlapping any
       source or other destination. It records resolved absolute paths.
       Before each set it stops (exit 3) when the free space at that destination
       minus the set's size would fall under --min-free-gb (default 500).
       A missing destination is measured on its nearest existing parent.
       Copies add and update files and leave extra files in place.
check  re-checks the newest record line of every set of MACHINE by checksum
       (a copy that is its source fails) and appends one line per set (for a
       scheduled check). Exit 1 if any differ;
       exit 2 for relative paths, a missing record, no sets of MACHINE or a missing set
       named by --only (so a mistyped name never passes).
The list must be separate from the record and outside the copies.
Both reject overlapping records and payload files sharing a source inode.
Both print one line per set. --dry-run prints what would be done.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

LOW = ["nice", "-n", "19", "ionice", "-c3"]


def utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def payload_stats(path: Path) -> Iterator[os.stat_result]:
    """Yield lstat results for a local file or directory tree, without following links."""
    if not isinstance(path, Path) or "\0" in str(path):
        raise ValueError("expected a local Path")
    pending = [path]
    while pending:
        entry = pending.pop()
        info = entry.lstat()
        if stat.S_ISDIR(info.st_mode):
            pending.extend(entry.iterdir())
        elif stat.S_ISREG(info.st_mode):
            yield info
        else:
            raise ValueError(f"link or special file in backup set: {entry}")


def free_bytes(path: Path) -> int:
    """Free bytes on the disk that holds ``path`` or, if absent, its nearest existing parent."""
    path = Path(path).absolute()
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free


def overlaps(src: Path, dst: Path) -> bool:
    """Compare two local Paths, including hard links anywhere in either tree."""
    if any(not isinstance(p, Path) or "\0" in str(p) for p in (src, dst)):
        raise ValueError("expected source and destination Paths")
    s, d = src.resolve(), dst.resolve()
    if s.is_relative_to(d) or d.is_relative_to(s):
        return True
    if not s.exists():
        return False
    if d.exists() and s.samefile(d):
        return True
    # A single-link record or list file cannot also exist inside a set.
    if s.is_file() and s.stat().st_nlink == 1:
        return False
    identities = {(f.st_dev, f.st_ino) for f in payload_stats(s)}
    if not identities:
        raise ValueError("source contains no regular files")
    return d.exists() and any((f.st_dev, f.st_ino) in identities for f in payload_stats(d))


def _src_arg(src: Path) -> str:
    return str(src) if src.is_file() else str(src) + "/"


def rsync_copy(src: Path, dst: Path, low=LOW) -> int:
    dst.mkdir(parents=True, exist_ok=True)
    return subprocess.run([*low, "rsync", "-a", "-s", _src_arg(src), str(dst) + "/"]).returncode


def differences(src: Path, dst: Path, low=LOW) -> tuple[int, list[str]]:
    """Files whose content or size differs, or that are missing in the copy (checksum)."""
    p = subprocess.run([*low, "rsync", "-a", "-n", "-c", "-s", "--out-format=%n", _src_arg(src), str(dst) + "/"],
                       capture_output=True, text=True)
    diff = [x for x in p.stdout.splitlines() if x and not x.endswith("/")]
    return p.returncode, diff


def read_list(path: Path) -> list[tuple[str, Path]]:
    """Read a UTF-8 TSV Path with one unique destination and source per row."""
    sets: dict[str, Path] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        if "\t" not in line:
            raise ValueError(f"no tab between name and source: {line!r}")
        name, src = line.split("\t")
        if not name.strip() or "/" in name or name in (".", "..") or "\0" in name:
            raise ValueError(f"bad set name: {name!r}")
        if name in sets:
            raise ValueError(f"duplicate set name: {name!r}")
        if not src.strip():
            # Path("") is ".", which would copy whatever the current folder is.
            raise ValueError(f"empty source for set {name!r}")
        if "\0" in src:
            raise ValueError(f"bad source for set {name!r}")
        sets[name] = Path(src)
    return list(sets.items())


def record(rec: Path, name, machine, src, dst, state):
    with rec.open("a", encoding="utf-8") as f:
        f.write("\t".join([name, machine, str(src), str(dst), utc(), "checksum", state]) + "\n")


def state_of(rc: int, vrc: int, diff: list[str]) -> str:
    return "ok" if rc == 0 and vrc == 0 and not diff else f"FAILED rc={rc} check={vrc} differ={len(diff)}"


def cmd_copy(a: argparse.Namespace) -> int:
    """Copy the validated copy options from main, including a finite GB reserve."""
    if not isinstance(a, argparse.Namespace):
        raise ValueError("expected parsed copy options")
    dest_root, rec = Path(a.dest_root), Path(a.record).resolve()
    floor = int(a.min_free_gb * 1e9)
    listing = Path(a.list).absolute()
    resolved_list = listing.resolve()
    if not resolved_list.is_file() or resolved_list.stat().st_nlink != 1 or overlaps(resolved_list, rec):
        print("list must be a separate file from the record")
        return 2
    sets = read_list(resolved_list)
    if not sets:
        # An emptied list must not pass as a successful backup.
        print(f"no sets in {a.list}; nothing copied")
        return 2
    # Resolve once, before any transfer can change another set's inputs.
    plan = []
    occupied = [src.resolve() for _, src in sets]
    for name, src in sets:
        if src.is_symlink() and not src.is_dir():
            print(f"{name}: supply the original file instead of a link; nothing copied")
            return 2
        src, dst = src.resolve(), (dest_root / name).resolve()
        try:
            conflict = overlaps(src, dst)
        except (OSError, ValueError) as exc:
            print(f"{name}: {exc}; nothing copied")
            return 2
        if conflict or any(
            path.is_relative_to(dst) or dst.is_relative_to(path)
            for path in (*occupied, listing, resolved_list)
        ):
            print(f"{name}: destination overlaps a source, the list or another copy; nothing copied")
            return 2
        occupied.append(dst)
        plan.append((name, src, dst))

    # A second hard link can hide inside any tree without sharing a path.
    if (rec.exists() and (not rec.is_file() or rec.stat().st_nlink != 1)) or any(
        overlaps(rec, path) for path in occupied
    ):
        print("record must be a separate file outside every source and copy")
        return 2

    bad = 0
    for name, src, dst in plan:
        if not src.exists():
            print(f"{name}: source missing, skipped")
            bad += 1
            continue
        need = sum(f.st_size for f in payload_stats(src))
        free = free_bytes(dst)
        if free - need < floor:
            print(f"STOP before {name}: {need / 1e9:.2f} GB would leave {(free - need) / 1e9:.0f} GB free, "
                  f"under {a.min_free_gb:g} GB")
            return 3
        if a.dry_run:
            print(f"{name}: would copy {need / 1e9:.2f} GB {src} -> {dst}")
            continue
        rc = rsync_copy(src, dst)
        vrc, diff = differences(src, dst)
        st = state_of(rc, vrc, diff)
        try:
            if st == "ok" and overlaps(src, dst):
                st = "FAILED copy is the source"
        except (ValueError, OSError) as exc:
            st = "FAILED " + " ".join(str(exc).split())
        record(rec, name, a.machine, src, dst, st)
        bad += st != "ok"
        print(f"{name}: {need / 1e9:.2f} GB {st}")
    return 1 if bad else 0


def newest(rec: Path, machine: str) -> dict[str, tuple[Path, Path]]:
    sets = {}
    for line in rec.read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if len(f) >= 7 and f[1] == machine:
            sets[f[0]] = (Path(f[2]), Path(f[3]))
    return sets


def cmd_check(a: argparse.Namespace) -> int:
    """Check main's validated selection against absolute paths in the latest records."""
    if not isinstance(a, argparse.Namespace):
        raise ValueError("expected parsed check options")
    rec = Path(a.record).resolve()
    if not rec.is_file():
        print(f"no record file {rec}")
        return 2
    sets = newest(rec, a.machine)
    unknown = sorted(set(a.only or ()) - set(sets))
    if unknown:
        print(f"no record of set(s) {', '.join(unknown)} for machine {a.machine}")
        return 2
    if not sets:
        # A mistyped machine name or an empty record must not pass for ever.
        print(f"no sets recorded for machine {a.machine}; nothing checked")
        return 2
    # Even a filtered check appends to the shared record.
    if rec.stat().st_nlink != 1 or any(
        overlaps(rec, path) for pair in sets.values() for path in pair
    ):
        print("record must be a separate file outside every source and copy")
        return 2
    bad = 0
    for name, (src, dst) in sets.items():
        if a.only and name not in a.only:
            continue
        if not src.is_absolute() or not dst.is_absolute():
            print(f"{name}: relative record paths require a new copy")
            return 2
        if a.dry_run:
            print(f"{name}: would check {src} against {dst}")
            continue
        if not src.exists() or not dst.exists():
            st = "FAILED " + ("source missing" if not src.exists() else "copy missing")
        elif src.is_symlink() and not src.is_dir():
            st = "FAILED source is a file link"
        else:
            try:
                if overlaps(src, dst):
                    st = "FAILED copy is the source"
                else:
                    vrc, diff = differences(src, dst)
                    st = state_of(0, vrc, diff)
            except (ValueError, OSError) as exc:
                st = "FAILED " + " ".join(str(exc).split())
        record(rec, name, a.machine, src, dst, st)
        bad += st != "ok"
        print(f"{name}: {st}")
    return 1 if bad else 0


def main(argv=None) -> int:
    """Take a list of nonblank TSV-safe CLI strings, or read sys.argv by default."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("copy")
    c.add_argument("--list", required=True)
    c.add_argument("--dest-root", required=True)
    c.add_argument("--min-free-gb", type=float, default=500)
    k = sub.add_parser("check")
    k.add_argument("--only", nargs="+", action="extend")
    for s in (c, k):
        s.add_argument("--record", required=True)
        s.add_argument("--machine", required=True)
        s.add_argument("--dry-run", action="store_true")
    args = sys.argv[1:] if argv is None else argv
    if not isinstance(args, (list, tuple)) or any(
        not isinstance(arg, str) or not arg.strip() or any(c in arg for c in "\0\t\r\n")
        for arg in args
    ):
        p.error("arguments must be nonblank, single-field text")
    a = p.parse_args(args)
    fields = [a.record, a.machine]
    fields.extend([a.list, a.dest_root] if a.cmd == "copy" else a.only or [])
    # An option like --dest-root= has text in argv but an empty parsed value.
    if any(not field.strip() for field in fields):
        p.error("option values must be nonblank")
    if a.cmd == "copy" and (a.min_free_gb < 0 or not math.isfinite(a.min_free_gb * 1e9)):
        p.error("--min-free-gb must specify a finite, nonnegative number of bytes")
    return cmd_copy(a) if a.cmd == "copy" else cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
