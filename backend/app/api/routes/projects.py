"""Project creation, membership, work allocation, and activation endpoints."""

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.api.dependencies.authorization import require_system_roles
from app.api.routes.auth import get_current_user
from app.core.config import settings
from app.db.dependencies import get_db
from app.models.document import Document, DocumentRestoreAudit, DocumentVersion
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    FolderDelayRequest,
    FolderProgressAudit,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectLifecycleAudit,
    ProjectMember,
    ProjectMemberRequest,
    ProjectRoleAssignment,
    ProjectTemplate,
    ScheduleDependency,
    TemplateVersion,
    TemplateWorkRole,
)
from app.schemas.project import (
    DocumentDelete,
    DocumentRename,
    DocumentRestore,
    FolderAssignmentCreate,
    FolderAssignmentResponse,
    FolderAssignmentRevoke,
    FolderDelayRequestCreate,
    FolderDelayRequestDecision,
    FolderDelayRequestReject,
    FolderDelayRequestResponse,
    FolderProgressAuditResponse,
    FolderProgressResponse,
    FolderProgressUpdate,
    MemberFolderCreate,
    MemberFolderRename,
    ProjectCancellation,
    ProjectCoordinatorAssignmentResponse,
    ProjectCoordinatorReplace,
    ProjectCreate,
    ProjectFolderResponse,
    ProjectLifecycleAuditResponse,
    ProjectMemberCreate,
    ProjectMemberRemove,
    ProjectMemberRequestCreate,
    ProjectMemberRequestDecision,
    ProjectMemberRequestResponse,
    ProjectMemberResponse,
    ProjectReopen,
    ProjectResponse,
    ProjectRoleAssignmentCreate,
    ProjectRoleAssignmentResponse,
    ProjectScheduleUpdate,
    ProjectUserSearchResult,
)
from app.services.notifications import create_notification
from app.services.project_progress import (
    calculate_official_descendant_leaf_progress,
    calculate_project_progress,
)
from app.services.project_schedule import ScheduleCalculationError, calculate_folder_schedule
from app.services.project_setup import (
    ProjectSetupError,
    activate_project,
    instantiate_project_template,
    synchronize_role_folder_assignments,
)
from app.services.storage import LocalFileStorage
from app.services.upload_validation import UploadCandidate, UploadPolicy, validate_upload_batch

router = APIRouter(prefix="/projects", tags=["projects"])
logger = logging.getLogger(__name__)

def _folder_has_deleted_ancestor(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID
) -> bool:
    """Return whether a folder or any parent in its hierarchy is soft-deleted."""
    ancestors = select(ProjectFolder.id, ProjectFolder.parent_folder_id).where(
        ProjectFolder.id == folder_id,
        ProjectFolder.project_id == project_id,
    ).cte(name="member_folder_ancestors", recursive=True)
    ancestors = ancestors.union(
        select(ProjectFolder.id, ProjectFolder.parent_folder_id)
        .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
        .where(ProjectFolder.project_id == project_id)
    )
    return db.scalar(
        select(ProjectFolder.id)
        .join(ancestors, ancestors.c.id == ProjectFolder.id)
        .where(ProjectFolder.deleted_at.is_not(None))
        .limit(1)
    ) is not None


def _member_folder_access(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID, user: User
) -> tuple[Project, ProjectMember, ProjectFolder]:
    project = db.get(Project, project_id)
    folder = db.scalar(
        select(ProjectFolder)
        .where(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project_id,
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    )
    member = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user.id,
            ProjectMember.status == "ACTIVE",
        )
    )
    if (
        project is None
        or folder is None
        or member is None
    ):
        raise HTTPException(status_code=404, detail="Folder not found")

    if _folder_has_deleted_ancestor(db, project_id, folder.id):
        raise HTTPException(status_code=404, detail="Folder not found")

    ancestors = select(ProjectFolder.id, ProjectFolder.parent_folder_id).where(
        ProjectFolder.id == folder.id,
        ProjectFolder.project_id == project_id,
    ).cte(name="member_folder_ancestors", recursive=True)
    ancestors = ancestors.union(
        select(ProjectFolder.id, ProjectFolder.parent_folder_id)
        .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
        .where(ProjectFolder.project_id == project_id)
    )
    assignment = db.scalar(
        select(FolderAssignment.id)
        .join(ancestors, ancestors.c.id == FolderAssignment.project_folder_id)
        .where(
            FolderAssignment.project_id == project_id,
            FolderAssignment.project_member_id == member.id,
            FolderAssignment.status == "ACTIVE",
        )
        .limit(1)
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    return project, member, folder



def _lock_project_for_member_write(db: Session, project_id: uuid.UUID) -> Project:
    """Serialize member writes with lifecycle transitions and refresh the locked row."""
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _overdue_schedule_for_scope(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID
) -> FolderSchedule | None:
    """Find overdue incomplete official folders in this folder's inherited access scope."""
    ancestors = select(
        ProjectFolder.id, ProjectFolder.parent_folder_id
    ).where(
        ProjectFolder.id == folder_id,
        ProjectFolder.project_id == project_id,
        ProjectFolder.deleted_at.is_(None),
    ).cte(name="overdue_folder_ancestors", recursive=True)
    ancestors = ancestors.union(
        select(ProjectFolder.id, ProjectFolder.parent_folder_id)
        .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
        .where(
            ProjectFolder.project_id == project_id,
            ProjectFolder.deleted_at.is_(None),
        )
    )
    ancestor_ids = set(db.scalars(select(ancestors.c.id)).all())
    if not ancestor_ids:
        return None

    official_folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project_id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project_id)
    ).all()
    schedule_by_folder = {item.project_folder_id: item for item in schedules}
    children_by_folder: dict[uuid.UUID, list[uuid.UUID]] = {}
    for item in official_folders:
        if item.parent_folder_id is not None:
            children_by_folder.setdefault(item.parent_folder_id, []).append(item.id)

    today = datetime.now(UTC).date()
    overdue: list[FolderSchedule] = []
    for folder in official_folders:
        if folder.id not in ancestor_ids:
            continue
        schedule = schedule_by_folder.get(folder.id)
        if schedule is None or schedule.planned_end_date >= today:
            continue
        if children_by_folder.get(folder.id):
            try:
                percentage = calculate_official_descendant_leaf_progress(
                    folder.id, official_folders, schedules
                )
            except ValueError:
                percentage = 0
        else:
            percentage = schedule.progress_percentage
        if percentage < 100:
            overdue.append(schedule)

    return min(
        overdue,
        key=lambda item: (item.planned_end_date, str(item.project_folder_id)),
        default=None,
    )


def _ensure_folder_not_overdue(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID
) -> None:
    overdue = _overdue_schedule_for_scope(db, project_id, folder_id)
    if overdue is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Member work is locked because an official folder is overdue. "
                "Its Key Person may submit a delay request."
            ),
        )


def _is_folder_key_person(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID, member_id: uuid.UUID
) -> bool:
    return db.scalar(
        select(FolderAssignment.id).where(
            FolderAssignment.project_id == project_id,
            FolderAssignment.project_folder_id == folder_id,
            FolderAssignment.project_member_id == member_id,
            FolderAssignment.status == "ACTIVE",
            FolderAssignment.is_key_person.is_(True),
        )
    ) is not None

def _folder_response(folder: ProjectFolder) -> ProjectFolderResponse:
    return ProjectFolderResponse(
        id=str(folder.id),
        project_id=str(folder.project_id),
        parent_folder_id=str(folder.parent_folder_id) if folder.parent_folder_id else None,
        name=folder.name,
        folder_source=folder.folder_source,
        created_by=str(folder.created_by) if folder.created_by else None,
    )



def _has_role(db: Session, user_id: uuid.UUID, code: str) -> bool:
    return db.scalar(
        select(UserSystemRole.user_id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id == user_id, SystemRole.code == code)
        .limit(1)
    ) is not None


