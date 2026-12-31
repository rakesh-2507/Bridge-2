"""Aggregated, user-scoped dashboard summary."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    FolderDelayRequest,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectMemberRequest,
)
from app.services.project_progress import calculate_project_progress

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _has_role(db: Session, user_id: uuid.UUID, code: str) -> bool:
    return db.scalar(
        select(UserSystemRole.user_id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id == user_id, SystemRole.code == code)
        .limit(1)
    ) is not None


def _project_progress(db: Session, project_id: uuid.UUID) -> int | None:
    folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project_id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project_id)
    ).all()
    if not folders or not schedules:
        return None
    try:
        return calculate_project_progress(folders, schedules)
    except ValueError:
        return None


@router.get("/summary")
def dashboard_summary(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return projects, roles, assigned work, deadlines and approvals for this user."""
    is_admin = _has_role(db, user.id, "ADMIN")
    is_coordinator = db.scalar(select(ProjectCoordinatorAssignment.id).where(
        ProjectCoordinatorAssignment.coordinator_user_id == user.id,
        ProjectCoordinatorAssignment.is_active.is_(True),
    )) is not None
    is_member = db.scalar(select(ProjectMember.id).where(
        ProjectMember.user_id == user.id,
        ProjectMember.status == "ACTIVE",
    )) is not None

    coordinator_rows = (
        db.scalars(
            select(ProjectCoordinatorAssignment).where(
                ProjectCoordinatorAssignment.coordinator_user_id == user.id,
                ProjectCoordinatorAssignment.is_active.is_(True),
            )
        ).all()
        if is_coordinator
        else []
    )
    member_rows = (
        db.scalars(
            select(ProjectMember).where(
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        ).all()
        if is_member
        else []
    )
    coordinator_project_ids = {item.project_id for item in coordinator_rows}
    member_by_project = {item.project_id: item for item in member_rows}

    if is_admin:
        project_rows = db.scalars(
            select(Project).order_by(Project.created_at.desc())
        ).all()
    else:
        visible_ids = set()
        if is_coordinator:
            visible_ids.update(coordinator_project_ids)
        if is_member:
            visible_ids.update(member_by_project)
        project_rows = (
            db.scalars(
                select(Project)
                .where(Project.id.in_(visible_ids))
                .order_by(Project.created_at.desc())
            ).all()
            if visible_ids
            else []
        )

    active_coordinators = db.scalars(
        select(ProjectCoordinatorAssignment).where(
            ProjectCoordinatorAssignment.project_id.in_([p.id for p in project_rows]),
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    ).all() if project_rows else []
    coordinator_by_project = {item.project_id: item for item in active_coordinators}

    member_ids = [item.id for item in member_rows]
    assignments = []
    if member_ids:
        assignments = db.execute(
            select(FolderAssignment, ProjectFolder, FolderSchedule, Project)
            .join(ProjectFolder, ProjectFolder.id == FolderAssignment.project_folder_id)
            .join(Project, Project.id == FolderAssignment.project_id)
            .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
            .outerjoin(FolderSchedule, FolderSchedule.project_folder_id == ProjectFolder.id)
            .where(
                FolderAssignment.project_member_id.in_(member_ids),
                FolderAssignment.status == "ACTIVE",
                ProjectMember.status == "ACTIVE",
                ProjectFolder.deleted_at.is_(None),
                ProjectFolder.folder_source == "TEMPLATE",
            )
            .order_by(FolderSchedule.planned_end_date, Project.name, ProjectFolder.name)
        ).all()

    today = datetime.now(UTC).date()
    due_soon_limit = today + timedelta(days=7)
    assigned_work: list[dict[str, object]] = []
    overdue_work: list[dict[str, object]] = []
    upcoming_work: list[dict[str, object]] = []
    key_person_project_ids: set[uuid.UUID] = set()

    for assignment, folder, schedule, project in assignments:
        if assignment.is_key_person:
            key_person_project_ids.add(project.id)
        if schedule is None:
            continue
        item = {
            "project_id": str(project.id),
            "project_name": project.name,
            "folder_id": str(folder.id),
            "folder_name": folder.name,
            "progress_percentage": schedule.progress_percentage,
            "planned_start_date": schedule.planned_start_date.isoformat(),
            "planned_end_date": schedule.planned_end_date.isoformat(),
            "is_key_person": assignment.is_key_person,
            "schedule_state": schedule.schedule_state,
        }
        assigned_work.append(item)
        if schedule.progress_percentage < 100 and schedule.planned_end_date < today:
            overdue_work.append(item)
        elif (
            schedule.progress_percentage < 100
            and today <= schedule.planned_end_date <= due_soon_limit
        ):
            upcoming_work.append(item)

    projects_payload = []
    for project in project_rows:
        roles: list[str] = []
        if project.id in coordinator_project_ids:
            roles.append("COORDINATOR")
        if project.id in member_by_project:
            roles.append("MEMBER")
        if project.id in key_person_project_ids:
            roles.append("KEY_PERSON")
        projects_payload.append({
            "id": str(project.id),
            "project_code": project.project_code,
            "name": project.name,
            "description": project.description,
            "start_date": project.start_date.isoformat(),
            "calculated_end_date": (
                project.calculated_end_date.isoformat()
                if project.calculated_end_date else None
            ),
            "status": project.status,
            "coordinator_user_id": (
                str(coordinator_by_project[project.id].coordinator_user_id)
                if project.id in coordinator_by_project else None
            ),
            "progress_percentage": _project_progress(db, project.id),
            "roles": roles,
        })

    pending_membership_requests: list[dict[str, object]] = []
    pending_delay_requests: list[dict[str, object]] = []
    if coordinator_project_ids:
        membership_rows = db.execute(
            select(ProjectMemberRequest, ProjectMember, Project)
            .join(ProjectMember, ProjectMember.id == ProjectMemberRequest.project_member_id)
            .join(Project, Project.id == ProjectMemberRequest.project_id)
            .where(
                ProjectMemberRequest.project_id.in_(coordinator_project_ids),
                ProjectMemberRequest.status == "PENDING",
            )
            .order_by(ProjectMemberRequest.created_at)
        ).all()
        pending_membership_requests = [
            {
                "id": str(request.id),
                "project_id": str(project.id),
                "project_name": project.name,
                "user_id": str(member.user_id),
                "request_type": request.request_type,
                "reason": request.reason,
                "created_at": request.created_at.isoformat(),
            }
            for request, member, project in membership_rows
        ]
        delay_rows = db.execute(
            select(FolderDelayRequest, ProjectFolder, Project)
            .join(ProjectFolder, ProjectFolder.id == FolderDelayRequest.project_folder_id)
            .join(Project, Project.id == FolderDelayRequest.project_id)
            .where(
                FolderDelayRequest.project_id.in_(coordinator_project_ids),
                FolderDelayRequest.status == "PENDING",
            )
            .order_by(FolderDelayRequest.submitted_at)
        ).all()
        pending_delay_requests = [
            {
                "id": str(request.id),
                "project_id": str(project.id),
                "project_name": project.name,
                "folder_id": str(folder.id),
                "folder_name": folder.name,
                "explanation": request.explanation,
                "submitted_at": request.submitted_at.isoformat(),
            }
            for request, folder, project in delay_rows
        ]

    status_counts = {
        status: sum(1 for project in project_rows if project.status == status)
        for status in ("DRAFT", "ACTIVE", "ON_HOLD", "COMPLETED", "CANCELLED")
    }
    return {
        "user_id": str(user.id),
        "is_admin": is_admin,
        "project_count": len(project_rows),
        "project_status_counts": status_counts,
        "projects": projects_payload,
        "assigned_work": assigned_work,
        "overdue_work": overdue_work,
        "upcoming_work": upcoming_work,
        "pending_membership_requests": pending_membership_requests,
        "pending_delay_requests": pending_delay_requests,
        "counts": {
            "assigned_folders": len(assigned_work),
            "overdue_folders": len(overdue_work),
            "upcoming_deadlines": len(upcoming_work),
            "pending_membership_requests": len(pending_membership_requests),
            "pending_delay_requests": len(pending_delay_requests),
        },
    }
