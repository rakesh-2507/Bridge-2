"""Provider-neutral private file storage with a local filesystem adapter."""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol


class FileStorage(Protocol):
    """Storage contract used by document services without exposing provider paths."""

    def store(self, source: BinaryIO) -> str:
        """Persist a binary stream and return an opaque storage key."""

    def open(self, storage_key: str) -> BinaryIO:
        """Open a stored object for binary reading."""

    def delete(self, storage_key: str) -> bool:
        """Delete an object; return False when it does not exist."""


class InvalidStorageKey(ValueError):
    """Raised when a storage key is not a generated opaque key."""


class LocalFileStorage:
    """Store opaque objects beneath a private local filesystem root."""

    _KEY_PATTERN = re.compile(r"^[0-9a-f]{32}$")
    _CHUNK_SIZE = 1024 * 1024

    def __init__(self, root: Path) -> None:
        self._root = root.expanduser().resolve()

    def store(self, source: BinaryIO) -> str:
        """Write a stream without overwriting an existing object."""
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        storage_key = uuid.uuid4().hex
        target = self._object_path(storage_key, create_parent=True)
        try:
            with target.open("xb") as destination:
                while chunk := source.read(self._CHUNK_SIZE):
                    if not isinstance(chunk, bytes):
                        raise TypeError("Storage source must provide bytes")
                    destination.write(chunk)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return storage_key

    def open(self, storage_key: str) -> BinaryIO:
        """Return a read-only stream for an existing object."""
        target = self._object_path(storage_key)
        if target.is_symlink() or not target.is_file():
            raise FileNotFoundError("Stored object does not exist")
        return target.open("rb")

    def delete(self, storage_key: str) -> bool:
        """Remove an object without treating an already-missing object as an error."""
        target = self._object_path(storage_key)
        if target.is_symlink():
            raise InvalidStorageKey("Stored object path is not a regular file")
        if not target.exists():
            return False
        if not target.is_file():
            raise InvalidStorageKey("Stored object path is not a regular file")
        target.unlink()
        return True

    def _object_path(self, storage_key: str, *, create_parent: bool = False) -> Path:
        if not isinstance(storage_key, str) or not self._KEY_PATTERN.fullmatch(storage_key):
            raise InvalidStorageKey("Invalid opaque storage key")

        parent = self._root / storage_key[:2]
        if create_parent:
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            resolved_parent = parent.resolve(strict=True)
            resolved_parent.relative_to(self._root)
        except (OSError, ValueError) as exc:
            raise InvalidStorageKey("Storage key resolves outside the private storage root") from exc
        return resolved_parent / storage_key
