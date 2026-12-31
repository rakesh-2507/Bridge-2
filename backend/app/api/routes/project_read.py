"""Read-only project folder and document APIs."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.document import Document, DocumentVersion
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectRoleAssignment,
    TemplateWorkRole,
)

router = APIRouter(prefix="/projects", tags=["project workspace"])


def _has_role(db: Session, user_id: uuid.UUID, code: str) -> bool:
    return db.scalar(
        select(UserSystemRole.user_id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id == user_id, SystemRole.code == code)
        .limit(1)
    ) is not None


def _folder_has_deleted_ancestor(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID
) -> bool:
    ancestors = select(
        ProjectFolder.id, ProjectFolder.parent_folder_id
    ).where(
        ProjectFolder.id == folder_id,
        ProjectFolder.project_id == project_id,
    ).cte(name="read_folder_ancestors", recursive=True)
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


def _project_read_scope(
    db: Session, project_id: uuid.UUID, user: User
) -> tuple[Project, uuid.UUID | None]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if _has_role(db, user.id, "ADMIN"):
        return project, None
    if _has_role(db, user.id, "COORDINATOR"):
        assigned = db.scalar(
            select(ProjectCoordinatorAssignment.id).where(
                ProjectCoordinatorAssignment.project_id == project_id,
                ProjectCoordinatorAssignment.coordinator_user_id == user.id,
                ProjectCoordinatorAssignment.is_active.is_(True),
            )
        )
        if assigned is not None:
            return project, None
    if _has_role(db, user.id, "PROJECT_MEMBER"):
        member = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        )
        if member is not None:
            return project, member.id
    raise HTTPException(status_code=404, detail="Project not found")


def _member_can_access_folder(
    db: Session, project_id: uuid.UUID, folder_id: uuid.UUID, member_id: uuid.UUID
) -> bool:
    if _folder_has_deleted_ancestor(db, project_id, folder_id):
        return False
    ancestors = select(
        ProjectFolder.id, ProjectFolder.parent_folder_id
    ).where(
        ProjectFolder.id == folder_id,
        ProjectFolder.project_id == project_id,
    ).cte(name="assigned_folder_ancestors", recursive=True)
    ancestors = ancestors.union(
        select(ProjectFolder.id, ProjectFolder.parent_folder_id)
        .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
        .where(ProjectFolder.project_id == project_id)
    )
    return db.scalar(
        select(FolderAssignment.id)
        .join(ancestors, ancestors.c.id == FolderAssignment.project_folder_id)
        .where(
            FolderAssignment.project_id == project_id,
            FolderAssignment.project_member_id == member_id,
            FolderAssignment.status == "ACTIVE",
        )
        .limit(1)
    ) is not None


@router.get("/{project_id}/folders")
def list_project_folders(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    _, member_id = _project_read_scope(db, project_id, user)
    folders = db.scalars(
        select(ProjectFolder)
        .where(
            ProjectFolder.project_id == project_id,
            ProjectFolder.deleted_at.is_(None),
        )
        .order_by(ProjectFolder.parent_folder_id, ProjectFolder.name)
    ).all()
    schedules = {
        item.project_folder_id: item
        for item in db.scalars(
            select(FolderSchedule).where(FolderSchedule.project_id == project_id)
        ).all()
    }
    result = []
    for folder in folders:
        if _folder_has_deleted_ancestor(db, project_id, folder.id):
            continue
        if member_id is not None and not _member_can_access_folder(
            db, project_id, folder.id, member_id
        ):
            continue
        schedule = schedules.get(folder.id)
        assignments = db.scalars(
            select(FolderAssignment).where(
                FolderAssignment.project_id == project_id,
                FolderAssignment.project_folder_id == folder.id,
                FolderAssignment.status == "ACTIVE",
            )
        ).all()
        result.append(
            {
                "id": str(folder.id),
                "project_id": str(folder.project_id),
                "parent_folder_id": str(folder.parent_folder_id) if folder.parent_folder_id else None,
                "name": folder.name,
                "folder_source": folder.folder_source,
                "created_by": str(folder.created_by) if folder.created_by else None,
                "schedule": (
                    {
                        "planned_start_date": schedule.planned_start_date,
                        "planned_end_date": schedule.planned_end_date,
                        "duration_days": schedule.duration_days,
                        "progress_percentage": schedule.progress_percentage,
                        "schedule_state": schedule.schedule_state,
                    }
                    if schedule
                    else None
                ),
                "assignments": [
                    {
                        "id": str(item.id),
                        "project_member_id": str(item.project_member_id),
                        "is_key_person": item.is_key_person,
                    }
                    for item in assignments
                ],
            }
        )
    return result


@router.get("/{project_id}/folders/{folder_id}/assignments/history")
def list_folder_assignment_history(
    project_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return current and revoked assignments to a folder for its Coordinator or an Admin."""
    _, member_id = _project_read_scope(db, project_id, user)
    if member_id is not None:
        raise HTTPException(status_code=404, detail="Folder not found")

    folder = db.scalar(
        select(ProjectFolder).where(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project_id,
            ProjectFolder.deleted_at.is_(None),
        )
    )
    if folder is None or _folder_has_deleted_ancestor(db, project_id, folder_id):
        raise HTTPException(status_code=404, detail="Folder not found")

    records = db.execute(
        select(FolderAssignment, ProjectMember, User)
        .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            FolderAssignment.project_id == project_id,
            FolderAssignment.project_folder_id == folder_id,
        )
        .order_by(
            FolderAssignment.ended_at.desc().nulls_last(),
            FolderAssignment.assigned_at.desc(),
            FolderAssignment.id.desc(),
        )
    ).all()
    return [
        {
            "id": str(assignment.id),
            "project_id": str(assignment.project_id),
            "project_folder_id": str(assignment.project_folder_id),
            "project_member_id": str(member.id),
            "member_user_id": str(member_user.id),
            "member_name": member_user.full_name,
            "assigned_by": str(assignment.assigned_by) if assignment.assigned_by else None,
            "assigned_at": assignment.assigned_at,
            "ended_at": assignment.ended_at,
            "status": assignment.status,
            "is_key_person": assignment.is_key_person,
        }
        for assignment, member, member_user in records
    ]


