"""Tests for document malware scan state transitions."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services.document_scanning import record_scan_result


def _scan_db(version_number: int, current_version_number: int | None):
    version = SimpleNamespace(
        id=uuid4(),
        document_id=uuid4(),
        version_number=version_number,
        scan_status="PENDING_SCAN",
        scan_completed_at=None,
        scanner_identifier=None,
        scanner_version=None,
        scan_result_code=None,
        detected_at=None,
        is_current=False,
    )
    document = SimpleNamespace(id=version.document_id)
    current = (
        SimpleNamespace(version_number=current_version_number)
        if current_version_number is not None
        else None
    )
    db = MagicMock()
    db.scalar.side_effect = [version.document_id, document, version, current]
    return db, version


def test_scan_locks_document_before_target_version() -> None:
    db, version = _scan_db(version_number=1, current_version_number=None)

    record_scan_result(
        db,
        version.id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
    )

    statements = [call.args[0] for call in db.scalar.call_args_list]
    assert "FROM document_versions" in str(statements[0])
    assert "FROM documents" in str(statements[1])
    assert "FOR UPDATE" in str(statements[1])
    assert "FROM document_versions" in str(statements[2])
    assert "FOR UPDATE" in str(statements[2])
    assert db.execute.call_count == 1


def test_late_clean_scan_does_not_replace_newer_current_version() -> None:
    db, version = _scan_db(version_number=1, current_version_number=2)

    result = record_scan_result(
        db,
        version.id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
    )

    assert result.scan_status == "CLEAN"
    assert result.is_current is False
    # Only the promotion path executes an UPDATE; an older version does not
    # demote the newer current version.
    db.execute.assert_not_called()
    db.flush.assert_called_once()


def test_newer_clean_scan_replaces_older_current_version() -> None:
    db, version = _scan_db(version_number=3, current_version_number=2)

    result = record_scan_result(
        db,
        version.id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
    )

    assert result.scan_status == "CLEAN"
    assert result.is_current is True
    db.execute.assert_called_once()
    assert db.flush.call_count == 2


def test_first_clean_version_becomes_current() -> None:
    db, version = _scan_db(version_number=1, current_version_number=None)

    result = record_scan_result(
        db,
        version.id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
    )

    assert result.is_current is True
    db.execute.assert_called_once()


def test_scan_rejects_unknown_version() -> None:
    db = MagicMock()
    db.scalar.return_value = None

    with pytest.raises(LookupError, match="Document version not found"):
        record_scan_result(
            db,
            uuid4(),
            scan_status="CLEAN",
            scanner_identifier="test-scanner",
        )

    db.scalar.assert_called_once()
