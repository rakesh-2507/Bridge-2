"""Project and folder scoped authorization dependencies."""

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
)


def _uuid(value: str | uuid.UUID) -> uuid.UUID:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=404, detail="Resource not found") from None


def _has_system_role(db: Session, user_id: uuid.UUID, role_code: str) -> bool:
    return db.scalar(
        select(UserSystemRole.user_id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id == user_id, SystemRole.code == role_code)
        .limit(1)
    ) is not None


def require_project_coordinator(project_id: str) -> Callable:
    """Require COORDINATOR system role and active Coordinator assignment."""
    target_id = _uuid(project_id)

    def dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        assignment = db.scalar(
            select(ProjectCoordinatorAssignment.id)
            .join(Project, Project.id == ProjectCoordinatorAssignment.project_id)
            .where(
                Project.id == target_id,
                ProjectCoordinatorAssignment.coordinator_user_id == user.id,
                ProjectCoordinatorAssignment.is_active.is_(True),
            )
        )
        if assignment is None or not _has_system_role(db, user.id, "COORDINATOR"):
            raise HTTPException(status_code=404, detail="Project not found")
        return user

    return dependency


def require_project_member(project_id: str) -> Callable:
    """Require PROJECT_MEMBER system role and active project membership."""
    target_id = _uuid(project_id)

    def dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        membership = db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == target_id,
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        )
        if membership is None or not _has_system_role(db, user.id, "PROJECT_MEMBER"):
            raise HTTPException(status_code=404, detail="Project not found")
        return user

    return dependency


def _folder_has_deleted_ancestor(db: Session, folder: ProjectFolder) -> bool:
    """Return whether this folder or any ancestor has been soft-deleted."""
    ancestors = select(ProjectFolder.id, ProjectFolder.parent_folder_id).where(
        ProjectFolder.id == folder.id,
        ProjectFolder.project_id == folder.project_id,
    ).cte(name="scope_folder_ancestors", recursive=True)
    ancestors = ancestors.union(
        select(ProjectFolder.id, ProjectFolder.parent_folder_id)
        .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
        .where(ProjectFolder.project_id == folder.project_id)
    )
    return db.scalar(
        select(ProjectFolder.id)
        .join(ancestors, ancestors.c.id == ProjectFolder.id)
        .where(ProjectFolder.deleted_at.is_not(None))
        .limit(1)
    ) is not None


def require_folder_access(folder_id: str) -> Callable:
    """Require direct or inherited folder access in an active project membership.

    Inherited access is browse-scope only. It does not grant Key Person authority.
    Lifecycle and operation-specific write rules must be enforced separately.
    """
    target_id = _uuid(folder_id)

    def dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProjectFolder:
        folder = db.get(ProjectFolder, target_id)
        if folder is None or _folder_has_deleted_ancestor(db, folder):
            raise HTTPException(status_code=404, detail="Folder not found")
        membership = db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == folder.project_id,
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        )
        if membership is None or not _has_system_role(db, user.id, "PROJECT_MEMBER"):
            raise HTTPException(status_code=404, detail="Folder not found")

        ancestors = select(ProjectFolder.id, ProjectFolder.parent_folder_id).where(
            ProjectFolder.id == folder.id,
            ProjectFolder.project_id == folder.project_id,
        ).cte(name="folder_ancestors", recursive=True)
        ancestors = ancestors.union(
            select(ProjectFolder.id, ProjectFolder.parent_folder_id)
            .join(ancestors, ProjectFolder.id == ancestors.c.parent_folder_id)
            .where(ProjectFolder.project_id == folder.project_id)
        )
        assignment_id = db.scalar(
            select(FolderAssignment.id)
            .join(ancestors, ancestors.c.id == FolderAssignment.project_folder_id)
            .where(
                FolderAssignment.project_id == folder.project_id,
                FolderAssignment.project_member_id == membership,
                FolderAssignment.status == "ACTIVE",
            )
            .limit(1)
        )
        if assignment_id is None:
            raise HTTPException(status_code=404, detail="Folder not found")
        return folder

    return dependency


def require_exact_key_person(folder_id: str) -> Callable:
    """Require PROJECT_MEMBER role and direct Key Person status on exact official folder."""
    target_id = _uuid(folder_id)

    def dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProjectFolder:
        folder = db.get(ProjectFolder, target_id)
        if folder is None or _folder_has_deleted_ancestor(db, folder):
            raise HTTPException(status_code=404, detail="Folder not found")
        membership = db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == folder.project_id,
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        )
        if membership is None or not _has_system_role(db, user.id, "PROJECT_MEMBER"):
            raise HTTPException(status_code=404, detail="Folder not found")
        if folder.folder_source != "TEMPLATE":
            raise HTTPException(status_code=403, detail="Member-created folders have no official Key Person progress")
        key_person_id = db.scalar(
            select(FolderAssignment.id)
            .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
            .where(
                FolderAssignment.project_folder_id == target_id,
                FolderAssignment.project_id == folder.project_id,
                FolderAssignment.status == "ACTIVE",
                FolderAssignment.is_key_person.is_(True),
                ProjectMember.user_id == user.id,
                ProjectMember.status == "ACTIVE",
            )
        )
        if key_person_id is None:
            raise HTTPException(status_code=403, detail="Only this folder's active Key Person may perform this action")
        return folder

    return dependency
