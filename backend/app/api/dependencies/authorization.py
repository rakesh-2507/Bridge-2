"""Reusable authorization dependencies for system roles and permissions."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user
from app.db.dependencies import get_db
from app.models.identity import (
    Permission,
    SystemRole,
    SystemRolePermission,
    User,
    UserSystemRole,
)


def require_system_roles(*role_codes: str) -> Callable:
    """Require at least one listed system role; resource scope remains separate."""
    if not role_codes or any(not code.strip() for code in role_codes):
        raise ValueError("At least one non-empty system role code is required")
    allowed = frozenset(code.strip().upper() for code in role_codes)

    def dependency(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        user_roles = set(
            db.scalars(
                select(SystemRole.code)
                .join(UserSystemRole, UserSystemRole.role_id == SystemRole.id)
                .where(UserSystemRole.user_id == user.id)
            ).all()
        )
        if user_roles.isdisjoint(allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have the required system role",
            )
        return user

    return dependency


def require_permissions(*permission_codes: str) -> Callable:
    """Require every listed permission through the user's assigned system roles."""
    if not permission_codes or any(not code.strip() for code in permission_codes):
        raise ValueError("At least one non-empty permission code is required")
    required = frozenset(code.strip() for code in permission_codes)

    def dependency(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        granted = set(
            db.scalars(
                select(Permission.code)
                .join(
                    SystemRolePermission,
                    SystemRolePermission.permission_id == Permission.id,
                )
                .join(SystemRole, SystemRole.id == SystemRolePermission.role_id)
                .join(UserSystemRole, UserSystemRole.role_id == SystemRole.id)
                .where(UserSystemRole.user_id == user.id)
                .distinct()
            ).all()
        )
        if not required.issubset(granted):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have the required permission",
            )
        return user

    return dependency
