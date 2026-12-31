"""Organization user administration endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies.authorization import require_system_roles
from app.core.security import hash_password
from app.db.dependencies import get_db
from app.models.identity import (
    AuthSession,
    Permission,
    SystemRole,
    SystemRolePermission,
    User,
    UserLifecycleAudit,
    UserSystemRole,
)
from app.models.project import (
    FolderAssignment,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectRoleAssignment,
)
from app.schemas.admin_users import (
    AdminSystemRoleResponse,
    AdminUserCreate,
    AdminUserLifecycleRequest,
    AdminUserLifecycleResponse,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserRolesUpdate,
)
from app.services.notifications import create_notification

admin_required = require_system_roles("ADMIN")

router = APIRouter(
    prefix="/admin",
    tags=["organization administration"],
    dependencies=[Depends(admin_required)],
)


def _role_codes_by_user(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not user_ids:
        return {}
    rows = db.execute(
        select(UserSystemRole.user_id, SystemRole.code)
        .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
        .where(UserSystemRole.user_id.in_(user_ids))
        .order_by(SystemRole.code)
    ).all()
    result: dict[uuid.UUID, list[str]] = {user_id: [] for user_id in user_ids}
    for user_id, code in rows:
        result[user_id].append(code)
    return result


def _user_response(
    user: User, roles: list[str] | None = None
) -> AdminUserResponse:
    return AdminUserResponse(
        id=str(user.id),
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        created_at=user.created_at,
        updated_at=user.updated_at,
        system_roles=roles or [],
    )


def _get_user_or_404(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _resolve_roles(db: Session, role_codes: list[str]) -> list[SystemRole]:
    roles = db.scalars(
        select(SystemRole).where(SystemRole.code.in_(role_codes)).order_by(SystemRole.code)
    ).all()
    if len(roles) != len(role_codes):
        found = {role.code for role in roles}
        missing = sorted(set(role_codes) - found)
        raise HTTPException(
            status_code=422,
            detail={"message": "Unknown system role code", "role_codes": missing},
        )
    return list(roles)


@router.post(
    "/users",
    response_model=AdminUserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    body: AdminUserCreate,
    actor: User = Depends(admin_required),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    roles = _resolve_roles(db, body.system_roles)
    user = User(
        full_name=body.full_name,
        email=body.email,
        password_hash=hash_password(body.password),
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        db.add_all(
            UserSystemRole(user_id=user.id, role_id=role.id, assigned_by=actor.id)
            for role in roles
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A user with this email already exists"
        ) from None
    db.refresh(user)
    return _user_response(user, [role.code for role in roles])


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    q: str | None = Query(default=None, max_length=255),
    is_active: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> AdminUserListResponse:
    filters = []
    search = q.strip().lower() if q else ""
    if search:
        pattern = f"%{search}%"
        filters.append(
            or_(
                func.lower(User.full_name).like(pattern),
                func.lower(User.email).like(pattern),
            )
        )
    if is_active is not None:
        filters.append(User.is_active.is_(is_active))

    total = db.scalar(select(func.count(User.id)).where(*filters)) or 0
    users = db.scalars(
        select(User)
        .where(*filters)
        .order_by(User.created_at.desc(), User.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    role_map = _role_codes_by_user(db, [user.id for user in users])
    return AdminUserListResponse(
        items=[_user_response(user, role_map.get(user.id, [])) for user in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/users/{user_id}", response_model=AdminUserResponse)
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    user = _get_user_or_404(db, user_id)
    roles = _role_codes_by_user(db, [user.id]).get(user.id, [])
    return _user_response(user, roles)


@router.put("/users/{user_id}/system-roles", response_model=AdminUserResponse)
def replace_user_system_roles(
    user_id: uuid.UUID,
    body: AdminUserRolesUpdate,
    actor: User = Depends(admin_required),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    # Serialize role changes against the ADMIN role row so concurrent requests
    # cannot both remove the last active administrator.
    admin_role = db.scalar(
        select(SystemRole).where(SystemRole.code == "ADMIN").with_for_update()
    )
    if admin_role is None:
        raise HTTPException(status_code=503, detail="ADMIN system role is not configured")

    roles = _resolve_roles(db, body.system_roles)
    currently_admin = db.scalar(
        select(UserSystemRole.user_id).where(
            UserSystemRole.user_id == user.id,
            UserSystemRole.role_id == admin_role.id,
        )
    ) is not None
    will_be_admin = "ADMIN" in body.system_roles
    if user.is_active and currently_admin and not will_be_admin:
        active_admin_count = db.scalar(
            select(func.count(User.id))
            .join(UserSystemRole, UserSystemRole.user_id == User.id)
            .where(
                User.is_active.is_(True),
                UserSystemRole.role_id == admin_role.id,
            )
        ) or 0
        if active_admin_count <= 1:
            raise HTTPException(
                status_code=409,
                detail="The last active administrator cannot lose the ADMIN role",
            )

    will_be_project_member = "PROJECT_MEMBER" in body.system_roles
    active_membership = db.scalar(
        select(ProjectMember.id)
        .where(ProjectMember.user_id == user.id, ProjectMember.status == "ACTIVE")
        .limit(1)
    )
    if active_membership is not None and not will_be_project_member:
        raise HTTPException(
            status_code=409,
            detail="PROJECT_MEMBER role cannot be removed while the user has active project memberships",
        )

    will_be_coordinator = "COORDINATOR" in body.system_roles
    active_coordinator_assignment = db.scalar(
        select(ProjectCoordinatorAssignment.id)
        .where(
            ProjectCoordinatorAssignment.coordinator_user_id == user.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
        .limit(1)
    )
    if active_coordinator_assignment is not None and not will_be_coordinator:
        raise HTTPException(
            status_code=409,
            detail="COORDINATOR role cannot be removed while the user has active Coordinator assignments",
        )

    db.execute(delete(UserSystemRole).where(UserSystemRole.user_id == user.id))
    db.add_all(
        UserSystemRole(user_id=user.id, role_id=role.id, assigned_by=actor.id)
        for role in roles
    )
    db.commit()
    db.refresh(user)
    return _user_response(user, [role.code for role in roles])


@router.get("/system-roles", response_model=list[AdminSystemRoleResponse])
def list_system_roles(db: Session = Depends(get_db)) -> list[AdminSystemRoleResponse]:
    roles = db.scalars(select(SystemRole).order_by(SystemRole.code)).all()
    permission_rows = db.execute(
        select(SystemRolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == SystemRolePermission.permission_id)
        .order_by(Permission.code)
    ).all()
    permissions: dict[uuid.UUID, list[str]] = {role.id: [] for role in roles}
    for role_id, code in permission_rows:
        if role_id in permissions:
            permissions[role_id].append(code)
    return [
        AdminSystemRoleResponse(
            code=role.code,
            name=role.name,
            description=role.description,
            permissions=permissions[role.id],
        )
        for role in roles
    ]


@router.post("/users/{user_id}/deactivate", response_model=AdminUserLifecycleResponse)
def deactivate_user(
    user_id: uuid.UUID,
    body: AdminUserLifecycleRequest,
    actor: User = Depends(admin_required),
    db: Session = Depends(get_db),
) -> AdminUserLifecycleResponse:
    now = datetime.now(UTC)
    # Lock affected projects before users, matching coordinator-transfer lock order.
    coordinator_project_ids = db.scalars(
        select(ProjectCoordinatorAssignment.project_id).where(
            ProjectCoordinatorAssignment.coordinator_user_id == user_id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        )
    ).all()
    if coordinator_project_ids:
        db.scalars(
            select(Project)
            .where(Project.id.in_(coordinator_project_ids))
            .order_by(Project.id)
            .with_for_update()
        ).all()
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=409, detail="User is already inactive")

    admin_role = db.scalar(select(SystemRole).where(SystemRole.code == "ADMIN").with_for_update())
    if admin_role is not None:
        is_admin = db.scalar(select(UserSystemRole.user_id).where(
            UserSystemRole.user_id == user.id, UserSystemRole.role_id == admin_role.id
        )) is not None
        if is_admin:
            count = db.scalar(select(func.count(User.id)).join(
                UserSystemRole, UserSystemRole.user_id == User.id
            ).where(User.is_active.is_(True), UserSystemRole.role_id == admin_role.id)) or 0
            if count <= 1:
                raise HTTPException(status_code=409, detail="The last active administrator cannot be deactivated")

    coordinator_rows = db.scalars(select(ProjectCoordinatorAssignment).where(
        ProjectCoordinatorAssignment.coordinator_user_id == user.id,
        ProjectCoordinatorAssignment.is_active.is_(True),
    ).with_for_update()).all()
    replacements: dict[uuid.UUID, User] = {}
    for assignment in coordinator_rows:
        raw_id = body.coordinator_replacements.get(str(assignment.project_id))
        if raw_id is None:
            raise HTTPException(status_code=409, detail={
                "message": "A replacement Coordinator is required for every active Coordinator assignment",
                "project_id": str(assignment.project_id),
            })
        try:
            replacement_id = uuid.UUID(raw_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid replacement Coordinator user ID") from None
        replacement = db.scalar(
            select(User).where(User.id == replacement_id).with_for_update()
        )
        if replacement is None or not replacement.is_active or replacement.id == user.id:
            raise HTTPException(status_code=422, detail="Replacement Coordinator must be another active user")
        has_role = db.scalar(select(UserSystemRole.user_id).join(
            SystemRole, SystemRole.id == UserSystemRole.role_id
        ).where(UserSystemRole.user_id == replacement.id, SystemRole.code == "COORDINATOR"))
        if has_role is None:
            raise HTTPException(status_code=422, detail="Replacement user must have the COORDINATOR system role")
        existing_coordinator = db.scalar(select(ProjectCoordinatorAssignment.id).where(
            ProjectCoordinatorAssignment.project_id == assignment.project_id,
            ProjectCoordinatorAssignment.coordinator_user_id == replacement.id,
            ProjectCoordinatorAssignment.is_active.is_(True),
        ))
        if existing_coordinator is not None:
            raise HTTPException(status_code=409, detail="Replacement user is already the active Coordinator for this project")
        replacements[assignment.project_id] = replacement

    members = db.scalars(select(ProjectMember).where(
        ProjectMember.user_id == user.id, ProjectMember.status == "ACTIVE"
    ).with_for_update()).all()
    member_ids = [member.id for member in members]

    folder_assignments: list[FolderAssignment] = []
    role_assignments: list[ProjectRoleAssignment] = []
    key_person_replacements: dict[uuid.UUID, FolderAssignment] = {}
    if not member_ids and body.key_person_replacements:
        raise HTTPException(
            status_code=422,
            detail="Key Person replacements were supplied but the user has no active project memberships",
        )

    if member_ids:
        folder_assignments = db.scalars(select(FolderAssignment).where(
            FolderAssignment.project_member_id.in_(member_ids), FolderAssignment.status == "ACTIVE"
        ).with_for_update()).all()
        impacted_key_person_assignments = [
            assignment for assignment in folder_assignments if assignment.is_key_person
        ]
        impacted_folder_ids = {assignment.project_folder_id for assignment in folder_assignments}
        folder_by_id = {
            folder.id: folder
            for folder in db.scalars(
                select(ProjectFolder)
                .where(ProjectFolder.id.in_(impacted_folder_ids))
                .with_for_update()
            ).all()
        }

        active_survivor_assignments = db.scalars(
            select(FolderAssignment)
            .join(ProjectMember, ProjectMember.id == FolderAssignment.project_member_id)
            .join(User, User.id == ProjectMember.user_id)
            .join(UserSystemRole, UserSystemRole.user_id == User.id)
            .join(SystemRole, SystemRole.id == UserSystemRole.role_id)
            .where(
                FolderAssignment.project_folder_id.in_(impacted_folder_ids),
                FolderAssignment.status == "ACTIVE",
                FolderAssignment.project_member_id.not_in(member_ids),
                ProjectMember.status == "ACTIVE",
                User.is_active.is_(True),
                SystemRole.code == "PROJECT_MEMBER",
            )
            .with_for_update()
        ).all() if impacted_folder_ids else []
        survivors_by_folder: dict[uuid.UUID, list[FolderAssignment]] = {}
        for assignment in active_survivor_assignments:
            survivors_by_folder.setdefault(assignment.project_folder_id, []).append(assignment)

        for folder_id in impacted_folder_ids:
            folder = folder_by_id.get(folder_id)
            survivors = survivors_by_folder.get(folder_id, [])
            if folder is not None and folder.folder_source == "TEMPLATE" and not survivors:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "User cannot be deactivated until every affected official folder has another active direct assignee",
                        "folder_id": str(folder_id),
                    },
                )

        required_key_person_folder_ids = {
            assignment.project_folder_id for assignment in impacted_key_person_assignments
        }
        for folder_id in required_key_person_folder_ids:
            raw_member_id = body.key_person_replacements.get(str(folder_id))
            if raw_member_id is None:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "A replacement Key Person is required for every affected folder",
                        "folder_id": str(folder_id),
                    },
                )
            try:
                replacement_member_id = uuid.UUID(raw_member_id)
            except ValueError:
                raise HTTPException(status_code=422, detail="Invalid replacement Key Person member ID") from None
            replacement = next(
                (
                    item for item in survivors_by_folder.get(folder_id, [])
                    if item.project_member_id == replacement_member_id
                    and not item.is_key_person
                ),
                None,
            )
            if replacement is None:
                raise HTTPException(
                    status_code=422,
                    detail="Replacement Key Person must be another active direct assignee of the same folder",
                )
            key_person_replacements[folder_id] = replacement

        if set(body.key_person_replacements) != {
            str(folder_id) for folder_id in required_key_person_folder_ids
        }:
            raise HTTPException(
                status_code=422,
                detail="Key Person replacements must be supplied only for affected folders requiring replacement",
            )

    user.is_active = False
    revoked_session_result = db.execute(update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    ).values(revoked_at=now))
    revoked_sessions_count = revoked_session_result.rowcount or 0
    for member in members:
        member.status = "REMOVED"
        member.left_at = now
        member.removal_reason = body.reason

    for assignment in folder_assignments:
        assignment.is_key_person = False
        assignment.status = "REVOKED"
        assignment.ended_at = now

    # The partial unique index permits only one active Key Person per folder.
    # Flush the departing assignments before promoting their replacements.
    if key_person_replacements:
        db.flush()
        for replacement in key_person_replacements.values():
            replacement.is_key_person = True

    if member_ids:
        role_assignments = db.scalars(select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_member_id.in_(member_ids), ProjectRoleAssignment.status == "ACTIVE"
        ).with_for_update()).all()
        for assignment in role_assignments:
            assignment.status = "ENDED"
            assignment.ended_at = now

    new_coordinator_assignments: list[ProjectCoordinatorAssignment] = []
    for assignment in coordinator_rows:
        assignment.is_active = False
        assignment.ended_at = now
        assignment.reason = body.reason
        replacement = replacements[assignment.project_id]
        new_assignment = ProjectCoordinatorAssignment(
            project_id=assignment.project_id,
            coordinator_user_id=replacement.id,
            assigned_by=actor.id,
            reason=f"Replacement following user deactivation: {body.reason}",
            is_active=True,
        )
        db.add(new_assignment)
        new_coordinator_assignments.append(new_assignment)

    lifecycle_audit = UserLifecycleAudit(
        user_id=user.id, actor_user_id=actor.id, action="DEACTIVATED", reason=body.reason
    )
    db.add(lifecycle_audit)
    db.flush()

    # Notify the active Coordinator for every project whose membership,
    # folder assignment, or Coordinator assignment was affected.
    affected_project_ids = {member.project_id for member in members}
    affected_project_ids.update(item.project_id for item in coordinator_rows)
    for project_id in sorted(affected_project_ids, key=str):
        # Include the replacement explicitly: it is the effective active
        # Coordinator for this transaction even when the session has autoflush
        # disabled or a backend's query plan does not surface the pending row.
        coordinator_ids = {
            replacement.id
            for assigned_project_id, replacement in replacements.items()
            if assigned_project_id == project_id
        }
        current_coordinator_id = db.scalar(
            select(ProjectCoordinatorAssignment.coordinator_user_id)
            .join(User, User.id == ProjectCoordinatorAssignment.coordinator_user_id)
            .where(
                ProjectCoordinatorAssignment.project_id == project_id,
                ProjectCoordinatorAssignment.is_active.is_(True),
                User.is_active.is_(True),
            )
            .limit(1)
        )
        if current_coordinator_id is not None:
            coordinator_ids.add(current_coordinator_id)

        for coordinator_id in coordinator_ids:
            create_notification(
                db,
                recipient_user_id=coordinator_id,
                event_type="USER_DEACTIVATED_IMPACT",
                title="User deactivation affected project",
                message=(
                    "A user was deactivated. Review the affected project memberships "
                    "and folder assignments."
                ),
                deduplication_key=(
                    f"{lifecycle_audit.id}:USER_DEACTIVATED_IMPACT:project:"
                    f"{project_id}:{coordinator_id}"
                ),
                project_id=project_id,
                reference_type="project",
                reference_id=project_id,
            )

    for assignment in new_coordinator_assignments:
        replacement = replacements[assignment.project_id]
        create_notification(
            db,
            recipient_user_id=replacement.id,
            event_type="PROJECT_COORDINATOR_ASSIGNED",
            title="Project assigned",
            message=f"You have been assigned as Coordinator for project {assignment.project_id}.",
            deduplication_key=(
                f"{assignment.id}:PROJECT_COORDINATOR_ASSIGNED:project:"
                f"{assignment.project_id}:{replacement.id}"
            ),
            project_id=assignment.project_id,
            reference_type="project",
            reference_id=assignment.project_id,
        )

    db.commit()
    db.refresh(user)
    roles = _role_codes_by_user(db, [user.id]).get(user.id, [])
    return AdminUserLifecycleResponse(
        user=_user_response(user, roles), action="DEACTIVATED",
        affected_project_memberships=len(members), revoked_folder_assignments=len(folder_assignments),
        ended_work_role_assignments=len(role_assignments), ended_coordinator_assignments=len(coordinator_rows),
        revoked_sessions=revoked_sessions_count,
    )


@router.post("/users/{user_id}/reactivate", response_model=AdminUserLifecycleResponse)
def reactivate_user(
    user_id: uuid.UUID,
    body: AdminUserLifecycleRequest,
    actor: User = Depends(admin_required),
    db: Session = Depends(get_db),
) -> AdminUserLifecycleResponse:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_active:
        raise HTTPException(status_code=409, detail="User is already active")
    user.is_active = True
    db.add(UserLifecycleAudit(
        user_id=user.id, actor_user_id=actor.id, action="REACTIVATED", reason=body.reason
    ))
    db.commit()
    db.refresh(user)
    roles = _role_codes_by_user(db, [user.id]).get(user.id, [])
    return AdminUserLifecycleResponse(user=_user_response(user, roles), action="REACTIVATED")
