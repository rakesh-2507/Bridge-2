"""Provider-neutral document malware scan result transitions."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentVersion

_ALLOWED_SCAN_RESULTS = {"CLEAN", "INFECTED", "SCAN_FAILED"}
_RETRYABLE_SCAN_STATES = {"PENDING_SCAN", "SCAN_FAILED"}


def record_scan_result(
    db: Session,
    version_id: uuid.UUID,
    *,
    scan_status: str,
    scanner_identifier: str,
    scanner_version: str | None = None,
    scan_result_code: str | None = None,
) -> DocumentVersion:
    """Apply a trusted scanner result; transaction commit belongs to the caller.

    Only PENDING_SCAN and SCAN_FAILED versions may be processed. A CLEAN result
    atomically promotes this version and demotes the document's previous current
    version. INFECTED and SCAN_FAILED versions remain unavailable for download.
    """
    if scan_status not in _ALLOWED_SCAN_RESULTS:
        raise ValueError("Unsupported document scan result")
    if not scanner_identifier.strip():
        raise ValueError("Scanner identifier is required")

    # Discover the parent without taking a lock, then lock the rows explicitly
    # in the same Document -> DocumentVersion order used by restore and retention.
    document_id = db.scalar(
        select(DocumentVersion.document_id).where(DocumentVersion.id == version_id)
    )
    if document_id is None:
        raise LookupError("Document version not found")

    document = db.scalar(
        select(Document)
        .where(Document.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None:
        raise LookupError("Document version not found")

    version = db.scalar(
        select(DocumentVersion)
        .where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if version is None:
        raise LookupError("Document version not found")
    if version.scan_status not in _RETRYABLE_SCAN_STATES:
        raise ValueError("Document version is not awaiting a scan or retry")

    now = datetime.now(UTC)
    promote_to_current = False
    if scan_status == "CLEAN":
        # The parent document lock serializes scan completion per document.
        # A delayed scan of an older version must never replace a newer clean
        # version that has already become current.
        current_version = db.scalar(
            select(DocumentVersion)
            .where(
                DocumentVersion.document_id == document.id,
                DocumentVersion.is_current.is_(True),
            )
            .with_for_update()
        )
        promote_to_current = (
            current_version is None
            or version.version_number > current_version.version_number
        )
        if promote_to_current:
            # Demote in SQL before promotion because the partial unique index
            # is immediate in SQLite and PostgreSQL.
            db.execute(
                update(DocumentVersion)
                .where(
                    DocumentVersion.document_id == document.id,
                    DocumentVersion.is_current.is_(True),
                )
                .values(is_current=False)
            )
            db.flush()

    version.scan_status = scan_status
    version.scan_completed_at = now
    version.scanner_identifier = scanner_identifier.strip()
    version.scanner_version = scanner_version
    version.scan_result_code = scan_result_code
    version.detected_at = now if scan_status == "INFECTED" else None
    version.is_current = scan_status == "CLEAN" and promote_to_current

    db.flush()
    return version
