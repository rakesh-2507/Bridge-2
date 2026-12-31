"""Idempotent scheduled notification generation and notification retention."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.identity import User
from app.models.project import (
    FolderAssignment,
    FolderDelayRequest,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
)
from app.services.notifications import create_notification, purge_expired_notifications


@dataclass(frozen=True)
class NotificationMaintenanceResult:
    folder_overdue_recipients: int
    project_end_date_recipients: int
    purged_notifications: int


def _event_id(event_type: str, reference_id: uuid.UUID, occurrence_date: date) -> uuid.UUID:
    """Return a stable event identity for one resource/date occurrence."""
    return uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"bridge:{event_type}:{reference_id}:{occurrence_date}",
    )


def _create_for_recipient(
    db: Session,
    *,
    recipient_id: uuid.UUID,
    project_id: uuid.UUID,
    event_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
    reference_type: str,
    reference_id: uuid.UUID,
) -> None:
    create_notification(
        db,
        recipient_user_id=recipient_id,
        event_type=event_type,
        title=title,
        message=message,
        project_id=project_id,
        reference_type=reference_type,
        reference_id=reference_id,
        deduplication_key=(
            f"{event_id}:{event_type}:{reference_type}:{reference_id}:{recipient_id}"
        ),
    )


def _active_coordinator_id(db: Session, project_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(ProjectCoordinatorAssignment.coordinator_user_id)
        .join(User, User.id == ProjectCoordinatorAssignment.coordinator_user_id)
        .where(
            ProjectCoordinatorAssignment.project_id == project_id,
            ProjectCoordinatorAssignment.is_active.is_(True),
            User.is_active.is_(True),
        )
    )


def _active_key_person_ids(db: Session, folder_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(ProjectMember.user_id)
            .join(FolderAssignment, FolderAssignment.project_member_id == ProjectMember.id)
            .join(User, User.id == ProjectMember.user_id)
            .where(
                FolderAssignment.project_folder_id == folder_id,
                FolderAssignment.status == "ACTIVE",
                FolderAssignment.is_key_person.is_(True),
                ProjectMember.status == "ACTIVE",
                User.is_active.is_(True),
            )
        ).all()
    )


def run_scheduled_notification_events(
    db: Session,
    *,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Generate overdue-folder and project-end-date events; retries are idempotent."""
    today = (now or datetime.now(UTC)).date()
    folder_recipient_count = 0
    project_recipient_count = 0

    projects = db.scalars(
        select(Project).where(
            Project.status == "ACTIVE",
            Project.calculated_end_date.is_not(None),
        )
    ).all()

    for project in projects:
        coordinator_id = _active_coordinator_id(db, project.id)
        schedules = db.execute(
            select(FolderSchedule, ProjectFolder)
            .join(
                ProjectFolder,
                (ProjectFolder.id == FolderSchedule.project_folder_id)
                & (ProjectFolder.project_id == FolderSchedule.project_id),
            )
            .where(
                FolderSchedule.project_id == project.id,
                FolderSchedule.folder_source == "TEMPLATE",
                ProjectFolder.folder_source == "TEMPLATE",
                ProjectFolder.deleted_at.is_(None),
            )
        ).all()

        incomplete: list[tuple[FolderSchedule, ProjectFolder, str]] = []
        for schedule, folder in schedules:
            if schedule.progress_percentage >= 100:
                continue
            latest_delay_status = db.scalar(
                select(FolderDelayRequest.status)
                .where(FolderDelayRequest.project_folder_id == folder.id)
                .order_by(FolderDelayRequest.submitted_at.desc())
                .limit(1)
            )
            delay_status = latest_delay_status or "NONE"
            incomplete.append((schedule, folder, delay_status))

            if schedule.planned_end_date >= today:
                continue
            recipient_ids = _active_key_person_ids(db, folder.id)
            if coordinator_id is not None:
                recipient_ids.add(coordinator_id)
            if not recipient_ids:
                continue

            event_type = "FOLDER_OVERDUE"
            event_id = _event_id(event_type, folder.id, schedule.planned_end_date)
            for recipient_id in recipient_ids:
                _create_for_recipient(
                    db,
                    recipient_id=recipient_id,
                    project_id=project.id,
                    event_id=event_id,
                    event_type=event_type,
                    title="Folder overdue",
                    message=(
                        f'"{folder.name}" in {project.name} is overdue '
                        f"({schedule.progress_percentage}% complete)."
                    ),
                    reference_type="folder",
                    reference_id=folder.id,
                )
                folder_recipient_count += 1

        if (
            coordinator_id is not None
            and incomplete
            and project.calculated_end_date is not None
            and project.calculated_end_date <= today
        ):
            event_type = "PROJECT_END_DATE_REACHED"
            event_id = _event_id(event_type, project.id, project.calculated_end_date)
            details = "; ".join(
                f"{folder.name} ({schedule.progress_percentage}%, delay: {delay_status})"
                for schedule, folder, delay_status in incomplete
            )
            _create_for_recipient(
                db,
                recipient_id=coordinator_id,
                project_id=project.id,
                event_id=event_id,
                event_type=event_type,
                title="Project end date reached",
                message=f"{project.name} has reached its calculated end date. Incomplete folders: {details}.",
                reference_type="project",
                reference_id=project.id,
            )
            project_recipient_count += 1

    return folder_recipient_count, project_recipient_count


def run_notification_maintenance(
    db: Session,
    *,
    now: datetime | None = None,
    retention_batch_size: int = 500,
) -> NotificationMaintenanceResult:
    """Generate scheduled workflow notifications and purge expired notification rows."""
    current_time = now or datetime.now(UTC)
    folder_count, project_count = run_scheduled_notification_events(db, now=current_time)
    purged = purge_expired_notifications(
        db,
        now=current_time,
        retention_days=365,
        batch_size=retention_batch_size,
    )
    return NotificationMaintenanceResult(
        folder_overdue_recipients=folder_count,
        project_end_date_recipients=project_count,
        purged_notifications=purged,
    )
