"""Tests for organization user administration."""

import uuid
from collections.abc import Generator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import app
from app.models.identity import AuthSession, SystemRole, User, UserLifecycleAudit, UserSystemRole
from app.models.notifications import Notification
from app.models.project import (
    FolderAssignment,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectTemplate,
    TemplateFolder,
    TemplateVersion,
)


@pytest.fixture
def test_db() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = testing_session()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(test_db: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    from app.core.config import settings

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


@pytest.fixture(autouse=True)
def seed_non_admin_system_roles(test_db: Session) -> None:
    for code, name in (
        ("COORDINATOR", "Coordinator"),
        ("PROJECT_MEMBER", "Project Member"),
    ):
        if test_db.scalar(select(SystemRole.id).where(SystemRole.code == code)) is None:
            test_db.add(SystemRole(code=code, name=name))
    test_db.commit()


def _admin_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.test", "password": "Correct-Horse-Battery-42"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_can_create_user_with_default_project_member_role(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    response = client.post(
        "/api/v1/admin/users",
        headers=_admin_headers(client),
        json={
            "full_name": "  New Member ",
            "email": " NEW.MEMBER@example.test ",
            "password": "Initial-Password-42",
        },
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["full_name"] == "New Member"
    assert payload["email"] == "new.member@example.test"
    assert payload["system_roles"] == ["PROJECT_MEMBER"]
    created = test_db.get(User, uuid.UUID(payload["id"]))
    assert created is not None
    assert verify_password("Initial-Password-42", created.password_hash)
    assignment = test_db.scalar(
        select(UserSystemRole).where(UserSystemRole.user_id == created.id)
    )
    assert assignment is not None and assignment.assigned_by == admin_user.id


def test_admin_user_creation_rejects_duplicate_email(
    client: TestClient, admin_user: User
) -> None:
    response = client.post(
        "/api/v1/admin/users",
        headers=_admin_headers(client),
        json={
            "full_name": "Duplicate",
            "email": " ADMIN@example.test ",
            "password": "Initial-Password-42",
        },
    )
    assert response.status_code == 409


def test_admin_user_creation_rejects_unknown_role(
    client: TestClient, admin_user: User
) -> None:
    response = client.post(
        "/api/v1/admin/users",
        headers=_admin_headers(client),
        json={
            "full_name": "Invalid Role",
            "email": "invalid-role@example.test",
            "password": "Initial-Password-42",
            "system_roles": ["KEY_PERSON"],
        },
    )
    assert response.status_code == 422


def test_admin_can_search_filter_and_paginate_users(
    client: TestClient, admin_user: User
) -> None:
    headers = _admin_headers(client)
    for index in range(3):
        response = client.post(
            "/api/v1/admin/users",
            headers=headers,
            json={
                "full_name": f"Search Member {index}",
                "email": f"search{index}@example.test",
                "password": "Initial-Password-42",
            },
        )
        assert response.status_code == 201

    response = client.get(
        "/api/v1/admin/users?q=SEARCH&page=2&page_size=1&is_active=true",
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 3
    assert payload["page"] == 2
    assert payload["page_size"] == 1
    assert len(payload["items"]) == 1
    assert "password_hash" not in payload["items"][0]


def test_admin_can_get_user_detail_and_unknown_user_is_404(
    client: TestClient, admin_user: User
) -> None:
    headers = _admin_headers(client)
    response = client.get(f"/api/v1/admin/users/{admin_user.id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == admin_user.email
    missing = client.get(f"/api/v1/admin/users/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404


def test_non_admin_cannot_access_admin_user_endpoints(
    client: TestClient, test_db: Session
) -> None:
    role = test_db.scalar(select(SystemRole).where(SystemRole.code == "PROJECT_MEMBER"))
    assert role is not None
    member = User(
        full_name="Regular Member",
        email="member@example.test",
        password_hash=hash_password("Member-Password-42"),
        is_active=True,
    )
    test_db.add(member)
    test_db.flush()
    test_db.add(UserSystemRole(user_id=member.id, role_id=role.id))
    test_db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": member.email, "password": "Member-Password-42"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = client.get("/api/v1/admin/users", headers=headers)
    assert response.status_code == 403


def test_admin_can_replace_roles_but_cannot_remove_last_active_admin(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    headers = _admin_headers(client)
    response = client.put(
        f"/api/v1/admin/users/{admin_user.id}/system-roles",
        headers=headers,
        json={"system_roles": ["ADMIN", "COORDINATOR"]},
    )
    assert response.status_code == 200
    assert response.json()["system_roles"] == ["ADMIN", "COORDINATOR"]

    conflict = client.put(
        f"/api/v1/admin/users/{admin_user.id}/system-roles",
        headers=headers,
        json={"system_roles": ["PROJECT_MEMBER"]},
    )
    assert conflict.status_code == 409
    roles = test_db.scalars(
        select(SystemRole.code)
        .join(UserSystemRole, UserSystemRole.role_id == SystemRole.id)
        .where(UserSystemRole.user_id == admin_user.id)
    ).all()
    assert set(roles) == {"ADMIN", "COORDINATOR"}


def test_admin_cannot_remove_project_member_role_with_active_membership(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    departing_user, _, _, _, _ = _create_folder_lifecycle_fixture(test_db, admin_user)
    response = client.put(
        f"/api/v1/admin/users/{departing_user.id}/system-roles",
        headers=_admin_headers(client),
        json={"system_roles": ["COORDINATOR"]},
    )
    assert response.status_code == 409
    assert "active project memberships" in response.json()["detail"]


def test_admin_cannot_remove_coordinator_role_with_active_assignment(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    departing_user, _, folder, _, _ = _create_folder_lifecycle_fixture(test_db, admin_user)
    coordinator_role = test_db.scalar(
        select(SystemRole).where(SystemRole.code == "COORDINATOR")
    )
    assert coordinator_role is not None
    test_db.add(UserSystemRole(user_id=departing_user.id, role_id=coordinator_role.id))
    test_db.add(
        ProjectCoordinatorAssignment(
            project_id=folder.project_id,
            coordinator_user_id=departing_user.id,
            assigned_by=admin_user.id,
            is_active=True,
        )
    )
    test_db.commit()

    response = client.put(
        f"/api/v1/admin/users/{departing_user.id}/system-roles",
        headers=_admin_headers(client),
        json={"system_roles": ["PROJECT_MEMBER"]},
    )
    assert response.status_code == 409
    assert "active Coordinator assignments" in response.json()["detail"]


def test_admin_can_list_system_roles(client: TestClient, admin_user: User) -> None:
    response = client.get("/api/v1/admin/system-roles", headers=_admin_headers(client))
    assert response.status_code == 200
    assert {item["code"] for item in response.json()} >= {
        "ADMIN",
        "COORDINATOR",
        "PROJECT_MEMBER",
    }



def _create_folder_lifecycle_fixture(
    test_db: Session, admin_user: User
) -> tuple[User, User, ProjectFolder, ProjectMember, ProjectMember]:
    member_role = test_db.scalar(select(SystemRole).where(SystemRole.code == "PROJECT_MEMBER"))
    assert member_role is not None
    departing_user = User(
        full_name="Departing Member",
        email="departing-member@example.test",
        password_hash=hash_password("Departing-Password-42"),
        is_active=True,
    )
    replacement_user = User(
        full_name="Replacement Member",
        email="replacement-member@example.test",
        password_hash=hash_password("Replacement-Password-42"),
        is_active=True,
    )
    test_db.add_all([departing_user, replacement_user])
    test_db.flush()
    test_db.add_all([
        UserSystemRole(user_id=departing_user.id, role_id=member_role.id),
        UserSystemRole(user_id=replacement_user.id, role_id=member_role.id),
    ])
    template = ProjectTemplate(name="Lifecycle Template", created_by=admin_user.id)
    test_db.add(template)
    test_db.flush()
    version = TemplateVersion(
        template_id=template.id, version_number=1, status="PUBLISHED"
    )
    test_db.add(version)
    test_db.flush()
    template_folder = TemplateFolder(
        template_version_id=version.id, name="Official Folder", sort_order=1
    )
    test_db.add(template_folder)
    test_db.flush()
    project = Project(
        project_code=f"LIFE-{uuid.uuid4().hex[:8]}",
        name="Lifecycle Project",
        template_version_id=version.id,
        start_date=date(2027, 1, 1),
        status="ACTIVE",
        created_by=admin_user.id,
    )
    test_db.add(project)
    test_db.flush()
    folder = ProjectFolder(
        project_id=project.id,
        template_version_id=version.id,
        name="Official Folder",
        folder_source="TEMPLATE",
        template_folder_id=template_folder.id,
    )
    departing_member = ProjectMember(
        project_id=project.id, user_id=departing_user.id, status="ACTIVE"
    )
    replacement_member = ProjectMember(
        project_id=project.id, user_id=replacement_user.id, status="ACTIVE"
    )
    test_db.add_all([folder, departing_member, replacement_member])
    test_db.flush()
    test_db.add_all([
        FolderAssignment(
            project_id=project.id,
            project_folder_id=folder.id,
            project_member_id=departing_member.id,
            status="ACTIVE",
            is_key_person=True,
        ),
        FolderAssignment(
            project_id=project.id,
            project_folder_id=folder.id,
            project_member_id=replacement_member.id,
            status="ACTIVE",
            is_key_person=False,
        ),
    ])
    test_db.commit()
    return departing_user, replacement_user, folder, departing_member, replacement_member


def test_admin_can_deactivate_and_reactivate_user_without_restoring_assignments(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    headers = _admin_headers(client)
    created = client.post("/api/v1/admin/users", headers=headers, json={
        "full_name": "Lifecycle User", "email": "lifecycle@example.test",
        "password": "Initial-Password-42",
    })
    assert created.status_code == 201
    target_id = uuid.UUID(created.json()["id"])
    login = client.post("/api/v1/auth/login", json={
        "email": "lifecycle@example.test", "password": "Initial-Password-42"
    })
    assert login.status_code == 200
    session = test_db.scalar(select(AuthSession).where(AuthSession.user_id == target_id))
    assert session is not None and session.revoked_at is None

    deactivated = client.post(f"/api/v1/admin/users/{target_id}/deactivate", headers=headers,
                              json={"reason": "Employment ended"})
    assert deactivated.status_code == 200
    assert deactivated.json()["user"]["is_active"] is False
    test_db.refresh(session)
    assert session.revoked_at is not None
    assert client.get("/api/v1/admin/users", headers={
        "Authorization": f"Bearer {login.json()['access_token']}"
    }).status_code == 401

    reactivated = client.post(f"/api/v1/admin/users/{target_id}/reactivate", headers=headers,
                              json={"reason": "Returning to organization"})
    assert reactivated.status_code == 200
    assert reactivated.json()["user"]["is_active"] is True
    assert test_db.scalar(select(func.count(UserLifecycleAudit.id)).where(
        UserLifecycleAudit.user_id == target_id
    )) == 2


def test_admin_cannot_deactivate_last_active_admin(
    client: TestClient, admin_user: User
) -> None:
    response = client.post(f"/api/v1/admin/users/{admin_user.id}/deactivate",
                           headers=_admin_headers(client), json={"reason": "Test"})
    assert response.status_code == 409


def test_user_lifecycle_requires_nonblank_reason(
    client: TestClient, admin_user: User
) -> None:
    created = client.post("/api/v1/admin/users", headers=_admin_headers(client), json={
        "full_name": "Reason User", "email": "reason@example.test",
        "password": "Initial-Password-42",
    })
    response = client.post(f"/api/v1/admin/users/{created.json()['id']}/deactivate",
                           headers=_admin_headers(client), json={"reason": "   "})
    assert response.status_code == 422


def test_admin_deactivation_requires_and_assigns_replacement_key_person(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    departing_user, _, folder, departing_member, replacement_member = (
        _create_folder_lifecycle_fixture(test_db, admin_user)
    )
    headers = _admin_headers(client)
    url = f"/api/v1/admin/users/{departing_user.id}/deactivate"

    missing = client.post(url, headers=headers, json={"reason": "Employment ended"})
    assert missing.status_code == 409
    assert test_db.get(User, departing_user.id).is_active is True

    deactivated = client.post(url, headers=headers, json={
        "reason": "Employment ended",
        "key_person_replacements": {str(folder.id): str(replacement_member.id)},
    })
    assert deactivated.status_code == 200
    assert test_db.get(User, departing_user.id).is_active is False
    assert test_db.get(ProjectMember, departing_member.id).status == "REMOVED"
    assignments = test_db.scalars(
        select(FolderAssignment).where(FolderAssignment.project_folder_id == folder.id)
    ).all()
    active_assignments = [item for item in assignments if item.status == "ACTIVE"]
    assert len(active_assignments) == 1
    assert active_assignments[0].project_member_id == replacement_member.id
    assert active_assignments[0].is_key_person is True


def test_admin_deactivation_rejects_removal_of_last_official_folder_assignee(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    departing_user, _, folder, _, replacement_member = (
        _create_folder_lifecycle_fixture(test_db, admin_user)
    )
    replacement_assignment = test_db.scalar(
        select(FolderAssignment).where(
            FolderAssignment.project_folder_id == folder.id,
            FolderAssignment.project_member_id == replacement_member.id,
        )
    )
    assert replacement_assignment is not None
    test_db.delete(replacement_assignment)
    test_db.commit()

    response = client.post(
        f"/api/v1/admin/users/{departing_user.id}/deactivate",
        headers=_admin_headers(client),
        json={"reason": "Employment ended"},
    )
    assert response.status_code == 409
    assert test_db.get(User, departing_user.id).is_active is True


def test_admin_deactivation_notifies_affected_coordinator_and_replacement(
    client: TestClient, admin_user: User, test_db: Session
) -> None:
    departing_user, _, folder, _, replacement_member = (
        _create_folder_lifecycle_fixture(test_db, admin_user)
    )
    coordinator_role = test_db.scalar(
        select(SystemRole).where(SystemRole.code == "COORDINATOR")
    )
    assert coordinator_role is not None
    old_coordinator = User(
        full_name="Old Coordinator",
        email="old-coordinator@example.test",
        password_hash=hash_password("Coordinator-Password-42"),
        is_active=True,
    )
    replacement_coordinator = User(
        full_name="Replacement Coordinator",
        email="replacement-coordinator@example.test",
        password_hash=hash_password("Replacement-Password-42"),
        is_active=True,
    )
    test_db.add_all([old_coordinator, replacement_coordinator])
    test_db.flush()
    test_db.add_all([
        UserSystemRole(user_id=old_coordinator.id, role_id=coordinator_role.id),
        UserSystemRole(user_id=replacement_coordinator.id, role_id=coordinator_role.id),
        ProjectCoordinatorAssignment(
            project_id=folder.project_id,
            coordinator_user_id=old_coordinator.id,
            assigned_by=admin_user.id,
            is_active=True,
        ),
    ])
    test_db.commit()

    response = client.post(
        f"/api/v1/admin/users/{departing_user.id}/deactivate",
        headers=_admin_headers(client),
        json={
            "reason": "Employment ended",
            "coordinator_replacements": {
                str(folder.project_id): str(replacement_coordinator.id)
            },
            "key_person_replacements": {
                str(folder.id): str(replacement_member.id)
            },
        },
    )
    assert response.status_code == 200, response.text

    impact_notice = test_db.scalar(
        select(Notification).where(
            Notification.recipient_user_id == replacement_coordinator.id,
            Notification.project_id == folder.project_id,
            Notification.event_type == "USER_DEACTIVATED_IMPACT",
        )
    )
    assignment_notice = test_db.scalar(
        select(Notification).where(
            Notification.recipient_user_id == replacement_coordinator.id,
            Notification.project_id == folder.project_id,
            Notification.event_type == "PROJECT_COORDINATOR_ASSIGNED",
        )
    )
    assert impact_notice is not None
    assert impact_notice.reference_type == "project"
    assert assignment_notice is not None
    assert assignment_notice.reference_id == folder.project_id
