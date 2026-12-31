"""Administration and read APIs for project templates and immutable versions."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    Project,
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


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Permanently delete an unused, inactive template and its version structure."""
    _require_admin(db, user)
    template = db.scalar(
        select(ProjectTemplate)
        .where(ProjectTemplate.id == template_id)
        .with_for_update()
    )
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    if template.is_active:
        raise HTTPException(
            status_code=409,
            detail="Deactivate the template before permanently deleting it.",
        )

    versions = db.scalars(
        select(TemplateVersion)
        .where(TemplateVersion.template_id == template_id)
        .with_for_update()
    ).all()
    version_ids = [item.id for item in versions]
    if version_ids:
        linked_projects = db.scalar(
            select(func.count(Project.id)).where(
                Project.template_version_id.in_(version_ids)
            )
        ) or 0
        if linked_projects:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"This template is used by {linked_projects} project(s). "
                    "It cannot be permanently deleted because project history, "
                    "folders, assignments and audit records must be preserved. "
                    "Keep it inactive or archived instead."
                ),
            )

        folder_ids = db.scalars(
            select(TemplateFolder.id).where(
                TemplateFolder.template_version_id.in_(version_ids)
            )
        ).all()
        db.execute(delete(TemplateFolderDependency).where(
            TemplateFolderDependency.template_version_id.in_(version_ids)
        ))
        db.execute(delete(TemplateFolderRoleRequirement).where(
            TemplateFolderRoleRequirement.template_version_id.in_(version_ids)
        ))
        db.execute(delete(TemplateFolderSchedule).where(
            TemplateFolderSchedule.template_version_id.in_(version_ids)
        ))

        # Self-referencing parent links are RESTRICT; delete leaves first.
        remaining = set(folder_ids)
        while remaining:
            parents_with_children = set(db.scalars(
                select(TemplateFolder.parent_folder_id).where(
                    TemplateFolder.id.in_(remaining),
                    TemplateFolder.parent_folder_id.in_(remaining),
                )
            ).all())
            leaves = remaining - parents_with_children
            if not leaves:
                raise HTTPException(
                    status_code=409,
                    detail="The template folder hierarchy is invalid and cannot be safely deleted.",
                )
            db.execute(delete(TemplateFolder).where(TemplateFolder.id.in_(leaves)))
            remaining -= leaves

        db.execute(delete(TemplateWorkRole).where(
            TemplateWorkRole.template_version_id.in_(version_ids)
        ))
        db.execute(delete(TemplateVersion).where(
            TemplateVersion.id.in_(version_ids)
        ))

    db.delete(template)
    db.commit()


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




class TemplateFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=5000)
    parent_folder_id: uuid.UUID | None = None
    sort_order: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Folder name cannot be blank")
        return value


class TemplateFolderUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=5000)
    parent_folder_id: uuid.UUID | None = None
    sort_order: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Folder name cannot be blank")
        return value


class TemplateWorkRoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Work role name cannot be blank")
        return value


class TemplateScheduleUpsert(BaseModel):
    duration_days: int = Field(gt=0, le=36500)


class TemplateRoleRequirementCreate(BaseModel):
    template_work_role_id: uuid.UUID
    is_required: bool = True


class TemplateDependencyCreate(BaseModel):
    predecessor_folder_id: uuid.UUID
    successor_folder_id: uuid.UUID
    dependency_type: str = "FS"
    lag_days: int = Field(default=0, ge=0, le=36500)

    @field_validator("dependency_type")
    @classmethod
    def only_finish_to_start(cls, value: str) -> str:
        if value != "FS":
            raise ValueError("Only Finish-to-Start dependencies are supported")
        return value


def _draft_template_version(
    db: Session, template_id: uuid.UUID, version_id: uuid.UUID
) -> TemplateVersion:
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
        raise HTTPException(status_code=409, detail="Only draft template versions can be edited")
    return version


