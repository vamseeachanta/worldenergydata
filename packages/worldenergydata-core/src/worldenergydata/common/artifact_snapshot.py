"""Private output staging paired with frozen-input revalidation.

Implements the snapshot/staging contract in issue #1048. SHA-256 is specified
by RFC 6234 (2011), section 6. ``build_artifacts`` never publishes;
``publish_artifacts`` writes only validated snapshot bytes. No network access occurs.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from types import MappingProxyType

from worldenergydata.common.input_snapshot import FrozenInputs, freeze_inputs


class OutputIntegrityError(ValueError):
    """A staged output is undeclared, duplicated, missing, unsafe or changed."""

    def __init__(self, message: str, *, identity: str) -> None:
        super().__init__(message)
        self.identity = identity


@dataclass(frozen=True)
class ArtifactSnapshot:
    """Validated, immutable bytes for publication without reopening stage files."""

    inputs: FrozenInputs
    bytes: Mapping[str, bytes]
    sha256: Mapping[str, str]
    size: Mapping[str, int]
    algorithm: str = "sha256"


class StagedOutputs:
    """Write each declared identity once, sealing its digest at write time.

    Identities are opaque keys, never filesystem paths. Returned paths permit
    format-specific validation, but later changes are rejected. Renderers shall
    write only here, using frozen input bytes. This is a cooperative integrity
    guard, not a sandbox for hostile rendering code.
    """

    def __init__(self, directory: Path, identities: tuple[str, ...]) -> None:
        self._directory = directory
        self._identities = identities
        self._paths: dict[str, Path] = {}
        self._hashes: dict[str, str] = {}

    @property
    def sha256(self) -> Mapping[str, str]:
        """Sealed hashes so far; a manifest shall not include its own hash."""
        return MappingProxyType(dict(self._hashes))

    def write(self, identity: str, data: bytes) -> Path:
        """Stage immutable bytes and record the digest of that exact buffer."""
        if identity not in self._identities:
            raise OutputIntegrityError("undeclared output", identity=identity)
        if identity in self._paths:
            raise OutputIntegrityError("duplicate output", identity=identity)
        if not isinstance(data, bytes):
            raise TypeError("staged output data must be bytes")
        with NamedTemporaryFile(dir=self._directory, delete=False) as stream:
            stream.write(data)
            path = Path(stream.name)
        self._paths[identity] = path
        self._hashes[identity] = sha256(data).hexdigest()
        return path

    def _validated_bytes(self) -> dict[str, bytes]:
        """Validate and retain the same buffers that will be published."""
        contents = {}
        for identity in self._identities:
            if identity not in self._paths:
                raise OutputIntegrityError("missing output", identity=identity)
            path = self._paths[identity]
            try:
                if path.is_symlink() or not path.is_file():
                    raise OutputIntegrityError(
                        "staged output is not a regular file", identity=identity
                    )
                raw = path.read_bytes()
            except OSError as error:
                raise OutputIntegrityError(
                    "staged output unavailable", identity=identity
                ) from error
            if sha256(raw).hexdigest() != self._hashes[identity]:
                raise OutputIntegrityError("staged output changed", identity=identity)
            contents[identity] = raw
        return contents


def build_artifacts(
    inputs: Mapping[str, Path],
    output_ids: Iterable[str],
    render: Callable[[FrozenInputs, StagedOutputs], None],
    *,
    expected_sha256: Mapping[str, str] | None = None,
    staging_parent: Path | None = None,
) -> ArtifactSnapshot:
    """Render privately, revalidate inputs, then validate every staged output.

    The complete input and output sets are captured before rendering. External
    binary pins are checked before the renderer can extract frozen bytes.
    Input revalidation occurs on successful renderer exit; output validation
    follows it. No result is returned on failure. Canonical paths are never
    supplied to this helper: callers publish only returned bytes, after all
    checks pass, and own transactional publication and rollback.

    Input and output bytes are held in memory. Equal endpoint hashes do not
    detect a change restored to identical bytes. Producer ancestry and Git blob
    validation remain the caller's responsibility. Staging uses the configured
    temporary directory unless staging_parent is supplied.
    """
    if isinstance(output_ids, str):
        raise TypeError("output identities must be an iterable of strings")
    identities = tuple(output_ids)
    if any(not isinstance(identity, str) or not identity for identity in identities):
        raise ValueError("output identities must be nonempty strings")
    if len(set(identities)) != len(identities):
        raise ValueError("output identities must be unique")
    with TemporaryDirectory(prefix="artifact-", dir=staging_parent) as directory:
        stage = StagedOutputs(Path(directory), identities)
        with freeze_inputs(inputs, expected_sha256=expected_sha256) as frozen:
            render(frozen, stage)
        contents = stage._validated_bytes()
        return ArtifactSnapshot(
            inputs=frozen,
            bytes=MappingProxyType(contents),
            sha256=stage.sha256,
            size=MappingProxyType(
                {identity: len(raw) for identity, raw in contents.items()}
            ),
        )


class PublicationRollbackError(OSError):
    """Publication failed and some targets could not be restored.

    ``backups`` maps each unrestored output identity to the kept backup file
    holding its previous bytes, so it can be restored by hand.
    """

    def __init__(self, backups: Mapping[str, Path]) -> None:
        super().__init__(
            "publication failed and rollback was incomplete; previous bytes "
            f"kept in: {sorted(str(p) for p in backups.values())}"
        )
        self.backups = dict(backups)


def _umask() -> int:
    current = os.umask(0)
    os.umask(current)
    return current


def _neighbor(target: Path, suffix: str) -> Path:
    with NamedTemporaryFile(
        dir=target.parent, prefix=f".{target.name}.", suffix=suffix, delete=False
    ) as stream:
        return Path(stream.name)


def publish_artifacts(
    snapshot: ArtifactSnapshot, destinations: Mapping[str, Path]
) -> None:
    """Replace canonical files with validated snapshot bytes, all or none.

    ``destinations`` maps every output identity of the snapshot to its canonical
    path. Each file is first written beside its target; targets are then
    replaced in order. If any step fails, replaced targets are restored from
    their backups (or removed if they did not exist) and the error is raised,
    so existing canonical outputs stay byte-for-byte unchanged. Paths are
    resolved (``..`` and symlinks) before the distinctness check, so two
    spellings of one file are refused. If a restoration itself fails, the other
    restorations are still attempted and the backups of unrestored targets are
    kept and named in a ``PublicationRollbackError``. This is not protection
    against concurrent writers of the same canonical paths.
    """
    if set(destinations) != set(snapshot.bytes):
        raise ValueError("destinations must name exactly the snapshot outputs")
    order = tuple(snapshot.bytes)
    targets = {identity: Path(destinations[identity]).resolve() for identity in order}
    if len(set(targets.values())) != len(targets):
        raise ValueError("destinations must be distinct paths")
    prepared: dict[str, Path] = {}
    backups: dict[str, Path] = {}
    replaced: list[str] = []
    kept: dict[str, Path] = {}
    try:
        for identity in order:
            target = targets[identity]
            target.parent.mkdir(parents=True, exist_ok=True)
            prepared[identity] = _neighbor(target, ".tmp")
            prepared[identity].write_bytes(snapshot.bytes[identity])
            if target.exists():
                backups[identity] = _neighbor(target, ".bak")
                backups[identity].write_bytes(target.read_bytes())
                mode = target.stat().st_mode & 0o777
            else:
                mode = 0o666 & ~_umask()
            prepared[identity].chmod(mode)
            if identity in backups:
                backups[identity].chmod(mode)
        for identity in order:
            os.replace(prepared[identity], targets[identity])
            replaced.append(identity)
    except BaseException as error:
        for identity in reversed(replaced):
            try:
                if identity in backups:
                    os.replace(backups[identity], targets[identity])
                else:
                    targets[identity].unlink(missing_ok=True)
            except OSError:
                if identity in backups:
                    kept[identity] = backups[identity]
        if kept:
            raise PublicationRollbackError(kept) from error
        raise
    finally:
        for identity, path in (*prepared.items(), *backups.items()):
            if kept.get(identity) != path:
                path.unlink(missing_ok=True)
