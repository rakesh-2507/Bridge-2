"""Organization user administration endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies.authorization import require_system_roles
from app.core.security import hash_password
from app.db.dependencies import get_db
from app.models.identity import (
    Permission,
    SystemRole,
    SystemRolePermission,
    User,
    UserSystemRole,
)
from app.schemas.admin_users import (
    AdminSystemRoleResponse,
    AdminUserCreate,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserRolesUpdate,
)

router = APIRouter(
    prefix="/admin",
    tags=["organization administration"],
    dependencies=[Depends(require_system_roles("ADMIN"))],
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
    actor: User = Depends(require_system_roles("ADMIN")),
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
    actor: User = Depends(require_system_roles("ADMIN")),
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
