"""Administration and read APIs for project templates and immutable versions."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    ProjectTemplate,
    TemplateFolder,
    TemplateFolderDependency,
    TemplateFolderRoleRequirement,
    TemplateFolderSchedule,
    TemplateVersion,
    TemplateWorkRole,
)

router = APIRouter(prefix="/templates", tags=["templates"])


class TemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Template name cannot be blank")
        return value


class TemplateUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Template name cannot be blank")
        return value


def _is_admin(db: Session, user_id: uuid.UUID) -> bool:
    return db.scalar(
        select(UserSystemRole.user_id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id == user_id, SystemRole.code == "ADMIN")
        .limit(1)
    ) is not None


def _require_admin(db: Session, user: User) -> None:
    if not _is_admin(db, user.id):
        raise HTTPException(status_code=403, detail="Administrator access required")


def _template_payload(db: Session, template: ProjectTemplate) -> dict:
    versions = db.scalars(
        select(TemplateVersion)
        .where(TemplateVersion.template_id == template.id)
        .order_by(TemplateVersion.version_number.desc())
    ).all()
    return {
        "id": str(template.id),
        "name": template.name,
        "description": template.description,
        "is_active": template.is_active,
        "created_by": str(template.created_by),
        "created_at": template.created_at,
        "updated_at": template.updated_at,
        "versions": [
            {
                "id": str(version.id),
                "version_number": version.version_number,
                "status": version.status,
                "published_by": str(version.published_by) if version.published_by else None,
                "published_at": version.published_at,
                "created_at": version.created_at,
            }
            for version in versions
        ],
    }


@router.get("")
def list_templates(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[dict]:
    if _is_admin(db, user.id):
        templates = db.scalars(
            select(ProjectTemplate).order_by(ProjectTemplate.name)
        ).all()
    else:
        templates = db.scalars(
            select(ProjectTemplate)
            .join(TemplateVersion, TemplateVersion.template_id == ProjectTemplate.id)
            .where(
                ProjectTemplate.is_active.is_(True),
                TemplateVersion.status == "PUBLISHED",
            )
            .distinct()
            .order_by(ProjectTemplate.name)
        ).all()
    payloads = [_template_payload(db, template) for template in templates]
    if not _is_admin(db, user.id):
        for payload in payloads:
            payload["versions"] = [
                item for item in payload["versions"] if item["status"] == "PUBLISHED"
            ]
    return payloads


@router.post("", status_code=status.HTTP_201_CREATED)
def create_template(
    body: TemplateCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    template = ProjectTemplate(
        name=body.name, description=body.description, created_by=user.id
    )
    db.add(template)
    db.flush()
    version = TemplateVersion(
        template_id=template.id, version_number=1, status="DRAFT"
    )
    db.add(version)
    db.commit()
    db.refresh(template)
    return _template_payload(db, template)


@router.get("/{template_id}")
def get_template(
    template_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    template = db.get(ProjectTemplate, template_id)
    if template is None or (
        not _is_admin(db, user.id)
        and not template.is_active
    ):
        raise HTTPException(status_code=404, detail="Template not found")
    payload = _template_payload(db, template)
    if not _is_admin(db, user.id):
        payload["versions"] = [
            item for item in payload["versions"] if item["status"] == "PUBLISHED"
        ]
    return payload


@router.patch("/{template_id}")
def update_template(
    template_id: uuid.UUID,
    body: TemplateUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    template = db.get(ProjectTemplate, template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    template.name = body.name
    template.description = body.description
    db.commit()
    db.refresh(template)
    return _template_payload(db, template)


@router.post("/{template_id}/versions", status_code=status.HTTP_201_CREATED)
def create_template_version(
    template_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    template = db.scalar(
        select(ProjectTemplate).where(ProjectTemplate.id == template_id).with_for_update()
    )
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    latest = db.scalar(
        select(TemplateVersion)
        .where(TemplateVersion.template_id == template_id)
        .order_by(TemplateVersion.version_number.desc())
        .limit(1)
    )
    version = TemplateVersion(
        template_id=template_id,
        version_number=(latest.version_number + 1) if latest else 1,
        status="DRAFT",
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return {
        "id": str(version.id),
        "template_id": str(template_id),
        "version_number": version.version_number,
        "status": version.status,
        "created_at": version.created_at,
    }


@router.get("/{template_id}/versions/{version_id}")
def get_template_version(
    template_id: uuid.UUID,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    version = db.scalar(
        select(TemplateVersion).where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template_id,
        )
    )
    template = db.get(ProjectTemplate, template_id)
    if version is None or template is None:
        raise HTTPException(status_code=404, detail="Template version not found")
    if not _is_admin(db, user.id) and (
        not template.is_active or version.status != "PUBLISHED"
    ):
        raise HTTPException(status_code=404, detail="Template version not found")

    folders = db.scalars(
        select(TemplateFolder)
        .where(TemplateFolder.template_version_id == version_id)
        .order_by(TemplateFolder.sort_order, TemplateFolder.name)
    ).all()
    roles = db.scalars(
        select(TemplateWorkRole)
        .where(TemplateWorkRole.template_version_id == version_id)
        .order_by(TemplateWorkRole.name)
    ).all()
    schedules = db.scalars(
        select(TemplateFolderSchedule).where(
            TemplateFolderSchedule.template_version_id == version_id
        )
    ).all()
    requirements = db.scalars(
        select(TemplateFolderRoleRequirement).where(
            TemplateFolderRoleRequirement.template_version_id == version_id
        )
    ).all()
    dependencies = db.scalars(
        select(TemplateFolderDependency).where(
            TemplateFolderDependency.template_version_id == version_id
        )
    ).all()
    return {
        "id": str(version.id),
        "template_id": str(template.id),
        "version_number": version.version_number,
        "status": version.status,
        "published_at": version.published_at,
        "folders": [
            {
                "id": str(folder.id),
                "parent_folder_id": str(folder.parent_folder_id) if folder.parent_folder_id else None,
                "name": folder.name,
                "description": folder.description,
                "sort_order": folder.sort_order,
                "schedule": next(
                    ({"duration_days": item.duration_days} for item in schedules
                     if item.template_folder_id == folder.id),
                    None,
                ),
                "required_roles": [
                    {
                        "work_role_id": str(item.template_work_role_id),
                        "is_required": item.is_required,
                    }
                    for item in requirements if item.template_folder_id == folder.id
                ],
            }
            for folder in folders
        ],
        "work_roles": [
            {"id": str(role.id), "name": role.name, "description": role.description}
            for role in roles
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


@router.post("/{template_id}/versions/{version_id}/publish")
def publish_template_version(
    template_id: uuid.UUID,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    version = db.scalar(
        select(TemplateVersion)
        .where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template_id,
        )
        .with_for_update()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Template version not found")
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Only draft versions can be published")

    folders = db.scalars(
        select(TemplateFolder).where(TemplateFolder.template_version_id == version_id)
    ).all()
    folder_ids = {folder.id for folder in folders}
    if not folders:
        raise HTTPException(status_code=409, detail="A template must contain at least one folder")

    schedules = db.scalars(
        select(TemplateFolderSchedule).where(
            TemplateFolderSchedule.template_version_id == version_id
        )
    ).all()
    scheduled_ids = {item.template_folder_id for item in schedules}
    if folder_ids != scheduled_ids:
        raise HTTPException(
            status_code=409,
            detail="Every template folder must have exactly one positive-duration schedule",
        )

    roles = db.scalars(
        select(TemplateWorkRole).where(TemplateWorkRole.template_version_id == version_id)
    ).all()
    requirements = db.scalars(
        select(TemplateFolderRoleRequirement).where(
            TemplateFolderRoleRequirement.template_version_id == version_id
        )
    ).all()
    if roles and not requirements:
        raise HTTPException(status_code=409, detail="Template work roles must be mapped to folders")
    if any(
        item.template_folder_id not in folder_ids
        or item.template_work_role_id not in {role.id for role in roles}
        for item in requirements
    ):
        raise HTTPException(status_code=409, detail="Template role mapping is invalid")

    dependencies = db.scalars(
        select(TemplateFolderDependency).where(
            TemplateFolderDependency.template_version_id == version_id
        )
    ).all()
    graph = {folder_id: [] for folder_id in folder_ids}
    indegree = {folder_id: 0 for folder_id in folder_ids}
    for dependency in dependencies:
        if dependency.predecessor_folder_id not in folder_ids or dependency.successor_folder_id not in folder_ids:
            raise HTTPException(status_code=409, detail="Template dependency references an unknown folder")
        graph[dependency.predecessor_folder_id].append(dependency.successor_folder_id)
        indegree[dependency.successor_folder_id] += 1
    queue = [folder_id for folder_id, degree in indegree.items() if degree == 0]
    visited = 0
    while queue:
        current = queue.pop()
        visited += 1
        for successor in graph[current]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                queue.append(successor)
    if visited != len(folder_ids):
        raise HTTPException(status_code=409, detail="Template dependencies contain a cycle")

    now = datetime.now(UTC)
    version.status = "PUBLISHED"
    version.published_by = user.id
    version.published_at = now
    db.commit()
    return {
        "id": str(version.id),
        "template_id": str(template_id),
        "version_number": version.version_number,
        "status": version.status,
        "published_by": str(user.id),
        "published_at": now,
    }


@router.post("/{template_id}/versions/{version_id}/archive")
def archive_template_version(
    template_id: uuid.UUID,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    version = db.scalar(
        select(TemplateVersion)
        .where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template_id,
        )
        .with_for_update()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Template version not found")
    if version.status != "PUBLISHED":
        raise HTTPException(status_code=409, detail="Only published versions can be archived")
    version.status = "ARCHIVED"
    db.commit()
    return {"id": str(version.id), "status": version.status}


@router.patch("/{template_id}/status")
def set_template_status(
    template_id: uuid.UUID,
    active: bool,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    template = db.get(ProjectTemplate, template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    if active and db.scalar(
        select(TemplateVersion.id).where(
            TemplateVersion.template_id == template_id,
            TemplateVersion.status == "PUBLISHED",
        ).limit(1)
    ) is None:
        raise HTTPException(status_code=409, detail="An active template needs a published version")
    template.is_active = active
    db.commit()
    return {"id": str(template.id), "is_active": template.is_active}