@router.get("/{project_id}/work-roles")
def list_project_work_roles(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return the template work-role catalogue and visible project assignments."""
    project, member_id = _project_read_scope(db, project_id, user)
    roles = db.scalars(
        select(TemplateWorkRole)
        .where(TemplateWorkRole.template_version_id == project.template_version_id)
        .order_by(TemplateWorkRole.name, TemplateWorkRole.id)
    ).all()
    query = (
        select(ProjectRoleAssignment, ProjectMember, User, TemplateWorkRole)
        .join(ProjectMember, ProjectMember.id == ProjectRoleAssignment.project_member_id)
        .join(User, User.id == ProjectMember.user_id)
        .join(TemplateWorkRole, TemplateWorkRole.id == ProjectRoleAssignment.template_work_role_id)
        .where(ProjectRoleAssignment.project_id == project_id)
    )
    if member_id is not None:
        query = query.where(ProjectRoleAssignment.project_member_id == member_id)
    assignments = db.execute(
        query.order_by(
            ProjectRoleAssignment.assigned_at,
            ProjectRoleAssignment.id,
        )
    ).all()
    return {
        "roles": [
            {
                "id": str(role.id),
                "name": role.name,
                "description": role.description,
            }
            for role in roles
        ],
        "assignments": [
            {
                "id": str(assignment.id),
                "project_member_id": str(member.id),
                "member_name": member_user.full_name,
                "member_email": member_user.email,
                "template_work_role_id": str(role.id),
                "work_role_name": role.name,
                "status": assignment.status,
                "assigned_at": assignment.assigned_at,
            }
            for assignment, member, member_user, role in assignments
        ],
    }


@router.get("/{project_id}/documents")
def list_project_documents(
    project_id: uuid.UUID,
    folder_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    _, member_id = _project_read_scope(db, project_id, user)
    folders_query = select(ProjectFolder.id).where(
        ProjectFolder.project_id == project_id,
        ProjectFolder.deleted_at.is_(None),
    )
    if folder_id is not None:
        folders_query = folders_query.where(ProjectFolder.id == folder_id)
    folder_ids = [
        item
        for item in db.scalars(folders_query).all()
        if not _folder_has_deleted_ancestor(db, project_id, item)
    ]
    if folder_id is not None and not folder_ids:
        raise HTTPException(status_code=404, detail="Folder not found")
    if member_id is not None:
        folder_ids = [
            item for item in folder_ids
            if _member_can_access_folder(db, project_id, item, member_id)
        ]
        if folder_id is not None and not folder_ids:
            raise HTTPException(status_code=404, detail="Folder not found")
    if not folder_ids:
        return []
    documents = db.scalars(
        select(Document)
        .where(
            Document.project_id == project_id,
            Document.folder_id.in_(folder_ids),
            Document.deleted_at.is_(None),
        )
        .order_by(Document.updated_at.desc())
    ).all()
    result = []
    for document in documents:
        versions = db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.version_number.desc())
        ).all()
        result.append(
            {
                "id": str(document.id),
                "project_id": str(document.project_id),
                "folder_id": str(document.folder_id),
                "display_name": document.display_name,
                "original_filename": document.original_filename,
                "created_at": document.created_at,
                "updated_at": document.updated_at,
                "versions": [
                    {
                        "id": str(version.id),
                        "version_number": version.version_number,
                        "original_filename": version.original_filename,
                        "size_bytes": version.size_bytes,
                        "detected_mime_type": version.detected_mime_type,
                        "scan_status": version.scan_status,
                        "is_current": version.is_current,
                        "bytes_available": version.bytes_deleted_at is None,
                        "created_at": version.created_at,
                    }
                    for version in versions
                ],
            }
        )
    return result
