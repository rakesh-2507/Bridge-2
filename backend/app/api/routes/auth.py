import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.db.dependencies import get_db
from app.models.identity import (
    AuthSession,
    Permission,
    SystemRole,
    SystemRolePermission,
    User,
    UserSystemRole,
)
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
bearer = HTTPBearer(auto_error=False)


def _as_utc(value: datetime) -> datetime:
    """Normalize database datetimes for consistent expiry comparisons."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _user_payload(db: Session, user: User) -> UserResponse:
    roles = db.scalars(
        select(SystemRole.code)
        .join(UserSystemRole, UserSystemRole.role_id == SystemRole.id)
        .where(UserSystemRole.user_id == user.id)
        .order_by(SystemRole.code)
    ).all()
    permissions = db.scalars(
        select(Permission.code)
        .join(SystemRolePermission, SystemRolePermission.permission_id == Permission.id)
        .join(SystemRole, SystemRole.id == SystemRolePermission.role_id)
        .join(UserSystemRole, UserSystemRole.role_id == SystemRole.id)
        .where(UserSystemRole.user_id == user.id)
        .distinct()
        .order_by(Permission.code)
    ).all()
    return UserResponse(
        id=str(user.id),
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        system_roles=list(roles),
        permissions=list(permissions),
    )


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite.lower(),
        path=f"{settings.api_v1_prefix}/auth",
        max_age=settings.refresh_token_expire_days * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=f"{settings.api_v1_prefix}/auth",
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def _issue_session(
    db: Session,
    user: User,
    request: Request,
    response: Response,
    family_id: uuid.UUID | None = None,
) -> tuple[str, AuthSession]:
    refresh_token = new_refresh_token()
    now = datetime.now(UTC)
    session = AuthSession(
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        refresh_token_hash=hash_refresh_token(refresh_token),
        user_agent=request.headers.get("user-agent", "")[:500] or None,
        ip_address=request.client.host if request.client else None,
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(session)
    db.flush()
    _set_refresh_cookie(response, refresh_token)
    return create_access_token(user.id, session.id), session


def _require_jwt_secret() -> None:
    if not settings.jwt_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    _require_jwt_secret()
    if credentials is None:
        raise _unauthorized()
    try:
        payload = decode_access_token(credentials.credentials)
        if payload.get("type") != "access":
            raise _unauthorized()
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise _unauthorized() from None

    session = db.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )
    user = db.get(User, user_id)
    if session is None or user is None or not user.is_active:
        raise _unauthorized()
    request.state.auth_session_id = session.id
    return user


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    _require_jwt_secret()
    user = db.scalar(select(User).where(User.email == body.email))
    password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    password_valid = verify_password(body.password, password_hash)
    if user is None or not user.is_active or not password_valid:
        raise _unauthorized()

    access_token, _session = _issue_session(db, user, request, response)
    db.commit()
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=_user_payload(db, user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    _require_jwt_secret()
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    if not raw_token:
        raise _unauthorized()

    old_session = db.scalar(
        select(AuthSession)
        .where(AuthSession.refresh_token_hash == hash_refresh_token(raw_token))
        .with_for_update()
    )
    if old_session is None:
        _clear_refresh_cookie(response)
        raise _unauthorized()

    now = datetime.now(UTC)
    if old_session.revoked_at is not None:
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.family_id == old_session.family_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        _clear_refresh_cookie(response)
        raise _unauthorized()
    if _as_utc(old_session.expires_at) <= now:
        old_session.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise _unauthorized()

    user = db.get(User, old_session.user_id)
    if user is None or not user.is_active:
        old_session.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise _unauthorized()

    old_session.revoked_at = now
    old_session.last_used_at = now
    access_token, new_session = _issue_session(
        db, user, request, response, family_id=old_session.family_id
    )
    old_session.replaced_by_session_id = new_session.id
    db.commit()
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=_user_payload(db, user),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    session_id = getattr(request.state, "auth_session_id", None)
    if session_id:
        session = db.get(AuthSession, session_id)
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(UTC)
            db.commit()
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserResponse)
def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    return _user_payload(db, user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if verify_password(body.new_password, user.password_hash):
        raise HTTPException(status_code=400, detail="New password must be different")
    user.password_hash = hash_password(body.new_password)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/sessions")
def list_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """List the caller's unexpired, non-revoked authentication sessions."""
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .order_by(AuthSession.created_at.desc())
    ).all()
    current_session_id = getattr(request.state, "auth_session_id", None)
    return [
        {
            "id": str(session.id),
            "created_at": _as_utc(session.created_at).isoformat(),
            "last_used_at": (
                _as_utc(session.last_used_at).isoformat()
                if session.last_used_at is not None
                else None
            ),
            "expires_at": _as_utc(session.expires_at).isoformat(),
            "user_agent": session.user_agent,
            "ip_address": session.ip_address,
            "is_current": session.id == current_session_id,
        }
        for session in sessions
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke one session belonging to the authenticated user."""
    session = db.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == user.id,
        )
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sessions/revoke-others", status_code=status.HTTP_204_NO_CONTENT)
def revoke_other_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke every other active session while preserving this session."""
    current_session_id = getattr(request.state, "auth_session_id", None)
    if current_session_id is None:
        raise _unauthorized()
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.id != current_session_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
