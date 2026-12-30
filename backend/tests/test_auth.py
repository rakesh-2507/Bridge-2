import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.authorization import require_permissions, require_system_roles
from app.core.config import Settings, settings
from app.core.security import hash_password, hash_refresh_token
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import app
from app.models.identity import (
    AuthSession,
    Permission,
    SystemRole,
    SystemRolePermission,
    User,
    UserSystemRole,
)


@pytest.fixture
def test_db() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(test_db: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(settings, "jwt_secret_key", "test-only-secret-key-that-is-long-enough")

    def override_get_db() -> Generator[Session, None, None]:
        yield test_db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def admin_user(test_db: Session) -> User:
    role = SystemRole(code="ADMIN", name="Admin")
    user = User(
        full_name="Test Administrator",
        email="admin@example.test",
        password_hash=hash_password("Correct-Horse-Battery-42"),
        is_active=True,
    )
    test_db.add_all([role, user])
    test_db.flush()
    test_db.add(UserSystemRole(user_id=user.id, role_id=role.id))
    test_db.commit()
    return user


def _login(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": " ADMIN@example.test ", "password": "Correct-Horse-Battery-42"},
    )
    assert response.status_code == 200
    return response.json()


def test_login_me_and_logout(client: TestClient, admin_user: User, test_db: Session) -> None:
    result = _login(client)
    assert result["user"]["email"] == "admin@example.test"
    assert result["user"]["system_roles"] == ["ADMIN"]
    assert "access_token" in result
    assert client.cookies.get(settings.refresh_cookie_name)

    headers = {"Authorization": f"Bearer {result['access_token']}"}
    me_response = client.get("/api/v1/auth/me", headers=headers)
    assert me_response.status_code == 200
    assert me_response.json()["id"] == str(admin_user.id)

    logout_response = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_response.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    session = test_db.scalar(select(AuthSession).where(AuthSession.user_id == admin_user.id))
    assert session is not None and session.revoked_at is not None


def test_login_rejects_invalid_password_and_inactive_user(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    invalid = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.test", "password": "wrong-password"},
    )
    assert invalid.status_code == 401

    admin_user.is_active = False
    test_db.commit()
    inactive = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.test", "password": "Correct-Horse-Battery-42"},
    )
    assert inactive.status_code == 401


def test_refresh_rotates_token_and_reuse_revokes_family(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    login_result = _login(client)
    original_access = login_result["access_token"]
    old_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert old_refresh

    rotated = client.post("/api/v1/auth/refresh")
    assert rotated.status_code == 200
    new_access = rotated.json()["access_token"]
    new_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert new_refresh and new_refresh != old_refresh
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}
    ).status_code == 200

    client.cookies.set(settings.refresh_cookie_name, old_refresh, path="/api/v1/auth")
    replay = client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}
    ).status_code == 401
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {original_access}"}
    ).status_code == 401
    sessions = test_db.scalars(
        select(AuthSession).where(AuthSession.user_id == admin_user.id)
    ).all()
    assert len(sessions) == 2
    assert all(session.revoked_at is not None for session in sessions)


def test_change_password_revokes_existing_sessions(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    login_result = _login(client)
    headers = {"Authorization": f"Bearer {login_result['access_token']}"}

    changed = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": "Correct-Horse-Battery-42",
            "new_password": "A-New-Correct-Horse-42",
        },
    )
    assert changed.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": admin_user.email, "password": "Correct-Horse-Battery-42"},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": admin_user.email, "password": "A-New-Correct-Horse-42"},
    )
    assert new_login.status_code == 200
    session = test_db.scalar(select(AuthSession).where(AuthSession.user_id == admin_user.id))
    assert session is not None and session.revoked_at is not None


def test_login_unknown_account_has_same_generic_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.test", "password": "Correct-Horse-Battery-42"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired credentials"


def test_change_password_rejects_reuse(client: TestClient, admin_user: User) -> None:
    login_result = _login(client)
    response = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": "Bearer " + login_result["access_token"]},
        json={"current_password": "Correct-Horse-Battery-42", "new_password": "Correct-Horse-Battery-42"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "New password must be different"


def test_change_password_rejects_whitespace_only_password(
    client: TestClient, admin_user: User
) -> None:
    login_result = _login(client)
    response = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": "Bearer " + login_result["access_token"]},
        json={
            "current_password": "Correct-Horse-Battery-42",
            "new_password": "            ",
        },
    )
    assert response.status_code == 422


def test_production_requires_secure_refresh_cookie() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="production", refresh_cookie_secure=False)


def test_same_site_none_requires_secure_refresh_cookie() -> None:
    with pytest.raises(ValidationError):
        Settings(refresh_cookie_samesite="none", refresh_cookie_secure=False)


def test_refresh_cookie_configuration_is_normalized() -> None:
    configured = Settings(refresh_cookie_samesite="STRICT")
    assert configured.refresh_cookie_samesite.lower() == "strict"

