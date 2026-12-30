"""Retention and permanent byte-purge workflow for soft-deleted documents."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentVersion
from app.services.storage import FileStorage

DOCUMENT_RETENTION_DAYS = 90
INFECTED_QUARANTINE_RETENTION_DAYS = 30


@dataclass(frozen=True)
class DocumentPurgeResult:
    """Summary of one retention purge pass."""

    eligible_versions: int
    purged_versions: int
    failed_versions: int


def purge_expired_document_bytes(
    db: Session,
    storage: FileStorage,
    *,
    now: datetime | None = None,
    retention_days: int = DOCUMENT_RETENTION_DAYS,
) -> DocumentPurgeResult:
    """Delete bytes for versions whose document has been soft-deleted for 90 days.

    Document/version metadata and scan history are preserved. The caller owns
    the database transaction and must commit the updated bytes_deleted_at markers.
    Missing storage objects are treated as already purged so retries are safe.
    Storage errors leave the marker unset for a later retry.
    """
    if retention_days <= 0:
        raise ValueError("Retention period must be positive")

    purge_time = now or datetime.now(UTC)
    if purge_time.tzinfo is None or purge_time.utcoffset() is None:
        raise ValueError("Purge time must be timezone-aware")
    cutoff = purge_time - timedelta(days=retention_days)

    # Lock eligible documents before their versions. Restore uses the same
    # Document -> DocumentVersion order; locking only versions here could let
    # a concurrent restore clear deleted_at while this purge deletes its bytes.
    document_ids = db.scalars(
        select(Document.id)
        .where(
            Document.deleted_at.is_not(None),
            Document.deleted_at <= cutoff,
        )
        .order_by(Document.deleted_at, Document.id)
        .with_for_update(skip_locked=True)
    ).all()
    if not document_ids:
        return DocumentPurgeResult(
            eligible_versions=0,
            purged_versions=0,
            failed_versions=0,
        )

    versions = db.scalars(
        select(DocumentVersion)
        .where(
            DocumentVersion.document_id.in_(document_ids),
            DocumentVersion.bytes_deleted_at.is_(None),
        )
        .order_by(
            DocumentVersion.document_id,
            DocumentVersion.created_at,
            DocumentVersion.id,
        )
        .with_for_update(skip_locked=True)
    ).all()

    purged = 0
    failed = 0
    for version in versions:
        try:
            # False means the object is already absent; retries remain idempotent.
            storage.delete(version.storage_key)
        except (OSError, ValueError):
            failed += 1
            continue

        version.bytes_deleted_at = purge_time
        purged += 1

    db.flush()
    return DocumentPurgeResult(
        eligible_versions=len(versions),
        purged_versions=purged,
        failed_versions=failed,
    )


def purge_expired_infected_document_bytes(
    db: Session,
    storage: FileStorage,
    *,
    now: datetime | None = None,
    retention_days: int = INFECTED_QUARANTINE_RETENTION_DAYS,
) -> DocumentPurgeResult:
    """Delete infected quarantined bytes 30 days after detection.

    Scan metadata and document/version history are preserved. The caller owns
    the transaction and must commit bytes_deleted_at markers. Missing objects
    are treated as already purged; storage errors remain retryable.
    """
    if retention_days <= 0:
        raise ValueError("Retention period must be positive")

    purge_time = now or datetime.now(UTC)
    if purge_time.tzinfo is None or purge_time.utcoffset() is None:
        raise ValueError("Purge time must be timezone-aware")
    cutoff = purge_time - timedelta(days=retention_days)

    versions = db.scalars(
        select(DocumentVersion)
        .where(
            DocumentVersion.scan_status == "INFECTED",
            DocumentVersion.detected_at.is_not(None),
            DocumentVersion.detected_at <= cutoff,
            DocumentVersion.bytes_deleted_at.is_(None),
        )
        .order_by(DocumentVersion.detected_at, DocumentVersion.created_at, DocumentVersion.id)
        .with_for_update(skip_locked=True)
    ).all()

    purged = 0
    failed = 0
    for version in versions:
        try:
            storage.delete(version.storage_key)
        except (OSError, ValueError):
            failed += 1
            continue

        version.bytes_deleted_at = purge_time
        purged += 1

    db.flush()
    return DocumentPurgeResult(
        eligible_versions=len(versions),
        purged_versions=purged,
        failed_versions=failed,
    )
