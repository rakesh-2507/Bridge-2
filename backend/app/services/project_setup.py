"""Project template instantiation, role-based folder assignment, and activation."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectRoleAssignment,
    ScheduleDependency,
    TemplateFolder,
    TemplateFolderDependency,
    TemplateFolderRoleRequirement,
    TemplateFolderSchedule,
    TemplateVersion,
)
from app.services.scheduling import calculate_fs_schedule


def _active_project_member_ids(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """Return active memberships whose users are active Project Members."""
    return set(
        db.scalars(
            select(ProjectMember.id)
            .join(User, User.id == ProjectMember.user_id)
            .join(UserSystemRole, UserSystemRole.user_id == User.id)
            .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.status == "ACTIVE",
                User.is_active.is_(True),
                SystemRole.code == "PROJECT_MEMBER",
            )
        ).all()
    )


class ProjectSetupError(ValueError):
    """Raised when a project cannot be instantiated or activated safely."""


def instantiate_project_template(db: Session, project_id: uuid.UUID) -> Project:
    """Copy a published template's folders and schedule into a draft project.

    The caller owns the transaction. This function flushes but never commits.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise ProjectSetupError("Project not found")
    if project.status != "DRAFT":
        raise ProjectSetupError("Only draft projects can be instantiated")

    existing_folder = db.scalar(
        select(ProjectFolder.id).where(ProjectFolder.project_id == project.id).limit(1)
    )
    if existing_folder is not None:
        raise ProjectSetupError("Project template has already been instantiated")

    version = db.get(TemplateVersion, project.template_version_id)
    if version is None or version.status != "PUBLISHED":
        raise ProjectSetupError("Project must reference a published template version")

    template_folders = db.scalars(
        select(TemplateFolder)
        .where(TemplateFolder.template_version_id == version.id)
        .order_by(TemplateFolder.sort_order, TemplateFolder.name, TemplateFolder.id)
    ).all()
    if not template_folders:
        raise ProjectSetupError("Published template must contain at least one folder")

    folder_ids = {folder.id for folder in template_folders}
    schedules = db.scalars(
        select(TemplateFolderSchedule).where(
            TemplateFolderSchedule.template_version_id == version.id
        )
    ).all()
    durations = {str(item.template_folder_id): item.duration_days for item in schedules}
    if set(durations) != {str(folder_id) for folder_id in folder_ids}:
        raise ProjectSetupError("Every template folder must have exactly one schedule duration")

    template_dependencies = db.scalars(
        select(TemplateFolderDependency).where(
            TemplateFolderDependency.template_version_id == version.id
        )
    ).all()
    dependencies = [
        (str(item.predecessor_folder_id), str(item.successor_folder_id), item.lag_days)
        for item in template_dependencies
    ]
    parent_by_folder = {
        str(folder.id): str(folder.parent_folder_id)
        for folder in template_folders
        if folder.parent_folder_id is not None
    }
    try:
        calculated = calculate_fs_schedule(
            project.start_date, durations, dependencies, parent_by_folder
        )
    except ValueError as exc:
        raise ProjectSetupError(str(exc)) from exc

    project_folder_ids = {folder.id: uuid.uuid4() for folder in template_folders}
    for folder in template_folders:
        db.add(
            ProjectFolder(
                id=project_folder_ids[folder.id],
                project_id=project.id,
                template_version_id=version.id,
                parent_folder_id=(
                    project_folder_ids[folder.parent_folder_id]
                    if folder.parent_folder_id is not None
                    else None
                ),
                name=folder.name,
                description=folder.description,
                folder_source="TEMPLATE",
                template_folder_id=folder.id,
                sort_order=folder.sort_order,
            )
        )
    db.flush()

    for template_folder_id, project_folder_id in project_folder_ids.items():
        start, end = calculated[str(template_folder_id)]
        duration = durations[str(template_folder_id)]
        db.add(
            FolderSchedule(
                project_id=project.id,
                project_folder_id=project_folder_id,
                folder_source="TEMPLATE",
                planned_start_date=start,
                planned_end_date=end,
                duration_days=duration,
                baseline_duration_days=None,
            )
        )

    for dependency in template_dependencies:
        db.add(
            ScheduleDependency(
                project_id=project.id,
                predecessor_folder_id=project_folder_ids[dependency.predecessor_folder_id],
                successor_folder_id=project_folder_ids[dependency.successor_folder_id],
                dependency_type="FS",
                lag_days=dependency.lag_days,
            )
        )

    project.calculated_end_date = max(end for _, end in calculated.values())
    db.flush()
    return project