def test_protected_endpoint_rejects_missing_or_invalid_token(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-valid-token"}
    ).status_code == 401


def test_system_role_dependency_allows_matching_role_and_denies_other_role(
    admin_user: User, test_db: Session
) -> None:
    assert require_system_roles("ADMIN")(user=admin_user, db=test_db) is admin_user
    with pytest.raises(HTTPException) as error:
        require_system_roles("COORDINATOR")(user=admin_user, db=test_db)
    assert error.value.status_code == 403


def test_permission_dependency_requires_all_assigned_permissions(
    admin_user: User, test_db: Session
) -> None:
    role = test_db.scalar(select(SystemRole).where(SystemRole.code == "ADMIN"))
    assert role is not None
    permission = Permission(code="users.create", name="Create users")
    test_db.add(permission)
    test_db.flush()

    with pytest.raises(HTTPException) as error:
        require_permissions("users.create")(user=admin_user, db=test_db)
    assert error.value.status_code == 403

    test_db.add(SystemRolePermission(role_id=role.id, permission_id=permission.id))
    test_db.commit()
    assert require_permissions("users.create")(user=admin_user, db=test_db) is admin_user


def test_list_sessions_marks_current_session_and_hides_revoked(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    _login(client)
    first_session = test_db.scalar(
        select(AuthSession).where(AuthSession.user_id == admin_user.id)
    )
    assert first_session is not None
    first_session_id = first_session.id

    second = _login(client)
    headers = {"Authorization": f"Bearer {second['access_token']}"}
    response = client.get("/api/v1/auth/sessions", headers=headers)
    assert response.status_code == 200
    sessions = response.json()
    assert len(sessions) == 2
    current = [item for item in sessions if item["is_current"]]
    assert len(current) == 1
    assert current[0]["id"] != str(first_session_id)
    assert all("refresh_token_hash" not in item for item in sessions)

    first_session.revoked_at = datetime.now(UTC)
    test_db.commit()
    response = client.get("/api/v1/auth/sessions", headers=headers)
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_revoke_session_only_allows_own_session(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    first_access_token = _login(client)["access_token"]
    first_session = test_db.scalar(
        select(AuthSession).where(AuthSession.user_id == admin_user.id)
    )
    assert first_session is not None

    second = _login(client)
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}
    revoked = client.delete(
        f"/api/v1/auth/sessions/{first_session.id}", headers=second_headers
    )
    assert revoked.status_code == 204
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {first_access_token}"},
    ).status_code == 401
    assert client.get("/api/v1/auth/me", headers=second_headers).status_code == 200

    other_user = User(
        full_name="Other User",
        email="other@example.test",
        password_hash=hash_password("Correct-Horse-Battery-42"),
        is_active=True,
    )
    test_db.add(other_user)
    test_db.flush()
    foreign_session = AuthSession(
        user_id=other_user.id,
        family_id=uuid.uuid4(),
        refresh_token_hash=hash_refresh_token("foreign-session-refresh-token"),
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    test_db.add(foreign_session)
    test_db.commit()
    foreign_attempt = client.delete(
        f"/api/v1/auth/sessions/{foreign_session.id}", headers=second_headers
    )
    assert foreign_attempt.status_code == 404


def test_revoke_others_preserves_current_session(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    first = _login(client)
    second = _login(client)
    headers = {"Authorization": f"Bearer {second['access_token']}"}

    response = client.post("/api/v1/auth/sessions/revoke-others", headers=headers)
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {first['access_token']}"},
    ).status_code == 401
    active_sessions = test_db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == admin_user.id,
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    assert len(active_sessions) == 1



def test_production_requires_strong_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            app_env="production",
            refresh_cookie_secure=True,
            jwt_secret_key="too-short",
        )


def test_production_accepts_strong_jwt_secret() -> None:
    configured = Settings(
        app_env="production",
        refresh_cookie_secure=True,
        jwt_secret_key="production-secret-" + ("x" * 40),
    )
    assert configured.jwt_secret_key.startswith("production-secret-")


@pytest.mark.parametrize(
    ("setting", "value", "message"),
    [
        ("access_token_expire_minutes", 0, "ACCESS_TOKEN_EXPIRE_MINUTES"),
        ("access_token_expire_minutes", -1, "ACCESS_TOKEN_EXPIRE_MINUTES"),
        ("refresh_token_expire_days", 0, "REFRESH_TOKEN_EXPIRE_DAYS"),
        ("refresh_token_expire_days", -1, "REFRESH_TOKEN_EXPIRE_DAYS"),
    ],
)
def test_token_expirations_must_be_positive(
    setting: str, value: int, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(**{setting: value})


@pytest.mark.parametrize("algorithm", ["none", "RS256", "HS1024", ""])
def test_jwt_algorithm_is_restricted_to_supported_hmac_algorithms(
    algorithm: str,
) -> None:
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(jwt_algorithm=algorithm)
