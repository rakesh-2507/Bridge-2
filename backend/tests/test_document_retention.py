"""Unit tests for document byte-retention workflows."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services.document_retention import (
    purge_expired_document_bytes,
    purge_expired_infected_document_bytes,
)


def _scalar_result(items):
    result = MagicMock()
    result.all.return_value = items
    return result


def test_expired_document_purge_marks_deleted_and_missing_objects_and_retries_errors():
    now = datetime(2026, 12, 30, tzinfo=UTC)
    versions = [
        SimpleNamespace(storage_key="a" * 32, bytes_deleted_at=None),
        SimpleNamespace(storage_key="b" * 32, bytes_deleted_at=None),
        SimpleNamespace(storage_key="c" * 32, bytes_deleted_at=None),
    ]
    db = MagicMock()
    db.scalars.side_effect = [
        _scalar_result([uuid4()]),
        _scalar_result(versions),
    ]
    storage = MagicMock()
    storage.delete.side_effect = [True, False, OSError("temporary storage failure")]

    result = purge_expired_document_bytes(db, storage, now=now)

    assert result.eligible_versions == 3
    assert result.purged_versions == 2
    assert result.failed_versions == 1
    assert versions[0].bytes_deleted_at == now
    assert versions[1].bytes_deleted_at == now
    assert versions[2].bytes_deleted_at is None
    assert db.flush.call_count == 1


def test_expired_document_purge_returns_empty_when_no_documents_are_eligible():
    db = MagicMock()
    db.scalars.return_value = _scalar_result([])

    result = purge_expired_document_bytes(
        db,
        MagicMock(),
        now=datetime(2026, 12, 30, tzinfo=UTC),
    )

    assert result.eligible_versions == 0
    assert result.purged_versions == 0
    assert result.failed_versions == 0
    db.flush.assert_not_called()


def test_infected_purge_marks_success_and_leaves_failed_objects_retryable():
    now = datetime(2026, 12, 30, tzinfo=UTC)
    versions = [
        SimpleNamespace(storage_key="d" * 32, bytes_deleted_at=None),
        SimpleNamespace(storage_key="e" * 32, bytes_deleted_at=None),
    ]
    db = MagicMock()
    db.scalars.return_value = _scalar_result(versions)
    storage = MagicMock()
    storage.delete.side_effect = [False, ValueError("invalid storage key")]

    result = purge_expired_infected_document_bytes(db, storage, now=now)

    assert result.eligible_versions == 2
    assert result.purged_versions == 1
    assert result.failed_versions == 1
    assert versions[0].bytes_deleted_at == now
    assert versions[1].bytes_deleted_at is None
    db.flush.assert_called_once()


@pytest.mark.parametrize(
    "purge",
    [purge_expired_document_bytes, purge_expired_infected_document_bytes],
)
def test_retention_purges_reject_invalid_retention_configuration(purge):
    db = MagicMock()
    storage = MagicMock()

    with pytest.raises(ValueError, match="positive"):
        purge(db, storage, retention_days=0)

    with pytest.raises(ValueError, match="timezone-aware"):
        purge(db, storage, now=datetime(2026, 12, 30))

    db.scalars.assert_not_called()
    storage.delete.assert_not_called()
