"""Idempotent notification creation helpers for committed domain events."""

import uuid

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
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