def _ensure_folder_parent(
    db: Session, version_id: uuid.UUID, parent_id: uuid.UUID | None,
    folder_id: uuid.UUID | None = None,
) -> None:
    if parent_id is None:
        return
    if parent_id == folder_id or db.scalar(
        select(TemplateFolder.id).where(
            TemplateFolder.id == parent_id,
            TemplateFolder.template_version_id == version_id,
        )
    ) is None:
        raise HTTPException(status_code=422, detail="Parent folder must belong to this template version")
    if folder_id is not None:
        descendants = {folder_id}
        frontier = [folder_id]
        while frontier:
            children = db.scalars(
                select(TemplateFolder.id).where(
                    TemplateFolder.template_version_id == version_id,
                    TemplateFolder.parent_folder_id.in_(frontier),
                )
            ).all()
            new_children = [item for item in children if item not in descendants]
            descendants.update(new_children)
            frontier = new_children
        if parent_id in descendants:
            raise HTTPException(status_code=409, detail="Folder hierarchy cannot contain a cycle")


@router.post("/{template_id}/versions/{version_id}/folders", status_code=status.HTTP_201_CREATED)
def create_template_folder(
    template_id: uuid.UUID, version_id: uuid.UUID, body: TemplateFolderCreate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    _ensure_folder_parent(db, version_id, body.parent_folder_id)
    folder = TemplateFolder(
        template_version_id=version_id, parent_folder_id=body.parent_folder_id,
        name=body.name, description=body.description, sort_order=body.sort_order,
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return {
        "id": str(folder.id), "template_version_id": str(version_id),
        "parent_folder_id": str(folder.parent_folder_id) if folder.parent_folder_id else None,
        "name": folder.name, "description": folder.description, "sort_order": folder.sort_order,
    }


@router.patch("/{template_id}/versions/{version_id}/folders/{folder_id}")
def update_template_folder(
    template_id: uuid.UUID, version_id: uuid.UUID, folder_id: uuid.UUID,
    body: TemplateFolderUpdate, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    folder = db.scalar(select(TemplateFolder).where(
        TemplateFolder.id == folder_id, TemplateFolder.template_version_id == version_id
    ))
    if folder is None:
        raise HTTPException(status_code=404, detail="Template folder not found")
    _ensure_folder_parent(db, version_id, body.parent_folder_id, folder_id)
    folder.name = body.name
    folder.description = body.description
    folder.parent_folder_id = body.parent_folder_id
    folder.sort_order = body.sort_order
    db.commit()
    return {"id": str(folder.id), "name": folder.name, "parent_folder_id": str(folder.parent_folder_id) if folder.parent_folder_id else None, "sort_order": folder.sort_order}


@router.post("/{template_id}/versions/{version_id}/work-roles", status_code=status.HTTP_201_CREATED)
def create_template_work_role(
    template_id: uuid.UUID, version_id: uuid.UUID, body: TemplateWorkRoleCreate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    duplicate = db.scalar(select(TemplateWorkRole.id).where(
        TemplateWorkRole.template_version_id == version_id,
        TemplateWorkRole.name == body.name,
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="Work role name already exists in this version")
    role = TemplateWorkRole(
        template_version_id=version_id, name=body.name, description=body.description
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return {"id": str(role.id), "name": role.name, "description": role.description}


@router.put("/{template_id}/versions/{version_id}/folders/{folder_id}/schedule")
def upsert_template_folder_schedule(
    template_id: uuid.UUID, version_id: uuid.UUID, folder_id: uuid.UUID,
    body: TemplateScheduleUpsert, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    folder = db.scalar(select(TemplateFolder.id).where(
        TemplateFolder.id == folder_id, TemplateFolder.template_version_id == version_id
    ))
    if folder is None:
        raise HTTPException(status_code=404, detail="Template folder not found")
    schedule = db.scalar(select(TemplateFolderSchedule).where(
        TemplateFolderSchedule.template_folder_id == folder_id
    ))
    if schedule is None:
        schedule = TemplateFolderSchedule(
            template_version_id=version_id, template_folder_id=folder_id,
            duration_days=body.duration_days,
        )
        db.add(schedule)
    else:
        schedule.duration_days = body.duration_days
    db.commit()
    db.refresh(schedule)
    return {"id": str(schedule.id), "template_folder_id": str(folder_id), "duration_days": schedule.duration_days}


@router.post("/{template_id}/versions/{version_id}/folders/{folder_id}/role-requirements", status_code=status.HTTP_201_CREATED)
def create_template_role_requirement(
    template_id: uuid.UUID, version_id: uuid.UUID, folder_id: uuid.UUID,
    body: TemplateRoleRequirementCreate, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    folder_exists = db.scalar(select(TemplateFolder.id).where(
        TemplateFolder.id == folder_id, TemplateFolder.template_version_id == version_id
    ))
    role_exists = db.scalar(select(TemplateWorkRole.id).where(
        TemplateWorkRole.id == body.template_work_role_id,
        TemplateWorkRole.template_version_id == version_id,
    ))
    if folder_exists is None or role_exists is None:
        raise HTTPException(status_code=404, detail="Folder or work role not found in this version")
    duplicate = db.scalar(select(TemplateFolderRoleRequirement.id).where(
        TemplateFolderRoleRequirement.template_folder_id == folder_id,
        TemplateFolderRoleRequirement.template_work_role_id == body.template_work_role_id,
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="Role requirement already exists")
    requirement = TemplateFolderRoleRequirement(
        template_version_id=version_id, template_folder_id=folder_id,
        template_work_role_id=body.template_work_role_id, is_required=body.is_required,
    )
    db.add(requirement)
    db.commit()
    return {"id": str(requirement.id), "template_folder_id": str(folder_id), "template_work_role_id": str(body.template_work_role_id), "is_required": requirement.is_required}


@router.post("/{template_id}/versions/{version_id}/dependencies", status_code=status.HTTP_201_CREATED)
def create_template_dependency(
    template_id: uuid.UUID, version_id: uuid.UUID, body: TemplateDependencyCreate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    folder_ids = set(db.scalars(select(TemplateFolder.id).where(
        TemplateFolder.template_version_id == version_id
    )).all())
    if body.predecessor_folder_id not in folder_ids or body.successor_folder_id not in folder_ids:
        raise HTTPException(status_code=404, detail="Dependency folders must belong to this version")
    if body.predecessor_folder_id == body.successor_folder_id:
        raise HTTPException(status_code=422, detail="A folder cannot depend on itself")
    duplicate = db.scalar(select(TemplateFolderDependency.id).where(
        TemplateFolderDependency.template_version_id == version_id,
        TemplateFolderDependency.predecessor_folder_id == body.predecessor_folder_id,
        TemplateFolderDependency.successor_folder_id == body.successor_folder_id,
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="Dependency already exists")
    edges = db.execute(select(
        TemplateFolderDependency.predecessor_folder_id,
        TemplateFolderDependency.successor_folder_id,
    ).where(TemplateFolderDependency.template_version_id == version_id)).all()
    graph = {folder_id: [] for folder_id in folder_ids}
    for predecessor, successor in edges:
        graph[predecessor].append(successor)
    graph[body.predecessor_folder_id].append(body.successor_folder_id)
    visiting: set[uuid.UUID] = set()
    visited: set[uuid.UUID] = set()

    def has_cycle(node: uuid.UUID) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        if any(has_cycle(child) for child in graph[node]):
            return True
        visiting.remove(node)
        visited.add(node)
        return False

    if any(has_cycle(node) for node in folder_ids):
        raise HTTPException(status_code=409, detail="Dependency would create a cycle")
    dependency = TemplateFolderDependency(
        template_version_id=version_id,
        predecessor_folder_id=body.predecessor_folder_id,
        successor_folder_id=body.successor_folder_id,
        dependency_type=body.dependency_type, lag_days=body.lag_days,
    )
    db.add(dependency)
    db.commit()
    return {"id": str(dependency.id), "predecessor_folder_id": str(dependency.predecessor_folder_id), "successor_folder_id": str(dependency.successor_folder_id), "dependency_type": dependency.dependency_type, "lag_days": dependency.lag_days}


@router.delete("/{template_id}/versions/{version_id}/dependencies/{dependency_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template_dependency(
    template_id: uuid.UUID, version_id: uuid.UUID, dependency_id: uuid.UUID,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> None:
    _require_admin(db, user)
    _draft_template_version(db, template_id, version_id)
    dependency = db.scalar(select(TemplateFolderDependency).where(
        TemplateFolderDependency.id == dependency_id,
        TemplateFolderDependency.template_version_id == version_id,
    ))
    if dependency is None:
        raise HTTPException(status_code=404, detail="Template dependency not found")
    db.delete(dependency)
    db.commit()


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
