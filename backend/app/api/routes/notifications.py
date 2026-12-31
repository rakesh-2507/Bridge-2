"""Authenticated in-app notification centre APIs."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.core.config import settings
from app.db.dependencies import get_db
from app.models.identity import User
from app.models.notifications import Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _payload(item: Notification) -> dict[str, object]:
    return {
        "id": str(item.id),
        "event_type": item.event_type,
        "title": item.title,
        "message": item.message,
        "project_id": str(item.project_id) if item.project_id else None,
        "reference": (
            {"type": item.reference_type, "id": str(item.reference_id)}
            if item.reference_type and item.reference_id
            else None
        ),
        "is_read": item.is_read,
        "read_at": item.read_at.isoformat() if item.read_at else None,
        "created_at": item.created_at.isoformat(),
    }


@router.post("/dev-seed")
def seed_development_notifications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Replace this user's development-only sample notifications."""
    if (
        not settings.enable_dev_notification_seed
        or settings.app_env.lower() not in {"development", "dev", "test"}
    ):
        raise HTTPException(status_code=404, detail="Not found")

    seed_prefix = f"dev-seed:{user.id}:"
    db.execute(
        delete(Notification).where(
            Notification.recipient_user_id == user.id,
            Notification.deduplication_key.like(f"{seed_prefix}%"),
        )
    )

    samples = [
        (
            "PROJECT_ASSIGNED",
            "Project assignment",
            "You have been added to the Bridge 2.0 sample project.",
        ),
        (
            "FOLDER_ASSIGNED",
            "Folder assignment",
            "You have been assigned to review the sample project folder.",
        ),
        (
            "PROJECT_UPDATED",
            "Project update",
            "The sample project details have been updated.",
        ),
    ]
    for index, (event_type, title, message) in enumerate(samples, start=1):
        db.add(
            Notification(
                recipient_user_id=user.id,
                event_type=event_type,
                title=title,
                message=message,
                deduplication_key=f"{seed_prefix}{index}",
                is_read=False,
            )
        )

    db.commit()
    return {"created_count": len(samples)}


@router.get("")
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return only the authenticated user's notifications, newest first."""
    filters = [Notification.recipient_user_id == user.id]
    if unread_only:
        filters.append(Notification.is_read.is_(False))
    total = db.scalar(select(func.count()).select_from(Notification).where(*filters)) or 0
    items = db.scalars(
        select(Notification)
        .where(*filters)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [_payload(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/unread-count")
def unread_count(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    count = db.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.recipient_user_id == user.id,
            Notification.is_read.is_(False),
        )
    ) or 0
    return {"unread_count": count}


@router.patch("/{notification_id}/read")
def mark_notification_read(
    notification_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    item = db.scalar(
        select(Notification)
        .where(
            Notification.id == notification_id,
            Notification.recipient_user_id == user.id,
        )
        .with_for_update()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if not item.is_read:
        item.is_read = True
        item.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(item)
    return _payload(item)


@router.post("/mark-all-read")
def mark_all_notifications_read(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    now = datetime.now(UTC)
    result = db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    db.commit()
    return {"updated_count": result.rowcount or 0}