def synchronize_role_folder_assignments(
    db: Session, project_id: uuid.UUID, assigned_by: uuid.UUID | None = None
) -> int:
    """Create missing direct folder assignments from active project work-role mappings.

    Existing manual assignments are preserved. A sole active assignee is made Key Person
    automatically; folders with multiple assignees require an explicit Key Person choice.
    Returns the number of new folder assignments.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise ProjectSetupError("Project not found")
    if project.status != "DRAFT":
        raise ProjectSetupError("Role-based assignments can only be synchronized in draft")

    folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    folder_by_template_id = {folder.template_folder_id: folder for folder in folders}
    requirements = db.scalars(
        select(TemplateFolderRoleRequirement).where(
            TemplateFolderRoleRequirement.template_version_id == project.template_version_id
        )
    ).all()
    role_assignments = db.scalars(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_id == project.id,
            ProjectRoleAssignment.status == "ACTIVE",
        )
    ).all()
    active_member_ids = _active_project_member_ids(db, project.id)

    new_count = 0
    for requirement in requirements:
        folder = folder_by_template_id.get(requirement.template_folder_id)
        if folder is None:
            continue
        for role_assignment in role_assignments:
            if role_assignment.template_work_role_id != requirement.template_work_role_id:
                continue
            if role_assignment.project_member_id not in active_member_ids:
                continue
            existing = db.scalar(
                select(FolderAssignment.id).where(
                    FolderAssignment.project_folder_id == folder.id,
                    FolderAssignment.project_member_id == role_assignment.project_member_id,
                    FolderAssignment.status == "ACTIVE",
                )
            )
            if existing is None:
                db.add(
                    FolderAssignment(
                        project_id=project.id,
                        project_folder_id=folder.id,
                        project_member_id=role_assignment.project_member_id,
                        assigned_by=assigned_by,
                        status="ACTIVE",
                        is_key_person=False,
                    )
                )
                new_count += 1

    db.flush()
    for folder in folders:
        active_assignments = db.scalars(
            select(FolderAssignment).where(
                FolderAssignment.project_folder_id == folder.id,
                FolderAssignment.status == "ACTIVE",
            )
        ).all()
        key_persons = [item for item in active_assignments if item.is_key_person]
        if len(active_assignments) == 1 and not key_persons:
            active_assignments[0].is_key_person = True
    db.flush()
    return new_count


def validate_project_activation(db: Session, project_id: uuid.UUID) -> list[str]:
    """Return all activation blockers without changing project state."""
    project = db.get(Project, project_id)
    if project is None:
        raise ProjectSetupError("Project not found")
    if project.status != "DRAFT":
        raise ProjectSetupError("Only draft projects can be activated")

    issues: list[str] = []
    coordinator = db.scalar(
        select(ProjectCoordinatorAssignment)
        .join(User, User.id == ProjectCoordinatorAssignment.coordinator_user_id)
        .join(UserSystemRole, UserSystemRole.user_id == User.id)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(
            ProjectCoordinatorAssignment.project_id == project.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
            User.is_active.is_(True),
            SystemRole.code == "COORDINATOR",
        )
        .limit(1)
    )
    if coordinator is None:
        issues.append("Project must have one active Coordinator with the COORDINATOR system role")

    folders = db.scalars(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.folder_source == "TEMPLATE",
            ProjectFolder.deleted_at.is_(None),
        )
    ).all()
    if not folders:
        issues.append("Project template folders have not been instantiated")

    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project.id)
    ).all()
    scheduled_folder_ids = {item.project_folder_id for item in schedules}
    active_member_ids = _active_project_member_ids(db, project.id)
    active_assignments = [
        assignment
        for assignment in db.scalars(
            select(FolderAssignment).where(
                FolderAssignment.project_id == project.id,
                FolderAssignment.status == "ACTIVE",
            )
        ).all()
        if assignment.project_member_id in active_member_ids
    ]
    assignments_by_folder: dict[uuid.UUID, list[FolderAssignment]] = {}
    for assignment in active_assignments:
        assignments_by_folder.setdefault(assignment.project_folder_id, []).append(assignment)

    for folder in folders:
        assignments = assignments_by_folder.get(folder.id, [])
        if not assignments:
            issues.append(f"Folder '{folder.name}' has no active direct assignee")
        elif sum(item.is_key_person for item in assignments) != 1:
            issues.append(f"Folder '{folder.name}' must have exactly one active Key Person")
        if folder.id not in scheduled_folder_ids:
            issues.append(f"Folder '{folder.name}' has no calculated schedule")

    requirements = db.scalars(
        select(TemplateFolderRoleRequirement).where(
            TemplateFolderRoleRequirement.template_version_id == project.template_version_id,
            TemplateFolderRoleRequirement.is_required.is_(True),
        )
    ).all()
    active_role_assignments = db.scalars(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_id == project.id,
            ProjectRoleAssignment.status == "ACTIVE",
        )
    ).all()
    assigned_role_ids = {
        item.template_work_role_id
        for item in active_role_assignments
        if item.project_member_id in active_member_ids
    }
    folder_template_ids = {folder.template_folder_id for folder in folders}
    for requirement in requirements:
        if (
            requirement.template_folder_id in folder_template_ids
            and requirement.template_work_role_id not in assigned_role_ids
        ):
            template_folder = db.get(TemplateFolder, requirement.template_folder_id)
            folder_name = template_folder.name if template_folder else str(requirement.template_folder_id)
            issues.append(
                f"Required work role for folder '{folder_name}' has no active project member"
            )

    if folders and project.calculated_end_date is None:
        issues.append("Project end date has not been calculated")
    return issues


def activate_project(db: Session, project_id: uuid.UUID) -> Project:
    """Synchronize role mappings, validate all activation rules, and activate atomically.

    The caller must commit the surrounding transaction only after this returns.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise ProjectSetupError("Project not found")
    synchronize_role_folder_assignments(db, project_id)
    issues = validate_project_activation(db, project_id)
    if issues:
        raise ProjectSetupError("Project cannot be activated: " + "; ".join(issues))
    schedules = db.scalars(
        select(FolderSchedule).where(FolderSchedule.project_id == project.id)
    ).all()
    for schedule in schedules:
        schedule.baseline_duration_days = schedule.duration_days
    project.status = "ACTIVE"
    db.flush()
    return project