def _coordinator_project(db: Session, project_id: uuid.UUID, user: User) -> Project:
    project = db.scalar(
        select(Project)
        .join(
            ProjectCoordinatorAssignment,
            ProjectCoordinatorAssignment.project_id == Project.id,
        )
        .where(
            Project.id == project_id,
            ProjectCoordinatorAssignment.coordinator_user_id == user.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
        .with_for_update()
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _lifecycle_project(db: Session, project_id: uuid.UUID, user: User) -> Project:
    """Allow the assigned Coordinator or an Admin to manage project lifecycle."""
    project = db.scalar(
        select(Project).where(Project.id == project_id).with_for_update()
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if _has_role(db, user.id, "ADMIN"):
        return project
    assignment = db.scalar(
        select(ProjectCoordinatorAssignment.id).where(
            ProjectCoordinatorAssignment.project_id == project_id,
            ProjectCoordinatorAssignment.coordinator_user_id == user.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _record_project_lifecycle(
    db: Session,
    project: Project,
    from_status: str,
    actor_user_id: uuid.UUID,
    reason: str | None = None,
) -> ProjectLifecycleAudit:
    audit = ProjectLifecycleAudit(
        project_id=project.id,
        from_status=from_status,
        to_status=project.status,
        actor_user_id=actor_user_id,
        reason=reason,
        occurred_at=datetime.now(UTC),
    )
    db.add(audit)
    db.flush()
    return audit


def _notify_user(
    db: Session,
    *,
    recipient_user_id: uuid.UUID,
    event_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
    project_id: uuid.UUID,
    reference_type: str = "project",
    reference_id: uuid.UUID | None = None,
) -> None:
    target_id = reference_id or project_id
    create_notification(
        db,
        recipient_user_id=recipient_user_id,
        event_type=event_type,
        title=title,
        message=message,
        deduplication_key=f"{event_id}:{event_type}:{reference_type}:{target_id}:{recipient_user_id}",
        project_id=project_id,
        reference_type=reference_type,
        reference_id=target_id,
    )


def _notify_project_members(
    db: Session,
    project_id: uuid.UUID,
    *,
    event_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
) -> None:
    recipients = db.scalars(
        select(ProjectMember.user_id)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.status == "ACTIVE",
            User.is_active.is_(True),
        )
        .distinct()
    ).all()
    for recipient_id in recipients:
        _notify_user(
            db, recipient_user_id=recipient_id, event_id=event_id,
            event_type=event_type, title=title, message=message, project_id=project_id,
        )


def _notify_project_coordinator(
    db: Session,
    project_id: uuid.UUID,
    *,
    event_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
    reference_type: str = "project",
    reference_id: uuid.UUID | None = None,
) -> None:
    recipient_id = db.scalar(
        select(ProjectCoordinatorAssignment.coordinator_user_id).where(
            ProjectCoordinatorAssignment.project_id == project_id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    )
    if recipient_id is not None:
        _notify_user(
            db, recipient_user_id=recipient_id, event_id=event_id,
            event_type=event_type, title=title, message=message,
            project_id=project_id, reference_type=reference_type, reference_id=reference_id,
        )


def _project_response(db: Session, project: Project) -> ProjectResponse:
    coordinator_id = db.scalar(
        select(ProjectCoordinatorAssignment.coordinator_user_id).where(
            ProjectCoordinatorAssignment.project_id == project.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    )
    progress_percentage = None
    if project.status != "DRAFT":
        folders = db.scalars(
            select(ProjectFolder).where(
                ProjectFolder.project_id == project.id,
                ProjectFolder.folder_source == "TEMPLATE",
                ProjectFolder.deleted_at.is_(None),
            )
        ).all()
        schedules = db.scalars(
            select(FolderSchedule).where(
                FolderSchedule.project_id == project.id,
                FolderSchedule.folder_source == "TEMPLATE",
            )
        ).all()
        if schedules and all(
            item.baseline_duration_days is not None
            and item.baseline_duration_days > 0
            for item in schedules
        ):
            progress_percentage = calculate_project_progress(folders, schedules)
    return ProjectResponse(
        id=str(project.id),
        project_code=project.project_code,
        name=project.name,
        description=project.description,
        template_version_id=str(project.template_version_id),
        start_date=project.start_date,
        calculated_end_date=project.calculated_end_date,
        status=project.status,
        coordinator_user_id=str(coordinator_id) if coordinator_id else None,
        progress_percentage=progress_percentage,
    )


def _member_response(member: ProjectMember, db: Session) -> ProjectMemberResponse:
    member_user = db.get(User, member.user_id)
    return ProjectMemberResponse(
        id=str(member.id),
        project_id=str(member.project_id),
        user_id=str(member.user_id),
        full_name=member_user.full_name if member_user else "Unknown user",
        email=member_user.email if member_user else "",
        status=member.status,
        removal_reason=member.removal_reason,
    )


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_system_roles("ADMIN"))],
)
def create_project(
    body: ProjectCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    try:
        version_id = uuid.UUID(body.template_version_id)
        coordinator_id = uuid.UUID(body.coordinator_user_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid template or Coordinator ID") from None

    version = db.get(TemplateVersion, version_id)
    if version is None or version.status != "PUBLISHED":
        raise HTTPException(status_code=422, detail="A published template version is required")
    template = db.get(ProjectTemplate, version.template_id)
    if template is None or not template.is_active:
        raise HTTPException(status_code=422, detail="The selected project template is inactive")

    coordinator = db.scalar(select(User).where(User.id == coordinator_id).with_for_update())
    if (
        coordinator is None
        or not coordinator.is_active
    ):
        raise HTTPException(
            status_code=422,
            detail="Coordinator must be an active organization user",
        )
    if db.scalar(select(Project.id).where(Project.project_code == body.project_code)):
        raise HTTPException(status_code=409, detail="Project code already exists")

    try:
        initial_member_ids = [uuid.UUID(value) for value in body.initial_member_user_ids]
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid initial project member ID") from None
    if len(initial_member_ids) != len(set(initial_member_ids)):
        raise HTTPException(status_code=422, detail="Initial project members must be unique")
    if coordinator_id in initial_member_ids:
        raise HTTPException(status_code=422, detail="The Coordinator cannot also be selected as an initial project member")
    if initial_member_ids:
        active_users = db.scalars(
            select(User).where(User.id.in_(initial_member_ids), User.is_active.is_(True))
        ).all()
        if len(active_users) != len(initial_member_ids):
            raise HTTPException(status_code=422, detail="Every initial project member must be an active organization user")

    project = Project(
        project_code=body.project_code.strip(),
        name=body.name.strip(),
        description=body.description,
        template_version_id=version.id,
        start_date=body.start_date,
        status="DRAFT",
        created_by=user.id,
    )
    db.add(project)
    try:
        db.flush()
        coordinator_assignment = ProjectCoordinatorAssignment(
            project_id=project.id,
            coordinator_user_id=coordinator.id,
            assigned_by=user.id,
            is_active=True,
        )
        db.add(coordinator_assignment)
        db.add_all(
            ProjectMember(
                project_id=project.id,
                user_id=member_user_id,
                status="ACTIVE",
                created_by=user.id,
            )
            for member_user_id in initial_member_ids
        )
        db.flush()
        _notify_user(
            db, recipient_user_id=coordinator.id, event_id=coordinator_assignment.id,
            event_type="PROJECT_COORDINATOR_ASSIGNED", title="Project assigned",
            message=f"{project.name} has been created and is ready for your setup. Configure work-role assignments, folder schedules, dependencies and Key Persons before activating the project.",
            project_id=project.id,
        )
        instantiate_project_template(db, project.id)
        db.commit()
    except ProjectSetupError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be created due to a conflict") from None
    db.refresh(project)
    return _project_response(db, project)


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectResponse]:
    if _has_role(db, user.id, "ADMIN"):
        projects = db.scalars(select(Project).order_by(Project.created_at.desc())).all()
    else:
        visibility_filters = [
            Project.id.in_(select(ProjectCoordinatorAssignment.project_id).where(
                ProjectCoordinatorAssignment.coordinator_user_id == user.id,
                ProjectCoordinatorAssignment.is_active.is_(True),
            )),
            # Former members retain project discovery so they can view metadata
            # and submit a rejoin request. Folder access still requires ACTIVE.
            Project.id.in_(select(ProjectMember.project_id).where(
                ProjectMember.user_id == user.id,
            )),
        ]
        projects = db.scalars(
            select(Project).where(or_(*visibility_filters)).order_by(Project.created_at.desc())
        ).all()
    return [_project_response(db, project) for project in projects]


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if _has_role(db, user.id, "ADMIN"):
        return _project_response(db, project)
    coordinator_access = db.scalar(
        select(ProjectCoordinatorAssignment.id).where(
            ProjectCoordinatorAssignment.project_id == project.id,
            ProjectCoordinatorAssignment.coordinator_user_id == user.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    ) is not None
    member_access = db.scalar(
        select(ProjectMember.id).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
        )
    ) is not None
    if not coordinator_access and not member_access:
        raise HTTPException(status_code=404, detail="Project not found")
    return _project_response(db, project)


@router.put(
    "/{project_id}/coordinator",
    response_model=ProjectCoordinatorAssignmentResponse,
    dependencies=[Depends(require_system_roles("ADMIN"))],
)
def replace_project_coordinator(
    project_id: uuid.UUID,
    body: ProjectCoordinatorReplace,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectCoordinatorAssignmentResponse:
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status not in {"DRAFT", "ACTIVE", "ON_HOLD"}:
        raise HTTPException(status_code=409, detail="Coordinator cannot be changed for a closed project")
    try:
        coordinator_id = uuid.UUID(body.coordinator_user_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid Coordinator ID") from None
    replacement_user = db.scalar(select(User).where(User.id == coordinator_id).with_for_update())
    if (
        replacement_user is None
        or not replacement_user.is_active
    ):
        raise HTTPException(
            status_code=422,
            detail="Replacement must be an active organization user",
        )
    current = db.scalar(
        select(ProjectCoordinatorAssignment).where(
            ProjectCoordinatorAssignment.project_id == project.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    )
    if current is None:
        raise HTTPException(status_code=409, detail="Project has no active Coordinator assignment")
    if current.coordinator_user_id == coordinator_id:
        raise HTTPException(status_code=409, detail="Selected user is already the project Coordinator")

    now = datetime.now(UTC)
    current.is_active = False
    current.ended_at = now
    current.reason = body.reason
    db.flush()
    replacement = ProjectCoordinatorAssignment(
        project_id=project.id,
        coordinator_user_id=coordinator_id,
        assigned_by=user.id,
        is_active=True,
    )
    db.add(replacement)
    db.flush()
    _notify_user(
        db, recipient_user_id=coordinator_id, event_id=replacement.id,
        event_type="PROJECT_COORDINATOR_ASSIGNED", title="Project assigned",
        message=f"You have been assigned as Coordinator for {project.name}.",
        project_id=project.id,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Coordinator changed concurrently") from None
    db.refresh(replacement)
    return ProjectCoordinatorAssignmentResponse(
        id=str(replacement.id),
        project_id=str(replacement.project_id),
        coordinator_user_id=str(replacement.coordinator_user_id),
        assigned_by=str(replacement.assigned_by) if replacement.assigned_by else None,
        assigned_at=replacement.assigned_at,
        ended_at=replacement.ended_at,
        reason=replacement.reason,
        is_active=replacement.is_active,
    )


@router.get(
    "/{project_id}/coordinator/history",
    response_model=list[ProjectCoordinatorAssignmentResponse],
    dependencies=[Depends(require_system_roles("ADMIN"))],
)
def list_project_coordinator_history(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectCoordinatorAssignmentResponse]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    assignments = db.scalars(
        select(ProjectCoordinatorAssignment)
        .where(ProjectCoordinatorAssignment.project_id == project.id)
        .order_by(ProjectCoordinatorAssignment.assigned_at, ProjectCoordinatorAssignment.id)
    ).all()
    return [
        ProjectCoordinatorAssignmentResponse(
            id=str(item.id),
            project_id=str(item.project_id),
            coordinator_user_id=str(item.coordinator_user_id),
            assigned_by=str(item.assigned_by) if item.assigned_by else None,
            assigned_at=item.assigned_at,
            ended_at=item.ended_at,
            reason=item.reason,
            is_active=item.is_active,
        )
        for item in assignments
    ]


def _member_request_response(request: ProjectMemberRequest, member: ProjectMember) -> ProjectMemberRequestResponse:
    return ProjectMemberRequestResponse(
        id=str(request.id),
        project_id=str(request.project_id),
        project_member_id=str(request.project_member_id),
        user_id=str(member.user_id),
        request_type=request.request_type,
        reason=request.reason,
        status=request.status,
        reviewed_by=str(request.reviewed_by) if request.reviewed_by else None,
        review_note=request.review_note,
        created_at=request.created_at,
        reviewed_at=request.reviewed_at,
        withdrawn_at=request.withdrawn_at,
    )


def _create_membership_request(
    *,
    project_id: uuid.UUID,
    request_type: str,
    body: ProjectMemberRequestCreate,
    user: User,
    db: Session,
) -> ProjectMemberRequestResponse:
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if request_type == "LEAVE":
        if project.status not in {"DRAFT", "ACTIVE"}:
            raise HTTPException(status_code=409, detail="Leave requests are unavailable in the current project state")
        member = db.scalar(select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
            ProjectMember.status == "ACTIVE",
        ).with_for_update())
        if member is None:
            raise HTTPException(status_code=404, detail="Active project membership not found")
    else:
        if project.status not in {"ACTIVE", "ON_HOLD"}:
            raise HTTPException(status_code=409, detail="Rejoin requests require an active or on-hold project")
        active_membership = db.scalar(select(ProjectMember.id).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
            ProjectMember.status == "ACTIVE",
        ).limit(1).with_for_update())
        if active_membership is not None:
            raise HTTPException(status_code=409, detail="User is already an active project member")
        member = db.scalar(select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
        ).order_by(ProjectMember.joined_at.desc(), ProjectMember.created_at.desc(), ProjectMember.id.desc()).limit(1).with_for_update())
        if member is None or member.status == "ACTIVE":
            raise HTTPException(status_code=409, detail="No previous inactive membership is available to rejoin")
        if not user.is_active:
            raise HTTPException(status_code=422, detail="Rejoining requires an active organization user")
    pending = db.scalar(select(ProjectMemberRequest.id).where(
        ProjectMemberRequest.project_member_id == member.id,
        ProjectMemberRequest.status == "PENDING",
    ).limit(1))
    if pending is not None:
        raise HTTPException(status_code=409, detail="A membership request is already pending")
    request = ProjectMemberRequest(
        project_id=project.id,
        project_member_id=member.id,
        request_type=request_type,
        reason=body.reason,
        status="PENDING",
    )
    db.add(request)
    db.flush()
    event_type = "PROJECT_MEMBER_LEAVE_REQUESTED" if request_type == "LEAVE" else "PROJECT_MEMBER_REJOIN_REQUESTED"
    _notify_project_coordinator(
        db, project.id, event_id=request.id, event_type=event_type,
        title="Membership request needs review",
        message=f"{user.full_name} requested to {'leave' if request_type == 'LEAVE' else 'rejoin'} {project.name}.",
        reference_type="membership_request", reference_id=request.id,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A membership request is already pending") from None
    db.refresh(request)
    return _member_request_response(request, member)


@router.post(
    "/{project_id}/members/me/leave-requests",
    response_model=ProjectMemberRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_project_leave(
    project_id: uuid.UUID,
    body: ProjectMemberRequestCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberRequestResponse:
    return _create_membership_request(
        project_id=project_id, request_type="LEAVE", body=body, user=user, db=db
    )


@router.post(
    "/{project_id}/members/me/rejoin-requests",
    response_model=ProjectMemberRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_project_rejoin(
    project_id: uuid.UUID,
    body: ProjectMemberRequestCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberRequestResponse:
    return _create_membership_request(
        project_id=project_id, request_type="REJOIN", body=body, user=user, db=db
    )


@router.get(
    "/{project_id}/membership-requests",
    response_model=list[ProjectMemberRequestResponse],
)
def list_project_membership_requests(
    project_id: uuid.UUID,
    request_status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectMemberRequestResponse]:
    project = _coordinator_project(db, project_id, user)
    if request_status is not None and request_status not in {"PENDING", "APPROVED", "REJECTED", "WITHDRAWN"}:
        raise HTTPException(status_code=422, detail="Invalid membership request status")
    statement = (
        select(ProjectMemberRequest, ProjectMember)
        .join(ProjectMember, ProjectMember.id == ProjectMemberRequest.project_member_id)
        .where(ProjectMemberRequest.project_id == project.id)
        .order_by(ProjectMemberRequest.created_at.desc(), ProjectMemberRequest.id)
    )
    if request_status:
        statement = statement.where(ProjectMemberRequest.status == request_status)
    return [
        _member_request_response(request, member)
        for request, member in db.execute(statement).all()
    ]


@router.get(
    "/{project_id}/members/me",
    response_model=ProjectMemberResponse,
)
def get_my_project_membership(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberResponse:
    """Return the current user's latest membership cycle, including inactive history."""
    member = db.scalar(
        select(ProjectMember)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user.id,
        )
        .order_by(
            ProjectMember.joined_at.desc(),
            ProjectMember.created_at.desc(),
            ProjectMember.id.desc(),
        )
        .limit(1)
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Project membership not found")
    return _member_response(member, db)


@router.get(
    "/{project_id}/members/me/membership-requests",
    response_model=list[ProjectMemberRequestResponse],
)
def list_my_membership_requests(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectMemberRequestResponse]:
    member_rows = db.scalars(select(ProjectMember).where(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user.id,
    )).all()
    if not member_rows:
        raise HTTPException(status_code=404, detail="Project membership history not found")
    member_ids = [item.id for item in member_rows]
    requests = db.scalars(select(ProjectMemberRequest).where(
        ProjectMemberRequest.project_id == project_id,
        ProjectMemberRequest.project_member_id.in_(member_ids),
    ).order_by(ProjectMemberRequest.created_at.desc(), ProjectMemberRequest.id)).all()
    member_by_id = {item.id: item for item in member_rows}
    return [_member_request_response(item, member_by_id[item.project_member_id]) for item in requests]


@router.post(
    "/{project_id}/membership-requests/{request_id}/withdraw",
    response_model=ProjectMemberRequestResponse,
)
def withdraw_membership_request(
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberRequestResponse:
    request = db.scalar(select(ProjectMemberRequest).where(
        ProjectMemberRequest.id == request_id,
        ProjectMemberRequest.project_id == project_id,
    ).with_for_update())
    if request is None:
        raise HTTPException(status_code=404, detail="Membership request not found")
    member = db.get(ProjectMember, request.project_member_id)
    if member is None or member.user_id != user.id:
        raise HTTPException(status_code=404, detail="Membership request not found")
    if request.status != "PENDING":
        raise HTTPException(status_code=409, detail="Only pending requests can be withdrawn")
    now = datetime.now(UTC)
    request.status = "WITHDRAWN"
    request.withdrawn_at = now
    project = db.get(Project, project_id)
    _notify_project_coordinator(
        db, project_id, event_id=request.id, event_type="PROJECT_MEMBER_REQUEST_WITHDRAWN",
        title="Membership request withdrawn",
        message=f"{user.full_name} withdrew their {request.request_type.lower()} request for {project.name}.",
        reference_type="membership_request", reference_id=request.id,
    )
    db.commit()
    db.refresh(request)
    return _member_request_response(request, member)


@router.post(
    "/{project_id}/membership-requests/{request_id}/decision",
    response_model=ProjectMemberRequestResponse,
)
def decide_membership_request(
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ProjectMemberRequestDecision,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberRequestResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE", "ON_HOLD"}:
        raise HTTPException(status_code=409, detail="Membership requests cannot be decided in the current project state")
    request = db.scalar(select(ProjectMemberRequest).where(
        ProjectMemberRequest.id == request_id,
        ProjectMemberRequest.project_id == project.id,
        ProjectMemberRequest.status == "PENDING",
    ).with_for_update())
    if request is None:
        raise HTTPException(status_code=404, detail="Pending membership request not found")
    member = db.scalar(select(ProjectMember).where(
        ProjectMember.id == request.project_member_id,
        ProjectMember.project_id == project.id,
    ).with_for_update())
    if member is None:
        raise HTTPException(status_code=409, detail="Membership history record is unavailable")
    now = datetime.now(UTC)
    if body.decision == "REJECT":
        if not body.review_note:
            raise HTTPException(status_code=422, detail="A review note is required when rejecting a request")
        request.status = "REJECTED"
        request.review_note = body.review_note
        request.reviewed_by = user.id
        request.reviewed_at = now
        event_type = (
            "PROJECT_MEMBER_LEAVE_REJECTED" if request.request_type == "LEAVE"
            else "PROJECT_MEMBER_REJOIN_REJECTED"
        )
        title = "Membership request rejected"
        message = f"Your request to {'leave' if request.request_type == 'LEAVE' else 'rejoin'} {project.name} was rejected."
    elif request.request_type == "LEAVE":
        if member.status != "ACTIVE":
            raise HTTPException(status_code=409, detail="The membership is no longer active")
        assignments = db.scalars(select(FolderAssignment).where(
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_member_id == member.id,
            FolderAssignment.status == "ACTIVE",
        ).with_for_update()).all()
        key_person_assignments = [item for item in assignments if item.is_key_person]
        replacements: dict[uuid.UUID, FolderAssignment] = {}
        try:
            for folder_key, replacement_member_key in body.key_person_replacements.items():
                folder_uuid = uuid.UUID(folder_key)
                replacement_member_uuid = uuid.UUID(replacement_member_key)
                replacement = db.scalar(
                    select(FolderAssignment)
                    .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
                    .join(User, User.id == ProjectMember.user_id)
                    .where(
                        FolderAssignment.project_id == project.id,
                        FolderAssignment.project_folder_id == folder_uuid,
                        FolderAssignment.project_member_id == replacement_member_uuid,
                        FolderAssignment.status == "ACTIVE",
                        FolderAssignment.is_key_person.is_(False),
                        ProjectMember.status == "ACTIVE",
                        User.is_active.is_(True),
                    ).with_for_update()
                )
                if replacement is None:
                    raise HTTPException(status_code=422, detail="Each replacement must be an active direct assignee of that folder")
                replacements[folder_uuid] = replacement
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid folder or replacement member ID") from None
        required_folder_ids = {item.project_folder_id for item in key_person_assignments}
        if set(replacements) != required_folder_ids:
            raise HTTPException(
                status_code=409,
                detail="Appoint a replacement Key Person for every folder before approving this leave request",
            )
        for assignment in key_person_assignments:
            assignment.is_key_person = False
        db.flush()
        for replacement in replacements.values():
            replacement.is_key_person = True
        for assignment in assignments:
            assignment.status = "REVOKED"
            assignment.ended_at = now
        role_assignments = db.scalars(select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_id == project.id,
            ProjectRoleAssignment.project_member_id == member.id,
            ProjectRoleAssignment.status == "ACTIVE",
        ).with_for_update()).all()
        for assignment in role_assignments:
            assignment.status = "ENDED"
            assignment.ended_at = now
        member.status = "LEFT"
        member.left_at = now
        member.removal_reason = request.reason
        request.status = "APPROVED"
        request.reviewed_by = user.id
        request.reviewed_at = now
        event_type = "PROJECT_MEMBER_LEAVE_APPROVED"
        title = "Leave request approved"
        message = f"Your membership in {project.name} has ended."
    else:
        if project.status not in {"ACTIVE", "ON_HOLD"}:
            raise HTTPException(status_code=409, detail="Rejoin approval requires an active or on-hold project")
        if member.status == "ACTIVE":
            raise HTTPException(status_code=409, detail="User is already an active project member")
        target = db.scalar(select(User).where(User.id == member.user_id).with_for_update())
        if target is None or not target.is_active:
            raise HTTPException(status_code=409, detail="User is no longer eligible to rejoin this project")
        active_membership = db.scalar(select(ProjectMember.id).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == target.id,
            ProjectMember.status == "ACTIVE",
        ).limit(1))
        if active_membership is not None:
            raise HTTPException(status_code=409, detail="User already has an active project membership")
        new_member = ProjectMember(
            project_id=project.id,
            user_id=target.id,
            status="ACTIVE",
            created_by=user.id,
        )
        db.add(new_member)
        db.flush()
        request.status = "APPROVED"
        request.reviewed_by = user.id
        request.reviewed_at = now
        event_type = "PROJECT_MEMBER_REJOIN_APPROVED"
        title = "Rejoin request approved"
        message = f"Your request to rejoin {project.name} was approved. The Coordinator will assign your new work roles and folders."
    _notify_user(
        db, recipient_user_id=member.user_id, event_id=request.id,
        event_type=event_type, title=title, message=message,
        project_id=project.id, reference_type="membership_request", reference_id=request.id,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Membership request changed concurrently") from None
    db.refresh(request)
    return _member_request_response(request, member)


@router.get(
    "/{project_id}/members/search",
    response_model=list[ProjectUserSearchResult],
)
def search_project_member_candidates(
    project_id: uuid.UUID,
    q: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectUserSearchResult]:
    """Search active organization users eligible to join the project."""
    if _has_role(db, user.id, "ADMIN"):
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
    else:
        project = _coordinator_project(db, project_id, user)
    search_term = q.strip()
    if len(search_term) < 2:
        return []

    active_member_ids = select(ProjectMember.user_id).where(
        ProjectMember.project_id == project.id,
        ProjectMember.status == "ACTIVE",
    )
    candidates = db.scalars(
        select(User)
        .where(
            User.is_active.is_(True),
            ~User.id.in_(active_member_ids),
            or_(
                User.full_name.ilike(f"%{search_term}%"),
                User.email.ilike(f"%{search_term}%"),
            ),
        )
        .distinct()
        .order_by(User.full_name, User.email)
        .limit(20)
    ).all()
    return [
        ProjectUserSearchResult(
            id=str(candidate.id),
            full_name=candidate.full_name,
            email=candidate.email,
        )
        for candidate in candidates
    ]


@router.get("/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectMemberResponse]:
    if _has_role(db, user.id, "ADMIN"):
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
    else:
        project = _coordinator_project(db, project_id, user)
    members = db.scalars(
        select(ProjectMember)
        .where(ProjectMember.project_id == project.id, ProjectMember.status == "ACTIVE")
        .order_by(ProjectMember.joined_at, ProjectMember.id)
    ).all()
    return [_member_response(member, db) for member in members]

@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_project_member(
    project_id: uuid.UUID,
    body: ProjectMemberCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberResponse:
    if _has_role(db, user.id, "ADMIN"):
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
    else:
        project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status_code=409, detail="Project does not accept membership changes")
    try:
        target_user_id = uuid.UUID(body.user_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid user ID") from None
    # Serialize membership creation against user deactivation and system-role changes.
    target = db.scalar(select(User).where(User.id == target_user_id).with_for_update())
    if (
        target is None
        or not target.is_active
    ):
        raise HTTPException(
            status_code=422,
            detail="Project members must be active organization users",
        )
    existing = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == target.id,
            ProjectMember.status == "ACTIVE",
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="User is already an active project member")
    member = ProjectMember(
        project_id=project.id,
        user_id=target.id,
        status="ACTIVE",
        created_by=user.id,
    )
    db.add(member)
    db.flush()
    _notify_user(
        db, recipient_user_id=target.id, event_id=member.id,
        event_type="PROJECT_MEMBER_ADDED", title="Added to project",
        message=f"You have been added to {project.name}.", project_id=project.id,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Membership already exists") from None
    db.refresh(member)
    return _member_response(member, db)


@router.get(
    "/{project_id}/members/history",
    response_model=list[ProjectMemberResponse],
)
def list_project_member_history(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectMemberResponse]:
    project = _coordinator_project(db, project_id, user)
    members = db.scalars(
        select(ProjectMember)
        .where(ProjectMember.project_id == project.id)
        .order_by(ProjectMember.joined_at, ProjectMember.id)
    ).all()
    return [_member_response(member, db) for member in members]


@router.post(
    "/{project_id}/members/{member_id}/remove",
    response_model=ProjectMemberResponse,
)
def remove_project_member(
    project_id: uuid.UUID,
    member_id: uuid.UUID,
    body: ProjectMemberRemove,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectMemberResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status_code=409, detail="Project does not allow membership changes")

    member = db.scalar(
        select(ProjectMember)
        .where(
            ProjectMember.id == member_id,
            ProjectMember.project_id == project.id,
            ProjectMember.status == "ACTIVE",
        )
        .with_for_update()
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Active project member not found")

    assignments = db.scalars(
        select(FolderAssignment).where(
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_member_id == member.id,
            FolderAssignment.status == "ACTIVE",
        )
        .with_for_update()
    ).all()
    key_person_assignments = [item for item in assignments if item.is_key_person]

    replacements: dict[uuid.UUID, FolderAssignment] = {}
    try:
        for folder_key, replacement_member_key in body.key_person_replacements.items():
            folder_uuid = uuid.UUID(folder_key)
            replacement_member_uuid = uuid.UUID(replacement_member_key)
            replacement = db.scalar(
                select(FolderAssignment)
                .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
                .join(User, User.id == ProjectMember.user_id)
                .where(
                    FolderAssignment.project_id == project.id,
                    FolderAssignment.project_folder_id == folder_uuid,
                    FolderAssignment.project_member_id == replacement_member_uuid,
                    FolderAssignment.status == "ACTIVE",
                    FolderAssignment.is_key_person.is_(False),
                    ProjectMember.status == "ACTIVE",
                    User.is_active.is_(True),
                )
                .with_for_update()
            )
            if replacement is None:
                raise HTTPException(
                    status_code=422,
                    detail="Each replacement must be an active direct assignee of that folder",
                )
            replacements[folder_uuid] = replacement
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid folder or replacement member ID") from None

    required_folder_ids = {item.project_folder_id for item in key_person_assignments}
    if set(replacements) != required_folder_ids:
        raise HTTPException(
            status_code=409,
            detail=(
                "A replacement Key Person is required for every folder where this member is "
                "the Key Person. Add another direct assignee first if necessary."
            ),
        )

    now = datetime.now(UTC)
    for assignment in key_person_assignments:
        assignment.is_key_person = False
    db.flush()

    for replacement in replacements.values():
        replacement.is_key_person = True

    for assignment in assignments:
        assignment.status = "REVOKED"
        assignment.ended_at = now

    role_assignments = db.scalars(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_id == project.id,
            ProjectRoleAssignment.project_member_id == member.id,
            ProjectRoleAssignment.status == "ACTIVE",
        )
        .with_for_update()
    ).all()
    for assignment in role_assignments:
        assignment.status = "ENDED"
        assignment.ended_at = now

    member.status = "REMOVED"
    member.left_at = now
    member.removal_reason = body.reason
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Membership removal conflicts with a concurrent assignment change",
        ) from None
    db.refresh(member)
    return _member_response(member, db)


@router.post(
    "/{project_id}/role-assignments",
    response_model=ProjectRoleAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_project_work_role(
    project_id: uuid.UUID,
    body: ProjectRoleAssignmentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRoleAssignmentResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Work roles can only be assigned during project setup")
    try:
        member_id = uuid.UUID(body.project_member_id)
        role_id = uuid.UUID(body.template_work_role_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid project member or work role ID") from None
    member = db.scalar(
        select(ProjectMember)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.id == member_id,
            ProjectMember.project_id == project.id,
            ProjectMember.status == "ACTIVE",
            User.is_active.is_(True),
        )
    )
    role = db.get(TemplateWorkRole, role_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Active project member not found")
    if role is None or role.template_version_id != project.template_version_id:
        raise HTTPException(status_code=404, detail="Template work role not found")
    assignment = db.scalar(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_id == project.id,
            ProjectRoleAssignment.project_member_id == member.id,
            ProjectRoleAssignment.template_work_role_id == role.id,
            ProjectRoleAssignment.status == "ACTIVE",
        )
    )
    if assignment:
        raise HTTPException(status_code=409, detail="Member already has this active work role")
    assignment = ProjectRoleAssignment(
        project_id=project.id,
        template_version_id=project.template_version_id,
        project_member_id=member.id,
        template_work_role_id=role.id,
        assigned_by=user.id,
        status="ACTIVE",
    )
    db.add(assignment)
    try:
        db.flush()
        synchronize_role_folder_assignments(db, project.id, user.id)
        db.commit()
    except (ProjectSetupError, IntegrityError) as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Work role assignment conflicts with project setup") from exc
    db.refresh(assignment)
    return ProjectRoleAssignmentResponse(
        id=str(assignment.id),
        project_id=str(assignment.project_id),
        project_member_id=str(assignment.project_member_id),
        template_work_role_id=str(assignment.template_work_role_id),
        status=assignment.status,
    )


@router.post(
    "/{project_id}/folders/{folder_id}/assignments",
    response_model=FolderAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_member_to_folder(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    body: FolderAssignmentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderAssignmentResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status_code=409, detail="Project does not accept assignment changes")
    folder = db.scalar(
        select(ProjectFolder)
        .where(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    try:
        member_id = uuid.UUID(body.project_member_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid project member ID") from None
    member = db.scalar(
        select(ProjectMember)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.id == member_id,
            ProjectMember.project_id == project.id,
            ProjectMember.status == "ACTIVE",
            User.is_active.is_(True),
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Active project member not found")
    duplicate = db.scalar(
        select(FolderAssignment.id).where(
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.project_member_id == member.id,
            FolderAssignment.status == "ACTIVE",
        )
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="Member is already assigned to this folder")
    has_assignee = db.scalar(
        select(FolderAssignment.id).where(
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.status == "ACTIVE",
        ).limit(1)
    )
    assignment = FolderAssignment(
        project_id=project.id,
        project_folder_id=folder.id,
        project_member_id=member.id,
        assigned_by=user.id,
        status="ACTIVE",
        is_key_person=has_assignee is None and folder.folder_source == "TEMPLATE",
    )
    db.add(assignment)
    db.flush()
    assigned_user_id = db.scalar(select(ProjectMember.user_id).where(ProjectMember.id == member.id))
    if assigned_user_id is not None:
        _notify_user(
            db, recipient_user_id=assigned_user_id, event_id=assignment.id,
            event_type="FOLDER_ASSIGNMENT_ADDED", title="Folder assigned",
            message=f'You have been assigned to "{folder.name}" in {project.name}.',
            project_id=project.id, reference_type="folder", reference_id=folder.id,
        )
        if assignment.is_key_person:
            _notify_user(
                db, recipient_user_id=assigned_user_id, event_id=assignment.id,
                event_type="KEY_PERSON_ASSIGNED", title="Key Person assigned",
                message=f'You are the Key Person for "{folder.name}".',
                project_id=project.id, reference_type="folder", reference_id=folder.id,
            )
        elif folder.folder_source == "TEMPLATE":
            current_key_person = db.scalar(
                select(FolderAssignment.id).where(
                    FolderAssignment.project_folder_id == folder.id,
                    FolderAssignment.status == "ACTIVE",
                    FolderAssignment.is_key_person.is_(True),
                )
            )
            if current_key_person is None:
                _notify_project_coordinator(
                    db, project.id, event_id=assignment.id,
                    event_type="KEY_PERSON_PENDING", title="Key Person selection needed",
                    message=f'Choose a Key Person for "{folder.name}".',
                    reference_type="folder", reference_id=folder.id,
                )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Folder assignment conflicts with an existing assignment") from None
    db.refresh(assignment)
    return FolderAssignmentResponse(
        id=str(assignment.id),
        project_id=str(assignment.project_id),
        project_folder_id=str(assignment.project_folder_id),
        project_member_id=str(assignment.project_member_id),
        is_key_person=assignment.is_key_person,
        status=assignment.status,
    )


@router.post(
    "/{project_id}/folders/{folder_id}/assignments/{assignment_id}/revoke",
    response_model=FolderAssignmentResponse,
)
def revoke_folder_assignment(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: FolderAssignmentRevoke,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderAssignmentResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status_code=409, detail="Project does not accept assignment changes")
    folder = db.scalar(
        select(ProjectFolder)
        .where(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    assignment = db.scalar(
        select(FolderAssignment)
        .where(
            FolderAssignment.id == assignment_id,
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.status == "ACTIVE",
        )
        .with_for_update()
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Active folder assignment not found")

    active_assignments = db.scalars(
        select(FolderAssignment)
        .where(
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.status == "ACTIVE",
        )
        .with_for_update()
    ).all()
    if folder.folder_source == "TEMPLATE" and len(active_assignments) <= 1:
        raise HTTPException(
            status_code=409,
            detail="An official folder must retain at least one active direct assignee",
        )

    replacement = None
    if assignment.is_key_person:
        if not body.replacement_key_person_member_id:
            raise HTTPException(
                status_code=409,
                detail="A replacement Key Person is required before revoking this assignment",
            )
        try:
            replacement_member_id = uuid.UUID(body.replacement_key_person_member_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid replacement member ID") from None
        replacement = db.scalar(
            select(FolderAssignment)
            .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
            .join(User, User.id == ProjectMember.user_id)
            .where(
                FolderAssignment.project_id == project.id,
                FolderAssignment.project_folder_id == folder.id,
                FolderAssignment.project_member_id == replacement_member_id,
                FolderAssignment.status == "ACTIVE",
                FolderAssignment.is_key_person.is_(False),
                ProjectMember.status == "ACTIVE",
                User.is_active.is_(True),
            )
            .with_for_update()
        )
        if replacement is None:
            raise HTTPException(
                status_code=422,
                detail="Replacement must be another active direct assignee of this exact folder",
            )
        assignment.is_key_person = False
        db.flush()
        replacement.is_key_person = True
    elif body.replacement_key_person_member_id:
        raise HTTPException(
            status_code=422,
            detail="A replacement Key Person is only accepted when revoking the current Key Person",
        )

    assignment.status = "REVOKED"
    assignment.ended_at = datetime.now(UTC)
    db.flush()
    affected_user_id = db.scalar(select(ProjectMember.user_id).where(ProjectMember.id == assignment.project_member_id))
    if affected_user_id is not None:
        _notify_user(
            db, recipient_user_id=affected_user_id, event_id=assignment.id,
            event_type="FOLDER_ASSIGNMENT_REVOKED", title="Folder assignment ended",
            message=f'Your assignment to "{folder.name}" in {project.name} has ended.',
            project_id=project.id, reference_type="folder", reference_id=folder.id,
        )
    _notify_project_coordinator(
        db, project.id, event_id=assignment.id,
        event_type="FOLDER_ASSIGNMENT_REVOKED", title="Folder assignment revoked",
        message=f'An assignment to "{folder.name}" has been revoked.',
        reference_type="folder", reference_id=folder.id,
    )
    if replacement is not None:
        replacement_user_id = db.scalar(select(ProjectMember.user_id).where(ProjectMember.id == replacement.project_member_id))
        if replacement_user_id is not None:
            _notify_user(
                db, recipient_user_id=replacement_user_id, event_id=replacement.id,
                event_type="KEY_PERSON_ASSIGNED", title="Key Person assigned",
                message=f'You are now the Key Person for "{folder.name}".',
                project_id=project.id, reference_type="folder", reference_id=folder.id,
            )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Folder assignment changed concurrently") from None
    db.refresh(assignment)
    return FolderAssignmentResponse(
        id=str(assignment.id),
        project_id=str(assignment.project_id),
        project_folder_id=str(assignment.project_folder_id),
        project_member_id=str(assignment.project_member_id),
        is_key_person=assignment.is_key_person,
        status=assignment.status,
    )


@router.put(
    "/{project_id}/folders/{folder_id}/key-person",
    response_model=FolderAssignmentResponse,
)
def set_folder_key_person(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    body: FolderAssignmentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderAssignmentResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status_code=409, detail="Project does not accept Key Person changes")
    folder = db.scalar(
        select(ProjectFolder)
        .where(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if folder is None or folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=404, detail="Official folder not found")
    try:
        member_id = uuid.UUID(body.project_member_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid project member ID") from None
    selected = db.scalar(
        select(FolderAssignment)
        .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.project_member_id == member_id,
            FolderAssignment.status == "ACTIVE",
            ProjectMember.status == "ACTIVE",
            User.is_active.is_(True),
        )
        .with_for_update()
    )
    if selected is None:
        raise HTTPException(status_code=404, detail="Active direct folder assignment not found")
    current = db.scalars(
        select(FolderAssignment).where(
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.status == "ACTIVE",
            FolderAssignment.is_key_person.is_(True),
        )
    ).all()
    for assignment in current:
        assignment.is_key_person = False
    db.flush()
    selected.is_key_person = True
    selected_user_id = db.scalar(select(ProjectMember.user_id).where(ProjectMember.id == selected.project_member_id))
    if selected_user_id is not None:
        _notify_user(
            db, recipient_user_id=selected_user_id, event_id=selected.id,
            event_type="KEY_PERSON_ASSIGNED", title="Key Person assigned",
            message=f'You are the Key Person for "{folder.name}".',
            project_id=project.id, reference_type="folder", reference_id=folder.id,
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Key Person selection conflicts with an update") from None
    db.refresh(selected)
    return FolderAssignmentResponse(
        id=str(selected.id),
        project_id=str(selected.project_id),
        project_folder_id=str(selected.project_folder_id),
        project_member_id=str(selected.project_member_id),
        is_key_person=selected.is_key_person,
        status=selected.status,
    )


@router.get(
    "/{project_id}/lifecycle-history",
    response_model=list[ProjectLifecycleAuditResponse],
)
def get_project_lifecycle_history(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectLifecycleAuditResponse]:
    project = _lifecycle_project(db, project_id, user)
    records = db.scalars(
        select(ProjectLifecycleAudit)
        .where(ProjectLifecycleAudit.project_id == project.id)
        .order_by(ProjectLifecycleAudit.occurred_at, ProjectLifecycleAudit.id)
    ).all()
    return [
        ProjectLifecycleAuditResponse(
            id=str(item.id),
            project_id=str(item.project_id),
            from_status=item.from_status,
            to_status=item.to_status,
            actor_user_id=str(item.actor_user_id),
            reason=item.reason,
            occurred_at=item.occurred_at,
        )
        for item in records
    ]


@router.post("/{project_id}/hold", response_model=ProjectResponse)
def hold_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Pause an active project and preserve each official folder's remaining schedule span."""
    project = _lifecycle_project(db, project_id, user)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Only active projects can be put on hold")

    now = datetime.now(UTC)
    today = now.date()
    schedules = db.scalars(
        select(FolderSchedule)
        .where(FolderSchedule.project_id == project.id)
        .order_by(FolderSchedule.project_folder_id)
        .with_for_update()
    ).all()
    if not schedules:
        raise HTTPException(status_code=409, detail="Project has no official folder schedules")
    if any(item.schedule_state == "PAUSED" for item in schedules):
        raise HTTPException(status_code=409, detail="Project schedule is already partially paused")

    previous_status = project.status
    for schedule in schedules:
        schedule.paused_remaining_days = max(0, (schedule.planned_end_date - today).days + 1)
        schedule.paused_at = now
        schedule.schedule_state = "PAUSED"
    project.status = "ON_HOLD"
    audit = _record_project_lifecycle(db, project, previous_status, user.id)
    _notify_project_members(db, project.id, event_id=audit.id, event_type="PROJECT_ON_HOLD", title="Project on hold", message=f"{project.name} has been put on hold.")
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be put on hold") from None
    db.refresh(project)
    return _project_response(db, project)


@router.post("/{project_id}/resume", response_model=ProjectResponse)
def resume_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Resume a held project, shifting folder dates while preserving remaining schedule spans."""
    project = _lifecycle_project(db, project_id, user)
    if project.status != "ON_HOLD":
        raise HTTPException(status_code=409, detail="Only projects on hold can be resumed")

    previous_status = project.status
    today = datetime.now(UTC).date()
    schedules = db.scalars(
        select(FolderSchedule)
        .where(FolderSchedule.project_id == project.id)
        .order_by(FolderSchedule.project_folder_id)
        .with_for_update()
    ).all()
    if not schedules or any(
        item.schedule_state != "PAUSED" or item.paused_remaining_days is None or item.paused_at is None
        for item in schedules
    ):
        raise HTTPException(status_code=409, detail="Project has an inconsistent paused schedule")

    for schedule in schedules:
        remaining_days = schedule.paused_remaining_days
        pause_days = (today - schedule.paused_at.date()).days
        # Shift both endpoints by the same pause interval. This preserves future
        # start offsets, parent bounds, and every Finish-to-Start relationship.
        schedule.planned_start_date += timedelta(days=pause_days)
        schedule.planned_end_date += timedelta(days=pause_days)
        schedule.schedule_state = "DELAYED" if remaining_days == 0 else (
            "PLANNED" if schedule.planned_start_date > today else "AVAILABLE"
        )
        schedule.paused_remaining_days = None
        schedule.paused_at = None
    project.calculated_end_date = max(item.planned_end_date for item in schedules)
    project.status = "ACTIVE"
    audit = _record_project_lifecycle(db, project, previous_status, user.id)
    _notify_project_members(db, project.id, event_id=audit.id, event_type="PROJECT_RESUMED", title="Project resumed", message=f"{project.name} has resumed.")
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be resumed") from None
    db.refresh(project)
    return _project_response(db, project)


@router.post("/{project_id}/complete", response_model=ProjectResponse)
def complete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Require a Coordinator's explicit confirmation after official progress reaches 100%."""
    project = _lifecycle_project(db, project_id, user)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Only active projects can be completed")

    folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    schedules = db.scalars(
        select(FolderSchedule)
        .where(
            FolderSchedule.project_id == project.id,
            FolderSchedule.folder_source == "TEMPLATE",
        )
        .order_by(FolderSchedule.project_folder_id)
        .with_for_update()
    ).all()
    try:
        progress_percentage = calculate_project_progress(folders, schedules)
    except ValueError:
        raise HTTPException(
            status_code=409,
            detail="Project progress cannot be calculated until all official folder baselines are initialized",
        ) from None
    if progress_percentage != 100:
        raise HTTPException(
            status_code=409,
            detail="Project cannot be completed until calculated progress reaches 100%",
        )

    previous_status = project.status
    project.status = "COMPLETED"
    audit = _record_project_lifecycle(db, project, previous_status, user.id)
    _notify_project_members(db, project.id, event_id=audit.id, event_type="PROJECT_COMPLETED", title="Project completed", message=f"{project.name} has been completed.")
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be completed") from None
    db.refresh(project)
    return _project_response(db, project)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_system_roles("ADMIN"))],
)
def delete_draft_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> None:
    """Permanently delete an untouched draft and its setup-only records."""
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Only DRAFT projects can be deleted")

    has_documents = db.scalar(
        select(Document.id).where(Document.project_id == project.id).limit(1)
    ) is not None
    has_work_history = any((
        db.scalar(select(FolderProgressAudit.id).where(FolderProgressAudit.project_id == project.id).limit(1)) is not None,
        db.scalar(select(FolderSchedule.id).where(FolderSchedule.project_id == project.id, or_(FolderSchedule.progress_percentage > 0, FolderSchedule.progress_updated_at.is_not(None))).limit(1)) is not None,
        db.scalar(select(FolderDelayRequest.id).where(FolderDelayRequest.project_id == project.id).limit(1)) is not None,
        db.scalar(select(ProjectMemberRequest.id).where(ProjectMemberRequest.project_id == project.id).limit(1)) is not None,
        db.scalar(select(ProjectLifecycleAudit.id).where(ProjectLifecycleAudit.project_id == project.id).limit(1)) is not None,
        db.scalar(select(ProjectCoordinatorAssignment.id).where(ProjectCoordinatorAssignment.project_id == project.id, ProjectCoordinatorAssignment.is_active.is_(False)).limit(1)) is not None,
        db.scalar(
            select(ProjectFolder.id).where(
                ProjectFolder.project_id == project.id,
                ProjectFolder.folder_source == "MEMBER_CREATED",
            ).limit(1)
        ) is not None,
    ))
    if has_documents or has_work_history:
        raise HTTPException(
            status_code=409,
            detail="This draft contains documents or project activity and cannot be deleted. Cancel it instead to preserve its history.",
        )

    try:
        # Remove setup assignments: these are configuration, not delivery history.
        for assignment in db.scalars(
            select(FolderAssignment).where(FolderAssignment.project_id == project.id)
        ).all():
            db.delete(assignment)
        for assignment in db.scalars(
            select(ProjectRoleAssignment).where(ProjectRoleAssignment.project_id == project.id)
        ).all():
            db.delete(assignment)
        db.flush()

        # Remove setup-only scheduling records before their referenced folders.
        for dependency in db.scalars(
            select(ScheduleDependency).where(ScheduleDependency.project_id == project.id)
        ).all():
            db.delete(dependency)
        for schedule in db.scalars(
            select(FolderSchedule).where(FolderSchedule.project_id == project.id)
        ).all():
            db.delete(schedule)

        # Project folders reference their parent folders with RESTRICT, so delete leaves first.
        folders = db.scalars(
            select(ProjectFolder).where(ProjectFolder.project_id == project.id)
        ).all()
        folder_by_id = {folder.id: folder for folder in folders}

        def folder_depth(folder: ProjectFolder) -> int:
            depth = 0
            parent_id = folder.parent_folder_id
            visited = {folder.id}
            while parent_id in folder_by_id and parent_id not in visited:
                visited.add(parent_id)
                depth += 1
                parent_id = folder_by_id[parent_id].parent_folder_id
            return depth

        for folder in sorted(folders, key=folder_depth, reverse=True):
            db.delete(folder)
            db.flush()

        for member in db.scalars(
            select(ProjectMember).where(ProjectMember.project_id == project.id)
        ).all():
            db.delete(member)
        for assignment in db.scalars(
            select(ProjectCoordinatorAssignment).where(
                ProjectCoordinatorAssignment.project_id == project.id
            )
        ).all():
            db.delete(assignment)

        db.delete(project)
        db.commit()
    except SQLAlchemyError:
        # Keep the API response generic, but log the database constraint/table
        # details so an unexpected relationship can be identified safely.
        logger.exception("Failed to delete draft project %s", project.id)
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The draft could not be deleted because related records still exist.",
        ) from None


@router.post("/{project_id}/cancel", response_model=ProjectResponse)
def cancel_project(
    project_id: uuid.UUID,
    body: ProjectCancellation,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Cancel a project without deleting or rewriting its schedule or evidence."""
    project = _lifecycle_project(db, project_id, user)
    if project.status not in {"DRAFT", "ACTIVE", "ON_HOLD"}:
        raise HTTPException(status_code=409, detail="Only open projects can be cancelled")

    previous_status = project.status
    project.status = "CANCELLED"
    audit = _record_project_lifecycle(db, project, previous_status, user.id, body.reason)
    _notify_project_members(db, project.id, event_id=audit.id, event_type="PROJECT_CANCELLED", title="Project cancelled", message=f"{project.name} has been cancelled.")
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be cancelled") from None
    db.refresh(project)
    return _project_response(db, project)


@router.post("/{project_id}/reopen", response_model=ProjectResponse)
def reopen_project(
    project_id: uuid.UUID,
    body: ProjectReopen,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Reopen a terminal project and selected official folders with explicit progress choices."""
    project = _lifecycle_project(db, project_id, user)
    if project.status not in {"COMPLETED", "CANCELLED"}:
        raise HTTPException(status_code=409, detail="Only completed or cancelled projects can be reopened")

    selected_ids = {item.project_folder_id for item in body.folders}
    folders = db.scalars(
        select(ProjectFolder)
        .where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.id.in_(selected_ids),
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    ).all()
    if len(folders) != len(selected_ids):
        raise HTTPException(status_code=404, detail="One or more selected official folders were not found")

    folder_by_id = {item.id: item for item in folders}
    for folder in folders:
        has_children = db.scalar(
            select(ProjectFolder.id).where(
                ProjectFolder.project_id == project.id,
                ProjectFolder.parent_folder_id == folder.id,
                ProjectFolder.folder_source == "TEMPLATE",
                ProjectFolder.deleted_at.is_(None),
            ).limit(1)
        )
        if has_children is not None:
            raise HTTPException(status_code=409, detail="Only official leaf folders can be selected for reopening")

    schedules = db.scalars(
        select(FolderSchedule)
        .where(FolderSchedule.project_id == project.id)
        .order_by(FolderSchedule.project_folder_id)
        .with_for_update()
    ).all()
    schedule_by_folder = {item.project_folder_id: item for item in schedules}
    if any(folder_id not in schedule_by_folder for folder_id in selected_ids):
        raise HTTPException(status_code=409, detail="A selected folder is missing its official schedule")

    selection_by_id = {item.project_folder_id: item for item in body.folders}
    proposed_dates = {
        folder_id: (item.planned_start_date, item.planned_end_date)
        for folder_id, item in selection_by_id.items()
    }
    for schedule in schedules:
        start_date, end_date = proposed_dates.get(
            schedule.project_folder_id,
            (schedule.planned_start_date, schedule.planned_end_date),
        )
        if end_date < start_date:
            raise HTTPException(status_code=422, detail="Folder end date cannot be before its start date")

    # Validate every Finish-to-Start edge against the combined proposed schedule.
    dependencies = db.scalars(
        select(ScheduleDependency).where(ScheduleDependency.project_id == project.id)
    ).all()
    for dependency in dependencies:
        predecessor_schedule = schedule_by_folder.get(dependency.predecessor_folder_id)
        successor_schedule = schedule_by_folder.get(dependency.successor_folder_id)
        if predecessor_schedule is None or successor_schedule is None:
            raise HTTPException(status_code=409, detail="A dependency folder is missing its official schedule")
        predecessor_end = proposed_dates.get(
            dependency.predecessor_folder_id,
            (predecessor_schedule.planned_start_date, predecessor_schedule.planned_end_date),
        )[1]
        successor_start = proposed_dates.get(
            dependency.successor_folder_id,
            (successor_schedule.planned_start_date, successor_schedule.planned_end_date),
        )[0]
        required_start = predecessor_end + timedelta(days=dependency.lag_days + 1)
        if successor_start < required_start:
            raise HTTPException(
                status_code=409,
                detail="Revised folder dates violate a Finish-to-Start dependency",
            )

    now = datetime.now(UTC)
    today = now.date()
    for folder_id, selection in selection_by_id.items():
        schedule = schedule_by_folder[folder_id]
        previous_progress = schedule.progress_percentage
        schedule.planned_start_date = selection.planned_start_date
        schedule.planned_end_date = selection.planned_end_date
        schedule.duration_days = (selection.planned_end_date - selection.planned_start_date).days + 1
        schedule.schedule_state = (
            "DELAYED" if selection.planned_end_date < today
            else "PLANNED" if selection.planned_start_date > today
            else "AVAILABLE"
        )
        if selection.progress_action == "RESET":
            schedule.progress_percentage = 0
            schedule.progress_note = None
            schedule.progress_updated_by = None
            schedule.progress_updated_at = now
            db.add(FolderProgressAudit(
                project_id=project.id,
                project_folder_id=folder_id,
                from_percentage=previous_progress,
                to_percentage=0,
                note=f"Progress reset to 0% during project reopening. Reason: {body.reason}",
                actor_user_id=user.id,
                occurred_at=now,
            ))

    project.calculated_end_date = max(item.planned_end_date for item in schedules)
    previous_status = project.status
    project.status = "ACTIVE"
    audit = _record_project_lifecycle(
        db,
        project,
        previous_status,
        user.id,
        reason=body.reason,
    )
    selected_names = ", ".join(folder_by_id[folder_id].name for folder_id in selected_ids)
    _notify_project_members(
        db,
        project.id,
        event_id=audit.id,
        event_type="PROJECT_REOPENED",
        title="Project reopened",
        message=f'{project.name} has been reopened. Selected folders: {selected_names}.',
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project could not be reopened") from None
    db.refresh(project)
    return _project_response(db, project)


@router.get("/{project_id}/schedule")
def get_project_schedule(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return the Coordinator's project-owned folder schedule and FS dependencies."""
    project = _coordinator_project(db, project_id, user)
    folders = db.scalars(
        select(ProjectFolder)
        .where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
        .order_by(ProjectFolder.name)
    ).all()
    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project.id)
    ).all()
    dependencies = db.scalars(
        select(ScheduleDependency).where(ScheduleDependency.project_id == project.id)
    ).all()
    schedule_by_folder = {item.project_folder_id: item for item in schedules}
    return {
        "project_start_date": project.start_date,
        "calculated_end_date": project.calculated_end_date,
        "folders": [
            {
                "project_folder_id": str(folder.id),
                "name": folder.name,
                "parent_folder_id": str(folder.parent_folder_id) if folder.parent_folder_id else None,
                "duration_days": schedule_by_folder[folder.id].duration_days if folder.id in schedule_by_folder else 1,
                "planned_start_date": schedule_by_folder[folder.id].planned_start_date if folder.id in schedule_by_folder else project.start_date,
                "planned_end_date": schedule_by_folder[folder.id].planned_end_date if folder.id in schedule_by_folder else None,
                "is_scheduled": folder.id in schedule_by_folder,
            }
            for folder in folders
        ],
        "dependencies": [
            {
                "predecessor_folder_id": str(item.predecessor_folder_id),
                "successor_folder_id": str(item.successor_folder_id),
                "dependency_type": item.dependency_type,
                "lag_days": item.lag_days,
            }
            for item in dependencies
        ],
    }


@router.put("/{project_id}/schedule")
def update_project_schedule(
    project_id: uuid.UUID,
    body: ProjectScheduleUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Save Coordinator-defined durations and FS dependencies, then calculate all dates."""
    project = _coordinator_project(db, project_id, user)
    if project.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Schedules can only be configured before project activation")

    folders = db.scalars(
        select(ProjectFolder)
        .where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
        .with_for_update()
    ).all()
    folder_ids = {item.id for item in folders}
    submitted_ids = {item.project_folder_id for item in body.folders}
    if submitted_ids != folder_ids:
        raise HTTPException(
            status_code=422,
            detail="Schedule input must include every active official project folder and no other folders",
        )

    dependency_rows = [
        (item.predecessor_folder_id, item.successor_folder_id, item.lag_days)
        for item in body.dependencies
    ]
    try:
        calculated = calculate_folder_schedule(
            project.start_date,
            {item.project_folder_id: item.duration_days for item in body.folders},
            dependency_rows,
            {
                item.project_folder_id: item.planned_start_date
                for item in body.folders
                if item.planned_start_date is not None
            },
        )
    except ScheduleCalculationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    for dependency in body.dependencies:
        if (
            dependency.predecessor_folder_id not in folder_ids
            or dependency.successor_folder_id not in folder_ids
        ):
            raise HTTPException(status_code=422, detail="Dependency references a folder outside this project")

    existing_schedules = {
        item.project_folder_id: item
        for item in db.scalars(
            select(FolderSchedule)
            .where(FolderSchedule.project_id == project.id)
            .with_for_update()
        ).all()
    }
    for item in body.folders:
        start_date, end_date = calculated[item.project_folder_id]
        schedule = existing_schedules.get(item.project_folder_id)
        if schedule is None:
            schedule = FolderSchedule(
                project_id=project.id,
                project_folder_id=item.project_folder_id,
                folder_source="TEMPLATE",
                planned_start_date=start_date,
                planned_end_date=end_date,
                duration_days=item.duration_days,
            )
            db.add(schedule)
        else:
            schedule.planned_start_date = start_date
            schedule.planned_end_date = end_date
            schedule.duration_days = item.duration_days

    for dependency in db.scalars(
        select(ScheduleDependency).where(ScheduleDependency.project_id == project.id)
    ).all():
        db.delete(dependency)
    db.flush()
    for item in body.dependencies:
        db.add(
            ScheduleDependency(
                project_id=project.id,
                predecessor_folder_id=item.predecessor_folder_id,
                successor_folder_id=item.successor_folder_id,
                dependency_type="FS",
                lag_days=item.lag_days,
            )
        )
    project.calculated_end_date = max(end_date for _, end_date in calculated.values())
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project schedule conflicts with existing data") from None

    return {
        "project_id": str(project.id),
        "project_start_date": project.start_date,
        "calculated_end_date": project.calculated_end_date,
        "folders": [
            {
                "project_folder_id": str(item.project_folder_id),
                "duration_days": item.duration_days,
                "planned_start_date": calculated[item.project_folder_id][0],
                "planned_end_date": calculated[item.project_folder_id][1],
            }
            for item in body.folders
        ],
        "dependencies": [
            {
                "predecessor_folder_id": str(item.predecessor_folder_id),
                "successor_folder_id": str(item.successor_folder_id),
                "dependency_type": "FS",
                "lag_days": item.lag_days,
            }
            for item in body.dependencies
        ],
    }


@router.post("/{project_id}/activate", response_model=ProjectResponse)
def activate_project_endpoint(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    # Project activation is a Coordinator responsibility after setup is complete.
    project = _coordinator_project(db, project_id, user)
    previous_status = project.status
    try:
        activate_project(db, project.id)
        if project.status != previous_status:
            audit = _record_project_lifecycle(db, project, previous_status, user.id)
            _notify_project_members(db, project.id, event_id=audit.id, event_type="PROJECT_ACTIVATED", title="Project activated", message=f"{project.name} is now active.")
        db.commit()
    except ProjectSetupError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.refresh(project)
    return _project_response(db, project)


@router.patch(
    "/{project_id}/folders/{folder_id}/progress",
    response_model=FolderProgressResponse,
)
def update_folder_progress(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    body: FolderProgressUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderProgressResponse:
    """Allow only the exact official folder's active Key Person to update progress."""
    project, member, folder = _member_folder_access(db, project_id, folder_id, user)
    # Serialize progress writes with lifecycle transitions so a concurrent completion
    # cannot pass the 100% gate while a previously-started update commits afterward.
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Progress can only be updated in active projects")
    _ensure_folder_not_overdue(db, project.id, folder.id)
    if folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=403, detail="Member-created folders do not have official progress")
    has_official_children = db.scalar(
        select(ProjectFolder.id)
        .where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.parent_folder_id == folder.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
        .limit(1)
    )
    if has_official_children is not None:
        raise HTTPException(status_code=409, detail="Parent folder progress is calculated automatically")
    key_person = db.scalar(
        select(FolderAssignment.id).where(
            FolderAssignment.project_id == project.id,
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.project_member_id == member.id,
            FolderAssignment.status == "ACTIVE",
            FolderAssignment.is_key_person.is_(True),
        )
    )
    if key_person is None:
        raise HTTPException(status_code=403, detail="Only this folder's active Key Person may update progress")
    schedule = db.scalar(
        select(FolderSchedule)
        .where(
            FolderSchedule.project_id == project.id,
            FolderSchedule.project_folder_id == folder.id,
        )
        .with_for_update()
    )
    if schedule is None:
        raise HTTPException(status_code=409, detail="Official folder schedule is missing")
    official_folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    official_schedules = db.scalars(
        select(FolderSchedule).where(
            FolderSchedule.project_id == project.id,
            FolderSchedule.folder_source == "TEMPLATE",
        )
    ).all()
    previous_project_progress = calculate_project_progress(official_folders, official_schedules)
    previous = schedule.progress_percentage
    schedule.progress_percentage = body.percentage
    schedule.progress_note = body.note
    schedule.progress_updated_by = user.id
    schedule.progress_updated_at = datetime.now(UTC)
    progress_audit = FolderProgressAudit(
        project_id=project.id,
        project_folder_id=folder.id,
        from_percentage=previous,
        to_percentage=body.percentage,
        note=body.note,
        actor_user_id=user.id,
        occurred_at=schedule.progress_updated_at,
    )
    db.add(progress_audit)
    db.flush()
    current_project_progress = calculate_project_progress(official_folders, official_schedules)
    if previous_project_progress < 100 and current_project_progress == 100:
        _notify_project_coordinator(
            db, project.id, event_id=progress_audit.id,
            event_type="PROJECT_COMPLETION_READY", title="Project ready for completion",
            message=f"All official folders in {project.name} are complete.",
        )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Progress update could not be saved") from None
    db.refresh(schedule)
    return FolderProgressResponse(
        project_id=str(project.id),
        project_folder_id=str(folder.id),
        percentage=schedule.progress_percentage,
        note=schedule.progress_note,
        updated_by=str(schedule.progress_updated_by) if schedule.progress_updated_by else None,
        updated_at=schedule.progress_updated_at,
    )


@router.get(
    "/{project_id}/folders/{folder_id}/progress",
    response_model=FolderProgressResponse,
)
def get_folder_progress(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderProgressResponse:
    project, _member, folder = _member_folder_access(db, project_id, folder_id, user)
    if folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=404, detail="Official folder progress not found")
    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project.id)
    ).all()
    official_folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    has_official_children = any(
        item.parent_folder_id == folder.id for item in official_folders
    )
    if has_official_children:
        try:
            percentage = calculate_official_descendant_leaf_progress(
                folder.id, official_folders, schedules
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return FolderProgressResponse(
            project_id=str(project.id),
            project_folder_id=str(folder.id),
            percentage=percentage,
            note=None,
            updated_by=None,
            updated_at=None,
            is_calculated=True,
        )
    schedule = next(
        (item for item in schedules if item.project_folder_id == folder.id), None
    )
    if schedule is None:
        raise HTTPException(status_code=404, detail="Official folder progress not found")
    return FolderProgressResponse(
        project_id=str(project.id),
        project_folder_id=str(folder.id),
        percentage=schedule.progress_percentage,
        note=schedule.progress_note,
        updated_by=str(schedule.progress_updated_by) if schedule.progress_updated_by else None,
        updated_at=schedule.progress_updated_at,
        is_calculated=False,
    )


@router.get(
    "/{project_id}/folders/{folder_id}/progress-history",
    response_model=list[FolderProgressAuditResponse],
)
def list_folder_progress_history(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FolderProgressAuditResponse]:
    _project, _member, folder = _member_folder_access(db, project_id, folder_id, user)
    if folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=404, detail="Official folder progress not found")
    return db.scalars(
        select(FolderProgressAudit)
        .where(
            FolderProgressAudit.project_id == project_id,
            FolderProgressAudit.project_folder_id == folder_id,
        )
        .order_by(FolderProgressAudit.occurred_at, FolderProgressAudit.id)
    ).all()



@router.post(
    "/{project_id}/folders/{folder_id}/delay-requests",
    response_model=FolderDelayRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_folder_delay_request(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    body: FolderDelayRequestCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderDelayRequestResponse:
    """Allow only an overdue official folder's active Key Person to explain the delay."""
    project, member, folder = _member_folder_access(db, project_id, folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Delay requests require an active project")
    if folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=404, detail="Official folder not found")
    if not _is_folder_key_person(db, project.id, folder.id, member.id):
        raise HTTPException(status_code=403, detail="Only this folder's active Key Person may submit a delay request")

    child_folder = aliased(ProjectFolder)
    has_official_children = db.scalar(
        select(child_folder.id).where(
            child_folder.project_id == project.id,
            child_folder.parent_folder_id == folder.id,
            child_folder.folder_source == "TEMPLATE",
            child_folder.deleted_at.is_(None),
        ).limit(1)
    )
    if has_official_children is not None:
        raise HTTPException(status_code=409, detail="Delay requests must be submitted for an official leaf folder")

    schedule = db.scalar(
        select(FolderSchedule)
        .where(
            FolderSchedule.project_id == project.id,
            FolderSchedule.project_folder_id == folder.id,
        )
        .with_for_update()
    )
    today = datetime.now(UTC).date()
    if schedule is None or schedule.progress_percentage >= 100 or schedule.planned_end_date >= today:
        raise HTTPException(status_code=409, detail="A delay request is allowed only for an incomplete overdue folder")

    pending_request = db.scalar(
        select(FolderDelayRequest.id)
        .where(
            FolderDelayRequest.project_folder_id == folder.id,
            FolderDelayRequest.status == "PENDING",
        )
        .with_for_update()
    )
    if pending_request is not None:
        raise HTTPException(
            status_code=409,
            detail="This folder already has a pending delay request",
        )

    request = FolderDelayRequest(
        project_id=project.id,
        project_folder_id=folder.id,
        submitted_by=user.id,
        explanation=body.explanation,
    )
    try:
        db.add(request)
        db.flush()
        _notify_project_coordinator(
            db, project.id, event_id=request.id,
            event_type="FOLDER_DELAY_REQUESTED", title="Delay explanation submitted",
            message=f'A Key Person submitted a delay explanation for "{folder.name}".',
            reference_type="folder_delay_request", reference_id=request.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This folder already has a pending delay request") from None
    db.refresh(request)
    return request


@router.get(
    "/{project_id}/folders/{folder_id}/delay-requests",
    response_model=list[FolderDelayRequestResponse],
)
def list_folder_delay_requests(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FolderDelayRequestResponse]:
    _project, _member, _folder = _member_folder_access(db, project_id, folder_id, user)
    return db.scalars(
        select(FolderDelayRequest)
        .where(
            FolderDelayRequest.project_id == project_id,
            FolderDelayRequest.project_folder_id == folder_id,
        )
        .order_by(FolderDelayRequest.submitted_at, FolderDelayRequest.id)
    ).all()


@router.get(
    "/{project_id}/delay-requests",
    response_model=list[FolderDelayRequestResponse],
)
def list_project_delay_requests(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FolderDelayRequestResponse]:
    _coordinator_project(db, project_id, user)
    return db.scalars(
        select(FolderDelayRequest)
        .where(FolderDelayRequest.project_id == project_id)
        .order_by(FolderDelayRequest.submitted_at, FolderDelayRequest.id)
    ).all()


@router.post(
    "/{project_id}/delay-requests/{request_id}/approve",
    response_model=FolderDelayRequestResponse,
)
def approve_folder_delay_request(
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    body: FolderDelayRequestDecision,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderDelayRequestResponse:
    """Approve a delay, revise its dates, and propagate Finish-to-Start schedule constraints."""
    project = _coordinator_project(db, project_id, user)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Delay requests can only be approved in active projects")
    request = db.scalar(
        select(FolderDelayRequest)
        .where(
            FolderDelayRequest.id == request_id,
            FolderDelayRequest.project_id == project.id,
        )
        .with_for_update()
    )
    if request is None:
        raise HTTPException(status_code=404, detail="Delay request not found")
    if request.status != "PENDING":
        raise HTTPException(status_code=409, detail="Delay request has already been decided")

    today = datetime.now(UTC).date()
    if body.revised_end_date <= today:
        raise HTTPException(status_code=422, detail="Revised end date must be in the future")
    folder = db.get(ProjectFolder, request.project_folder_id)
    if folder is None or folder.deleted_at is not None or folder.folder_source != "TEMPLATE":
        raise HTTPException(status_code=409, detail="The official folder is no longer available")

    schedules = db.scalars(
        select(FolderSchedule)
        .where(FolderSchedule.project_id == project.id)
        .order_by(FolderSchedule.project_folder_id)
        .with_for_update()
    ).all()
    schedule_by_folder = {item.project_folder_id: item for item in schedules}
    target = schedule_by_folder.get(folder.id)
    if target is None or target.progress_percentage >= 100 or target.planned_end_date >= today:
        raise HTTPException(status_code=409, detail="The folder is no longer overdue and incomplete")
    if body.revised_start_date < project.start_date:
        raise HTTPException(status_code=422, detail="Revised start date cannot precede the project start date")

    dependencies = db.scalars(
        select(ScheduleDependency)
        .where(ScheduleDependency.project_id == project.id)
        .order_by(ScheduleDependency.predecessor_folder_id, ScheduleDependency.successor_folder_id)
    ).all()
    incoming = [item for item in dependencies if item.successor_folder_id == folder.id]
    for dependency in incoming:
        predecessor = schedule_by_folder.get(dependency.predecessor_folder_id)
        if predecessor is not None:
            earliest_start = predecessor.planned_end_date + timedelta(days=dependency.lag_days + 1)
            if body.revised_start_date < earliest_start:
                raise HTTPException(
                    status_code=409,
                    detail="Revised dates violate a predecessor Finish-to-Start dependency",
                )

    target.planned_start_date = body.revised_start_date
    target.planned_end_date = body.revised_end_date
    target.duration_days = (body.revised_end_date - body.revised_start_date).days + 1
    target.schedule_state = "PLANNED" if body.revised_start_date > today else "AVAILABLE"

    outgoing_by_predecessor: dict[uuid.UUID, list[ScheduleDependency]] = {}
    for dependency in dependencies:
        outgoing_by_predecessor.setdefault(dependency.predecessor_folder_id, []).append(dependency)
    queue = [folder.id]
    processed_edges = 0
    while queue:
        predecessor_id = queue.pop(0)
        predecessor = schedule_by_folder.get(predecessor_id)
        if predecessor is None:
            continue
        for dependency in outgoing_by_predecessor.get(predecessor_id, []):
            successor = schedule_by_folder.get(dependency.successor_folder_id)
            if successor is None:
                continue
            earliest_start = predecessor.planned_end_date + timedelta(days=dependency.lag_days + 1)
            if successor.planned_start_date < earliest_start:
                shift_days = (earliest_start - successor.planned_start_date).days
                successor.planned_start_date += timedelta(days=shift_days)
                successor.planned_end_date += timedelta(days=shift_days)
                successor.schedule_state = (
                    "PLANNED" if successor.planned_start_date > today else "AVAILABLE"
                )
                successor.duration_days = (
                    successor.planned_end_date - successor.planned_start_date
                ).days + 1
                queue.append(successor.project_folder_id)
            processed_edges += 1
            if processed_edges > len(dependencies) * max(1, len(schedules)):
                db.rollback()
                raise HTTPException(status_code=409, detail="Schedule dependencies contain a cycle")

    parent_id = folder.parent_folder_id
    while parent_id is not None:
        parent_schedule = schedule_by_folder.get(parent_id)
        parent_folder = db.get(ProjectFolder, parent_id)
        if parent_schedule is None or parent_folder is None:
            break
        child_schedules = [
            item for item in schedules
            if (child := db.get(ProjectFolder, item.project_folder_id)) is not None
            and child.parent_folder_id == parent_id
            and child.deleted_at is None
        ]
        if child_schedules:
            parent_schedule.planned_start_date = min(item.planned_start_date for item in child_schedules)
            parent_schedule.planned_end_date = max(item.planned_end_date for item in child_schedules)
            parent_schedule.duration_days = (
                parent_schedule.planned_end_date - parent_schedule.planned_start_date
            ).days + 1
            parent_schedule.schedule_state = (
                "PLANNED"
                if parent_schedule.planned_start_date > today
                else "AVAILABLE"
            )
        parent_id = parent_folder.parent_folder_id

    for dependency in dependencies:
        predecessor = schedule_by_folder.get(dependency.predecessor_folder_id)
        successor = schedule_by_folder.get(dependency.successor_folder_id)
        if predecessor is None or successor is None:
            continue
        earliest_start = predecessor.planned_end_date + timedelta(days=dependency.lag_days + 1)
        if successor.planned_start_date < earliest_start:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Revised dates would violate a Finish-to-Start dependency",
            )

    project.calculated_end_date = max(item.planned_end_date for item in schedules)
    request.status = "APPROVED"
    request.decided_by = user.id
    request.decision_note = body.decision_note
    request.decided_at = datetime.now(UTC)
    request.revised_start_date = body.revised_start_date
    request.revised_end_date = body.revised_end_date
    requester_id = request.submitted_by
    _notify_user(
        db, recipient_user_id=requester_id, event_id=request.id,
        event_type="FOLDER_DELAY_DECIDED", title="Delay request approved",
        message=f'Your delay request for "{folder.name}" was approved.',
        project_id=project.id, reference_type="folder_delay_request", reference_id=request.id,
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Delay request could not be approved") from None
    db.refresh(request)
    return request


@router.post(
    "/{project_id}/delay-requests/{request_id}/reject",
    response_model=FolderDelayRequestResponse,
)
def reject_folder_delay_request(
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    body: FolderDelayRequestReject,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderDelayRequestResponse:
    project = _coordinator_project(db, project_id, user)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Delay requests can only be rejected in active projects")
    request = db.scalar(
        select(FolderDelayRequest)
        .where(
            FolderDelayRequest.id == request_id,
            FolderDelayRequest.project_id == project_id,
        )
        .with_for_update()
    )
    if request is None:
        raise HTTPException(status_code=404, detail="Delay request not found")
    if request.status != "PENDING":
        raise HTTPException(status_code=409, detail="Delay request has already been decided")
    request.status = "REJECTED"
    request.decided_by = user.id
    request.decision_note = body.decision_note
    request.decided_at = datetime.now(UTC)
    folder = db.get(ProjectFolder, request.project_folder_id)
    _notify_user(
        db, recipient_user_id=request.submitted_by, event_id=request.id,
        event_type="FOLDER_DELAY_DECIDED", title="Delay request rejected",
        message=f'Your delay request for "{folder.name if folder else "the folder"}" was rejected.',
        project_id=project.id, reference_type="folder_delay_request", reference_id=request.id,
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Delay request could not be rejected") from None
    db.refresh(request)
    return request


@router.post(
    "/{project_id}/folders",
    response_model=ProjectFolderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_member_folder(
    project_id: uuid.UUID,
    body: MemberFolderCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectFolderResponse:
    try:
        parent_id = uuid.UUID(body.parent_folder_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid parent folder ID") from None

    project, _member, parent = _member_folder_access(db, project_id, parent_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Member folders can only be created in active projects")
    _ensure_folder_not_overdue(db, project.id, parent.id)

    next_order = db.scalar(
        select(func.coalesce(func.max(ProjectFolder.sort_order), 0)).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.parent_folder_id == parent.id,
            ProjectFolder.deleted_at.is_(None),
        )
    )
    folder = ProjectFolder(
        project_id=project.id,
        template_version_id=project.template_version_id,
        parent_folder_id=parent.id,
        name=body.name,
        folder_source="MEMBER_CREATED",
        template_folder_id=None,
        created_by=user.id,
        sort_order=next_order + 1,
    )
    db.add(folder)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Folder could not be created due to a conflict") from None
    db.refresh(folder)
    return _folder_response(folder)


@router.patch(
    "/{project_id}/folders/{folder_id}/name",
    response_model=ProjectFolderResponse,
)
def rename_member_folder(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    body: MemberFolderRename,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectFolderResponse:
    project, _member, folder = _member_folder_access(db, project_id, folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Folders cannot be renamed in the current project state")
    _ensure_folder_not_overdue(db, project.id, folder.id)
    if folder.folder_source != "MEMBER_CREATED" or folder.created_by != user.id:
        raise HTTPException(status_code=403, detail="Only the creator may rename a member-created folder")
    folder.name = body.name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Folder rename conflicts with another update") from None
    db.refresh(folder)
    return _folder_response(folder)


@router.post(
    "/{project_id}/folders/{folder_id}/documents",
    status_code=status.HTTP_200_OK,
)
def upload_documents(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    files: Annotated[list[UploadFile], File(...)],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Upload a batch into an accessible active-project folder; files remain quarantined."""
    project, _member, folder = _member_folder_access(db, project_id, folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Documents can only be uploaded to active projects")
    _ensure_folder_not_overdue(db, project.id, folder.id)

    candidates: list[UploadCandidate] = []
    for upload in files:
        try:
            upload.file.seek(0, 2)
            size_bytes = upload.file.tell()
            upload.file.seek(0)
        except OSError:
            candidates.append(UploadCandidate(upload.filename or "", -1, upload.file))
            continue
        candidates.append(UploadCandidate(upload.filename or "", size_bytes, upload.file))

    policy = UploadPolicy(
        max_files=settings.max_upload_files_per_batch,
        max_file_bytes=settings.max_upload_file_bytes,
        max_batch_bytes=settings.max_upload_batch_bytes,
    )
    validation = validate_upload_batch(candidates, policy)
    results: list[dict[str, object]] = []
    storage = LocalFileStorage(settings.private_storage_path)

    for candidate, checked in zip(candidates, validation.files, strict=True):
        if not checked.accepted:
            results.append({
                "filename": checked.filename,
                "accepted": False,
                "error_code": checked.error_code,
                "message": checked.message,
            })
            continue

        filename = PurePath(candidate.filename.replace("\\", "/")).name
        if len(filename) > 255:
            results.append({
                "filename": candidate.filename,
                "accepted": False,
                "error_code": "FILENAME_TOO_LONG",
                "message": "Filename must be 255 characters or fewer",
            })
            continue

        storage_key: str | None = None
        try:
            digest = hashlib.sha256()
            candidate.stream.seek(0)
            while chunk := candidate.stream.read(1024 * 1024):
                digest.update(chunk)
            candidate.stream.seek(0)
            storage_key = storage.store(candidate.stream)
            document = Document(
                project_id=project.id,
                folder_id=folder.id,
                original_uploader_id=user.id,
                display_name=filename,
                original_filename=filename,
            )
            db.add(document)
            db.flush()
            version = DocumentVersion(
                document_id=document.id,
                version_number=1,
                uploaded_by=user.id,
                original_filename=filename,
                storage_key=storage_key,
                detected_mime_type=checked.detected_mime_type or "application/octet-stream",
                size_bytes=candidate.size_bytes,
                sha256=digest.hexdigest(),
                scan_status="PENDING_SCAN",
                is_current=False,
            )
            db.add(version)
            db.commit()
            results.append({
                "filename": filename,
                "accepted": True,
                "document_id": str(document.id),
                "version_id": str(version.id),
                "version_number": version.version_number,
                "scan_status": version.scan_status,
                "detected_mime_type": version.detected_mime_type,
                "size_bytes": version.size_bytes,
            })
        except (SQLAlchemyError, OSError):
            db.rollback()
            if storage_key is not None:
                try:
                    storage.delete(storage_key)
                except OSError:
                    pass
            results.append({
                "filename": filename,
                "accepted": False,
                "error_code": "UPLOAD_STORAGE_OR_DATABASE_FAILED",
                "message": "This file could not be stored; retry this file",
            })

    return {
        "project_id": str(project.id),
        "folder_id": str(folder.id),
        "accepted": all(item["accepted"] for item in results),
        "files": results,
    }

@router.post(
    "/{project_id}/documents/{document_id}/versions",
    status_code=status.HTTP_200_OK,
)
def upload_document_version(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    file: Annotated[UploadFile, File(...)],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Add an immutable quarantined version without replacing the current version."""
    # Read the folder scope first, then acquire locks in the global
    # Project -> Document order used by lifecycle and restore operations.
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _member_folder_access(db, project_id, document.folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Document versions can only be uploaded to active projects",
        )
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _ensure_folder_not_overdue(db, project.id, document.folder_id)

    try:
        file.file.seek(0, 2)
        size_bytes = file.file.tell()
        file.file.seek(0)
    except OSError:
        size_bytes = -1

    candidate = UploadCandidate(file.filename or "", size_bytes, file.file)
    policy = UploadPolicy(
        max_files=1,
        max_file_bytes=settings.max_upload_file_bytes,
        max_batch_bytes=settings.max_upload_batch_bytes,
    )
    checked = validate_upload_batch([candidate], policy).files[0]
    if not checked.accepted:
        return {
            "document_id": str(document.id),
            "accepted": False,
            "error_code": checked.error_code,
            "message": checked.message,
        }

    filename = PurePath(candidate.filename.replace("\\", "/")).name
    if len(filename) > 255:
        return {
            "document_id": str(document.id),
            "accepted": False,
            "error_code": "FILENAME_TOO_LONG",
            "message": "Filename must be 255 characters or fewer",
        }

    storage = LocalFileStorage(settings.private_storage_path)
    storage_key: str | None = None
    try:
        digest = hashlib.sha256()
        candidate.stream.seek(0)
        while chunk := candidate.stream.read(1024 * 1024):
            digest.update(chunk)
        candidate.stream.seek(0)
        storage_key = storage.store(candidate.stream)

        latest_version = db.scalar(
            select(func.max(DocumentVersion.version_number)).where(
                DocumentVersion.document_id == document.id
            )
        )
        version = DocumentVersion(
            document_id=document.id,
            version_number=(latest_version or 0) + 1,
            uploaded_by=user.id,
            original_filename=filename,
            storage_key=storage_key,
            detected_mime_type=checked.detected_mime_type or "application/octet-stream",
            size_bytes=candidate.size_bytes,
            sha256=digest.hexdigest(),
            scan_status="PENDING_SCAN",
            is_current=False,
        )
        db.add(version)
        db.commit()
        return {
            "document_id": str(document.id),
            "accepted": True,
            "version_id": str(version.id),
            "version_number": version.version_number,
            "scan_status": version.scan_status,
            "detected_mime_type": version.detected_mime_type,
            "size_bytes": version.size_bytes,
            "download_available": False,
        }
    except (SQLAlchemyError, OSError):
        db.rollback()
        if storage_key is not None:
            try:
                storage.delete(storage_key)
            except OSError:
                pass
        return {
            "document_id": str(document.id),
            "accepted": False,
            "error_code": "UPLOAD_STORAGE_OR_DATABASE_FAILED",
            "message": "This version could not be stored; retry the upload",
        }


@router.patch(
    "/{project_id}/documents/{document_id}/name",
    status_code=status.HTTP_200_OK,
)
def rename_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    body: DocumentRename,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Rename a document created by the active member within their writable folder scope."""
    # Read the folder scope first, then acquire locks in the global
    # Project -> Document order used by lifecycle and restore operations.
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _member_folder_access(db, project_id, document.folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(
            status_code=409, detail="Documents can only be renamed in active projects"
        )
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _ensure_folder_not_overdue(db, project.id, document.folder_id)
    if document.original_uploader_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found")

    document.display_name = body.display_name
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Document could not be renamed") from None
    db.refresh(document)
    return {
        "id": str(document.id),
        "project_id": str(document.project_id),
        "display_name": document.display_name,
    }


@router.delete(
    "/{project_id}/documents/{document_id}",
    status_code=status.HTTP_200_OK,
)
def soft_delete_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    body: DocumentDelete,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Soft-delete a member's own document without removing bytes or version history."""
    # Read the folder scope first, then acquire locks in the global
    # Project -> Document order used by lifecycle and restore operations.
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _member_folder_access(db, project_id, document.folder_id, user)
    project = _lock_project_for_member_write(db, project_id)
    if project.status != "ACTIVE":
        raise HTTPException(
            status_code=409, detail="Documents can only be deleted in active projects"
        )
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    _ensure_folder_not_overdue(db, project.id, document.folder_id)
    if document.original_uploader_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found")

    document.deleted_at = datetime.now(UTC)
    document.deleted_by = user.id
    document.deletion_reason = body.reason
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Document could not be deleted") from None
    return {
        "id": str(document.id),
        "deleted": "true",
        "deleted_at": document.deleted_at.isoformat(),
    }


@router.post(
    "/{project_id}/documents/{document_id}/restore",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_system_roles("ADMIN"))],
)
def restore_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    body: DocumentRestore,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Restore an eligible soft-deleted document; Admin actions are audited."""
    # Keep the project-first lock order used by document writes to avoid deadlocks.
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Documents can only be restored in active projects")

    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
        )
        .with_for_update()
    )
    if document is None or document.deleted_at is None:
        raise HTTPException(status_code=404, detail="Deleted document not found")

    now = datetime.now(UTC)
    deleted_at = document.deleted_at
    if deleted_at.tzinfo is None or deleted_at.utcoffset() is None:
        deleted_at = deleted_at.replace(tzinfo=UTC)
    if deleted_at > now or deleted_at < now - timedelta(days=90):
        raise HTTPException(status_code=409, detail="Document is outside the 90-day restore period")

    folder = db.scalar(
        select(ProjectFolder)
        .where(
            ProjectFolder.id == document.folder_id,
            ProjectFolder.project_id == project_id,
        )
        .with_for_update()
    )
    if (
        folder is None
        or folder.project_id != project.id
        or _folder_has_deleted_ancestor(db, project_id, folder.id)
    ):
        raise HTTPException(status_code=409, detail="The document's project or parent folder is no longer valid")

    current_version = db.scalar(
        select(DocumentVersion)
        .where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.is_current.is_(True),
            DocumentVersion.scan_status == "CLEAN",
            DocumentVersion.bytes_deleted_at.is_(None),
        )
        .with_for_update()
    )
    if current_version is None:
        raise HTTPException(status_code=409, detail="A clean current document version is not available")

    storage = LocalFileStorage(settings.private_storage_path)
    try:
        digest = hashlib.sha256()
        size_bytes = 0
        with storage.open(current_version.storage_key) as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
                size_bytes += len(chunk)
        if (
            size_bytes != current_version.size_bytes
            or digest.hexdigest() != current_version.sha256
        ):
            raise ValueError("Stored document failed its integrity check")
    except (OSError, ValueError):
        raise HTTPException(status_code=409, detail="Required document bytes are no longer available") from None

    audit = DocumentRestoreAudit(
        document_id=document.id,
        project_id=project.id,
        restored_by=user.id,
        restored_at=now,
        restore_reason=body.reason,
        prior_deleted_at=deleted_at,
        prior_deleted_by=document.deleted_by,
        prior_deletion_reason=document.deletion_reason,
    )
    document.deleted_at = None
    document.deleted_by = None
    document.deletion_reason = None
    db.add(audit)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Document could not be restored") from None

    return {
        "id": str(document.id),
        "project_id": str(document.project_id),
        "restored": "true",
        "restored_at": now.isoformat(),
    }


@router.get(
    "/{project_id}/documents/{document_id}/versions/{version_id}/download",
    response_class=StreamingResponse,
)
def download_document_version(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream a CLEAN document version to an authorized project user."""
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    version = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document.id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Document version not found")

    # Role-based download access never bypasses a deleted or foreign folder.
    folder = db.scalar(
        select(ProjectFolder).where(
            ProjectFolder.id == document.folder_id,
            ProjectFolder.project_id == project_id,
        )
    )
    if folder is None or _folder_has_deleted_ancestor(db, project_id, folder.id):
        raise HTTPException(status_code=404, detail="Document not found")

    is_admin = _has_role(db, user.id, "ADMIN")
    is_coordinator = db.scalar(
        select(ProjectCoordinatorAssignment.id).where(
            ProjectCoordinatorAssignment.project_id == project_id,
            ProjectCoordinatorAssignment.coordinator_user_id == user.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    ) is not None
    if not is_admin and not is_coordinator:
        _member_folder_access(db, project_id, document.folder_id, user)

    # Hide quarantined and infected versions, including their scan state, from download callers.
    if version.scan_status != "CLEAN":
        raise HTTPException(status_code=404, detail="Document version not found")
    if version.bytes_deleted_at is not None:
        raise HTTPException(status_code=410, detail="Document bytes are no longer available")

    storage = LocalFileStorage(settings.private_storage_path)
    try:
        stream = storage.open(version.storage_key)
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Document file not found") from None

    # Verify the stored object before sending response headers or any file bytes.
    digest = hashlib.sha256()
    size_bytes = 0
    try:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size_bytes += len(chunk)
        stream.seek(0)
    except (OSError, ValueError):
        stream.close()
        raise HTTPException(status_code=409, detail="Document file failed its integrity check") from None
    if size_bytes != version.size_bytes or digest.hexdigest() != version.sha256:
        stream.close()
        raise HTTPException(status_code=409, detail="Document file failed its integrity check")

    filename = PurePath(version.original_filename.replace("\\", "/")).name
    filename = "".join(
        character for character in filename if ord(character) >= 32 and ord(character) != 127
    )
    if not filename:
        filename = "download"
    ascii_filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename).strip("._") or "download"
    content_disposition = (
        f'attachment; filename="{ascii_filename}"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )

    def stream_chunks():
        try:
            while chunk := stream.read(1024 * 1024):
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(
        stream_chunks(),
        media_type=version.detected_mime_type,
        headers={
            "Content-Disposition": content_disposition,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
