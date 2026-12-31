"""Idempotent notification creation helpers for committed domain events."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.notifications import Notification


def create_notification(
    db: Session,
    *,
    recipient_user_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
    deduplication_key: str,
    project_id: uuid.UUID | None = None,
    reference_type: str | None = None,
    reference_id: uuid.UUID | None = None,
) -> None:
    """Insert once per deterministic event/target/recipient key; safe on retries."""
    values = {
        "recipient_user_id": recipient_user_id,
        "event_type": event_type,
        "title": title,
        "message": message,
        "deduplication_key": deduplication_key,
        "project_id": project_id,
        "reference_type": reference_type,
        "reference_id": reference_id,
        "is_read": False,
    }
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(Notification).values(**values).on_conflict_do_nothing(
            index_elements=["deduplication_key"]
        )
    elif dialect == "sqlite":
        statement = sqlite_insert(Notification).values(**values).on_conflict_do_nothing(
            index_elements=["deduplication_key"]
        )
    else:
        raise RuntimeError("Notification idempotency is not supported by this database")
    db.execute(statement)


def purge_expired_notifications(
    db: Session,
    *,
    now: datetime | None = None,
    retention_days: int = 365,
    batch_size: int = 500,
) -> int:
    """Delete only expired notification rows in bounded, repeatable batches.

    The caller owns the transaction and scheduler. Audit and project history are
    intentionally outside this cleanup scope.
    """
    if retention_days < 1:
        raise ValueError("retention_days must be positive")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    deleted_count = 0
    while True:
        expired_ids = db.scalars(
            select(Notification.id)
            .where(Notification.created_at < cutoff)
            .order_by(Notification.created_at, Notification.id)
            .limit(batch_size)
        ).all()
        if not expired_ids:
            break
        result = db.execute(delete(Notification).where(Notification.id.in_(expired_ids)))
        deleted_count += result.rowcount or 0
        if len(expired_ids) < batch_size:
            break
    return deleted_count
