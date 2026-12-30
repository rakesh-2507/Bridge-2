"""Tests for private local filesystem storage."""

from io import BytesIO
from pathlib import Path

import pytest

from app.services.storage import InvalidStorageKey, LocalFileStorage


def test_local_storage_round_trips_binary_content(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "private")
    content = b"Bridge 2.0\\x00document payload"

    storage_key = storage.store(BytesIO(content))

    assert len(storage_key) == 32
    assert "/" not in storage_key and "\\" not in storage_key
    with storage.open(storage_key) as stored:
        assert stored.read() == content


def test_local_storage_delete_is_idempotent(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "private")
    storage_key = storage.store(BytesIO(b"document"))

    assert storage.delete(storage_key) is True
    assert storage.delete(storage_key) is False
    with pytest.raises(FileNotFoundError):
        storage.open(storage_key)


@pytest.mark.parametrize(
    "storage_key",
    ["../secret", "..", "A" * 32, "a" * 31, "a" * 32 + "/file", ""],
)
def test_local_storage_rejects_untrusted_keys(tmp_path: Path, storage_key: str) -> None:
    storage = LocalFileStorage(tmp_path / "private")

    with pytest.raises(InvalidStorageKey):
        storage.open(storage_key)


def test_failed_write_removes_partial_object(tmp_path: Path) -> None:
    class BrokenStream:
        def __init__(self) -> None:
            self._reads = 0

        def read(self, _size: int) -> bytes:
            self._reads += 1
            if self._reads == 1:
                return b"partial"
            raise OSError("simulated read failure")

    storage = LocalFileStorage(tmp_path / "private")

    with pytest.raises(OSError, match="simulated read failure"):
        storage.store(BrokenStream())  # type: ignore[arg-type]

    assert list((tmp_path / "private").glob("*/*")) == []
