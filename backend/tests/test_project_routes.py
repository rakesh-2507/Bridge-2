"""API tests for project creation, membership, work allocation, and activation."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import app
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.notifications import Notification
from app.models.project import (
    FolderAssignment,
    FolderProgressAudit,
    FolderSchedule,
    Project,
    ProjectFolder,
    ProjectMember,
    ProjectRoleAssignment,
    ProjectTemplate,
    TemplateFolder,
    TemplateFolderRoleRequirement,
    TemplateFolderSchedule,
    TemplateVersion,
    TemplateWorkRole,
)
from app.services.notifications import create_notification, purge_expired_notifications


@pytest.fixture
def api_data() -> Generator[tuple[TestClient, Session, dict[str, object]], None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = factory()
    roles = {
        code: SystemRole(code=code, name=code.title())
        for code in ("ADMIN", "COORDINATOR", "PROJECT_MEMBER")
    }
    db.add_all(roles.values())
    db.flush()
    users = {
        "admin": User(full_name="Admin", email="api-admin@example.test", password_hash="x"),
        "coordinator": User(full_name="Coordinator", email="api-coord@example.test", password_hash="x"),
        "coordinator2": User(full_name="Coordinator Two", email="api-coord2@example.test", password_hash="x"),
        "member": User(full_name="Member", email="api-member@example.test", password_hash="x"),
        "outsider": User(full_name="Outsider", email="api-outsider@example.test", password_hash="x"),
        "member2": User(full_name="Member Two", email="api-member2@example.test", password_hash="x"),
    }
    db.add_all(users.values())
    db.flush()
    for key, code in (
        ("admin", "ADMIN"),
        ("coordinator", "COORDINATOR"),
        ("coordinator2", "COORDINATOR"),
        ("member", "PROJECT_MEMBER"),
        ("member2", "PROJECT_MEMBER"),
    ):
        db.add(UserSystemRole(user_id=users[key].id, role_id=roles[code].id))
    template = ProjectTemplate(name="API Template", created_by=users["admin"].id)
    db.add(template)
    db.flush()
    version = TemplateVersion(template_id=template.id, version_number=1, status="PUBLISHED")
    db.add(version)
    db.flush()
    folder = TemplateFolder(template_version_id=version.id, name="Root", sort_order=1)
    db.add(folder)
    db.flush()
    work_role = TemplateWorkRole(template_version_id=version.id, name="Engineer")
    db.add(work_role)
    db.flush()
    db.add_all([
        TemplateFolderRoleRequirement(
            template_version_id=version.id,
            template_folder_id=folder.id,
            template_work_role_id=work_role.id,
            is_required=True,
        ),
        TemplateFolderSchedule(
            template_version_id=version.id,
            template_folder_id=folder.id,
            duration_days=5,
        ),
    ])
    db.commit()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(settings, "jwt_secret_key", "test-only-secret-key-that-is-long-enough")

    def override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, db, {
            **users, "template_version": version, "template_folder": folder, "work_role": work_role
        }
    app.dependency_overrides.clear()
    monkeypatch.undo()
    db.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def configure_project_test_schedules(db: Session, project_id: uuid.UUID) -> None:
    """Configure project-owned schedules in tests, independently of the template."""
    project = db.get(Project, project_id)
    assert project is not None
    folders = db.scalars(
        select(ProjectFolder).where(ProjectFolder.project_id == project_id)
    ).all()
    existing = {
        item.project_folder_id
        for item in db.scalars(
            select(FolderSchedule).where(FolderSchedule.project_id == project_id)
        ).all()
    }
    for folder in folders:
        if folder.id not in existing:
            db.add(
                FolderSchedule(
                    project_id=project_id,
                    project_folder_id=folder.id,
                    folder_source="TEMPLATE",
                    planned_start_date=project.start_date,
                    planned_end_date=project.start_date + timedelta(days=4),
                    duration_days=5,
                )
            )
    if folders:
        project.calculated_end_date = project.start_date + timedelta(days=4)
    db.commit()


def test_admin_creates_project_from_published_template(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    data["coordinator"].password_hash = hash_password("Api-Test-Password-42")
    data["member"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    response = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "project_code": "API-001",
            "name": "API Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
            "initial_member_user_ids": [str(data["member"].id)],
        },
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["status"] == "DRAFT"
    initial_member = db.scalar(select(ProjectMember).where(
        ProjectMember.project_id == uuid.UUID(result["id"]),
        ProjectMember.user_id == data["member"].id,
        ProjectMember.status == "ACTIVE",
    ))
    assert initial_member is not None
    assert result["calculated_end_date"] is None
    assert db.scalar(select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(result["id"]))) is not None
    coordinator_notice = db.scalar(
        select(Notification).where(
            Notification.recipient_user_id == data["coordinator"].id,
            Notification.event_type == "PROJECT_COORDINATOR_ASSIGNED",
        )
    )
    assert coordinator_notice is not None
    assert coordinator_notice.project_id == uuid.UUID(result["id"])


def test_roleless_users_can_be_project_coordinator_and_member(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    coordinator_created = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "full_name": "Roleless Coordinator",
            "email": "roleless-coordinator@example.test",
            "password": "Api-Test-Password-42",
        },
    )
    member_created = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "full_name": "Roleless Member",
            "email": "roleless-member@example.test",
            "password": "Api-Test-Password-42",
        },
    )
    assert coordinator_created.status_code == 201
    assert member_created.status_code == 201
    assert coordinator_created.json()["system_roles"] == []
    assert member_created.json()["system_roles"] == []

    project_response = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "ROLELESS-001",
            "name": "Roleless Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": coordinator_created.json()["id"],
        },
    )
    assert project_response.status_code == 201, project_response.text
    project_id = project_response.json()["id"]

    coordinator_login = client.post(
        "/api/v1/auth/login",
        json={"email": "roleless-coordinator@example.test", "password": "Api-Test-Password-42"},
    )
    coordinator_headers = {"Authorization": f"Bearer {coordinator_login.json()['access_token']}"}
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": member_created.json()["id"]},
    )
    assert added.status_code == 201, added.text

    assigned = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": added.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert assigned.status_code == 201, assigned.text

    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers)
    assert activated.status_code == 200, activated.text

    coordinator_projects = client.get("/api/v1/projects", headers=coordinator_headers)
    assert coordinator_projects.status_code == 200
    assert any(item["id"] == project_id for item in coordinator_projects.json())
    coordinator_detail = client.get(f"/api/v1/projects/{project_id}", headers=coordinator_headers)
    assert coordinator_detail.status_code == 200

    member_login = client.post(
        "/api/v1/auth/login",
        json={"email": "roleless-member@example.test", "password": "Api-Test-Password-42"},
    )
    member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}
    member_projects = client.get("/api/v1/projects", headers=member_headers)
    assert member_projects.status_code == 200
    assert any(item["id"] == project_id for item in member_projects.json())
    member_detail = client.get(f"/api/v1/projects/{project_id}", headers=member_headers)
    assert member_detail.status_code == 200
    member_folders = client.get(f"/api/v1/projects/{project_id}/folders", headers=member_headers)
    assert member_folders.status_code == 200

    coordinator_dashboard = client.get("/api/v1/dashboard/summary", headers=coordinator_headers)
    assert coordinator_dashboard.status_code == 200
    assert any(item["id"] == project_id for item in coordinator_dashboard.json()["projects"])
    member_dashboard = client.get("/api/v1/dashboard/summary", headers=member_headers)
    assert member_dashboard.status_code == 200
    assert any(item["id"] == project_id for item in member_dashboard.json()["projects"])

    assert db.scalar(
        select(UserSystemRole).where(
            UserSystemRole.user_id == uuid.UUID(coordinator_created.json()["id"])
        )
    ) is None
    assert db.scalar(
        select(UserSystemRole).where(
            UserSystemRole.user_id == uuid.UUID(member_created.json()["id"])
        )
    ) is None


def test_admin_adds_member_coordinator_assigns_work_role_and_activates(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-002",
            "name": "Activation Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-02-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    initial_members = client.get(f"/api/v1/projects/{project_id}/members", headers=admin_headers)
    assert initial_members.status_code == 200, initial_members.text
    assert initial_members.json() == []
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=admin_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert added.status_code == 201, added.text
    assert client.get(f"/api/v1/projects/{project_id}/members", headers=admin_headers).status_code == 200
    member_notice = db.scalar(
        select(Notification).where(
            Notification.recipient_user_id == data["member"].id,
            Notification.project_id == uuid.UUID(project_id),
            Notification.event_type == "PROJECT_MEMBER_ADDED",
        )
    )
    assert member_notice is not None
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": added.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    # Schedules are project-specific and are now configured after template creation.
    from datetime import date

    project_folders = db.scalars(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    ).all()
    for folder in project_folders:
        db.add(
            FolderSchedule(
                project_id=uuid.UUID(project_id),
                project_folder_id=folder.id,
                folder_source="TEMPLATE",
                planned_start_date=date(2027, 2, 1),
                planned_end_date=date(2027, 2, 5),
                duration_days=5,
            )
        )
    project = db.get(Project, uuid.UUID(project_id))
    project.calculated_end_date = date(2027, 2, 5)
    db.commit()
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers)
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "ACTIVE"
    activation_notice = db.scalar(
        select(Notification).where(
            Notification.recipient_user_id == data["member"].id,
            Notification.project_id == uuid.UUID(project_id),
            Notification.event_type == "PROJECT_ACTIVATED",
        )
    )
    assert activation_notice is not None
    assignment = db.scalar(select(FolderAssignment).where(FolderAssignment.project_id == uuid.UUID(project_id)))
    assert assignment is not None and assignment.is_key_person


def test_project_member_cannot_manage_membership(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-003",
            "name": "Permission Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    project_id = created.json()["id"]
    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    denied = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"user_id": str(data["outsider"].id)},
    )
    assert denied.status_code == 404






def test_coordinator_can_add_direct_assignee_and_replace_key_person(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-004",
            "name": "Folder Assignment Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-04-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {coordinator_token}"}
    first_member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member"].id)},
    )
    second_member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member2"].id)},
    )
    assert first_member.status_code == second_member.status_code == 201
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=headers,
        json={
            "project_member_id": first_member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    folder = db.scalar(select(ProjectFolder).where(
        ProjectFolder.project_id == uuid.UUID(project_id)
    ))
    added = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=headers,
        json={"project_member_id": second_member.json()["id"]},
    )
    assert added.status_code == 201, added.text
    assert added.json()["is_key_person"] is False
    selected = client.put(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/key-person",
        headers=headers,
        json={"project_member_id": second_member.json()["id"]},
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["is_key_person"] is True
    assignments = db.scalars(
        select(FolderAssignment).where(FolderAssignment.project_folder_id == folder.id)
    ).all()
    assert sum(item.is_key_person for item in assignments) == 1
    assert next(item for item in assignments if item.project_member_id == uuid.UUID(first_member.json()["id"])).is_key_person is False



def test_coordinator_removes_member_replaces_key_person_and_allows_rejoin(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-005",
            "name": "Member Removal Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-05-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {coordinator_token}"}
    first = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member"].id)},
    )
    second = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member2"].id)},
    )
    assert first.status_code == second.status_code == 201
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=headers,
        json={
            "project_member_id": first.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    )
    direct = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=headers,
        json={"project_member_id": second.json()["id"]},
    )
    assert direct.status_code == 201, direct.text
    removed = client.post(
        f"/api/v1/projects/{project_id}/members/{first.json()['id']}/remove",
        headers=headers,
        json={
            "reason": "Resource reassigned to another team member",
            "key_person_replacements": {str(folder.id): second.json()["id"]},
        },
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["status"] == "REMOVED"
    assert removed.json()["removal_reason"] == "Resource reassigned to another team member"

    old_member = db.get(ProjectMember, uuid.UUID(first.json()["id"]))
    old_folder_assignment = db.scalar(
        select(FolderAssignment).where(
            FolderAssignment.project_member_id == uuid.UUID(first.json()["id"])
        )
    )
    old_role_assignment = db.scalar(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_member_id == uuid.UUID(first.json()["id"])
        )
    )
    replacement_assignment = db.scalar(
        select(FolderAssignment).where(
            FolderAssignment.project_member_id == uuid.UUID(second.json()["id"]),
            FolderAssignment.project_folder_id == folder.id,
        )
    )
    assert old_member is not None and old_member.left_at is not None
    assert old_folder_assignment.status == "REVOKED"
    assert old_folder_assignment.is_key_person is False
    assert old_role_assignment.status == "ENDED"
    assert replacement_assignment.is_key_person is True

    history = client.get(
        f"/api/v1/projects/{project_id}/members/history",
        headers=headers,
    )
    assert history.status_code == 200
    historical_member = next(item for item in history.json() if item["id"] == first.json()["id"])
    assert historical_member["removal_reason"] == "Resource reassigned to another team member"

    rejoined = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member"].id)},
    )
    assert rejoined.status_code == 201, rejoined.text
    assert rejoined.json()["id"] != first.json()["id"]
    assert rejoined.json()["status"] == "ACTIVE"
    assert db.get(ProjectMember, uuid.UUID(first.json()["id"])).status == "REMOVED"


def test_cannot_remove_only_key_person_without_replacement(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-006",
            "name": "Key Person Protection Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-06-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {coordinator_token}"}
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member"].id)},
    )
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    blocked = client.post(
        f"/api/v1/projects/{project_id}/members/{member.json()['id']}/remove",
        headers=headers,
        json={"reason": "Member reassigned"},
    )
    assert blocked.status_code == 409
    current = db.get(ProjectMember, uuid.UUID(member.json()["id"]))
    assert current.status == "ACTIVE"
    folder_assignment = db.scalar(
        select(FolderAssignment).where(
            FolderAssignment.project_member_id == uuid.UUID(member.json()["id"])
        )
    )
    assert folder_assignment.status == "ACTIVE" and folder_assignment.is_key_person



def test_project_member_can_leave_when_not_key_person_and_history_is_preserved(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-007",
            "name": "Member Leave Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-07-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    first = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    second = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member2"].id)},
    )
    for item in (first, second):
        assigned = client.post(
            f"/api/v1/projects/{project_id}/role-assignments",
            headers=coordinator_headers,
            json={
                "project_member_id": item.json()["id"],
                "template_work_role_id": str(data["work_role"].id),
            },
        )
        assert assigned.status_code == 201, assigned.text

    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member2"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    member_headers = {"Authorization": f"Bearer {member_token}"}
    leave_request = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=member_headers,
        json={"reason": "I need to leave this project"},
    )
    assert leave_request.status_code == 201, leave_request.text
    assert leave_request.json()["status"] == "PENDING"

    approved = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{leave_request.json()['id']}/decision",
        headers=coordinator_headers,
        json={"decision": "APPROVE"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    left_member_id = uuid.UUID(second.json()["id"])
    assert db.get(ProjectMember, left_member_id).status == "LEFT"
    role_assignment = db.scalar(
        select(ProjectRoleAssignment).where(
            ProjectRoleAssignment.project_member_id == left_member_id
        )
    )
    folder_assignment = db.scalar(
        select(FolderAssignment).where(FolderAssignment.project_member_id == left_member_id)
    )
    assert role_assignment.status == "ENDED"
    assert folder_assignment.status == "REVOKED"
    assert folder_assignment.is_key_person is False


def test_project_member_key_person_cannot_leave_without_coordinator_replacement(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-008",
            "name": "Key Person Leave Protection",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-08-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers={"Authorization": f"Bearer {coordinator_token}"},
        json={"user_id": str(data["member"].id)},
    )
    assert added.status_code == 201, added.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers={"Authorization": f"Bearer {coordinator_token}"},
        json={
            "project_member_id": added.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    member_headers = {"Authorization": f"Bearer {member_token}"}
    leave_request = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=member_headers,
        json={"reason": "I need to leave this project"},
    )
    assert leave_request.status_code == 201, leave_request.text
    blocked = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{leave_request.json()['id']}/decision",
        headers={"Authorization": f"Bearer {coordinator_token}"},
        json={"decision": "APPROVE"},
    )
    assert blocked.status_code == 409, blocked.text
    assert "replacement Key Person" in blocked.json()["detail"]
    assert db.get(ProjectMember, uuid.UUID(added.json()["id"])).status == "ACTIVE"


def test_admin_replaces_project_coordinator_and_history_is_preserved(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import ProjectCoordinatorAssignment

    for key in ("admin", "coordinator", "coordinator2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "project_code": "API-009",
            "name": "Coordinator Transfer Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-09-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    changed = client.put(
        f"/api/v1/projects/{project_id}/coordinator",
        headers=headers,
        json={
            "coordinator_user_id": str(data["coordinator2"].id),
            "reason": "Coordinator role transferred to another team lead",
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["coordinator_user_id"] == str(data["coordinator2"].id)
    assert changed.json()["is_active"] is True
    assignments = db.scalars(
        select(ProjectCoordinatorAssignment)
        .where(ProjectCoordinatorAssignment.project_id == uuid.UUID(project_id))
        .order_by(ProjectCoordinatorAssignment.assigned_at)
    ).all()
    assert len(assignments) == 2
    assert assignments[0].is_active is False
    assert assignments[0].ended_at is not None
    assert assignments[0].reason == "Coordinator role transferred to another team lead"
    assert assignments[1].is_active is True
    history = client.get(
        f"/api/v1/projects/{project_id}/coordinator/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 2


def test_coordinator_revokes_folder_assignment_and_replaces_key_person(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-010",
            "name": "Assignment Revocation Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-10-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {coordinator_token}"}
    members = []
    for key in ("member", "member2"):
        response = client.post(
            f"/api/v1/projects/{project_id}/members",
            headers=headers,
            json={"user_id": str(data[key].id)},
        )
        assert response.status_code == 201, response.text
        members.append(response.json()["id"])

    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    )
    assignments = []
    for member_id in members:
        response = client.post(
            f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
            headers=headers,
            json={"project_member_id": member_id},
        )
        assert response.status_code == 201, response.text
        assignments.append(response.json())
    assert assignments[0]["is_key_person"] is True
    assert assignments[1]["is_key_person"] is False

    revoked = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments/{assignments[0]['id']}/revoke",
        headers=headers,
        json={"replacement_key_person_member_id": members[1]},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "REVOKED"
    assert revoked.json()["is_key_person"] is False
    replacement = db.get(FolderAssignment, uuid.UUID(assignments[1]["id"]))
    assert replacement.is_key_person is True

    blocked = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments/{assignments[1]['id']}/revoke",
        headers=headers,
        json={},
    )
    assert blocked.status_code == 409
    assert db.get(FolderAssignment, uuid.UUID(assignments[1]["id"])).status == "ACTIVE"



def test_member_creates_and_renames_only_own_folder_in_assigned_area(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-FOLDER-01",
            "name": "Member Folder Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-06-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers)
    assert activated.status_code == 200, activated.text

    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    member_headers = {"Authorization": f"Bearer {member_token}"}
    root = db.scalar(select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id)))
    folder = client.post(
        f"/api/v1/projects/{project_id}/folders",
        headers=member_headers,
        json={"parent_folder_id": str(root.id), "name": "  Working Notes  "},
    )
    assert folder.status_code == 201, folder.text
    assert folder.json()["name"] == "Working Notes"
    assert folder.json()["folder_source"] == "MEMBER_CREATED"
    assert folder.json()["created_by"] == str(data["member"].id)

    renamed = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.json()['id']}/name",
        headers=member_headers,
        json={"name": "Final Notes"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Final Notes"

    denied = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.json()['id']}/name",
        headers=coordinator_headers,
        json={"name": "Coordinator Rename"},
    )
    assert denied.status_code == 404



def test_project_member_uploads_valid_file_and_rejects_invalid_file_independently(
    api_data, tmp_path, monkeypatch
) -> None:
    client, db, data = api_data
    from app.core.config import settings
    from app.core.security import hash_password
    from app.models.document import Document, DocumentRestoreAudit, DocumentVersion
    from app.models.project import Project, ProjectFolder
    from app.services.storage import LocalFileStorage

    monkeypatch.setattr(settings, "private_storage_path", tmp_path / "private-files")
    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-UPLOAD-001",
            "name": "Document Upload Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-07-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers)
    assert activated.status_code == 200, activated.text

    folder = db.scalar(select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id)))
    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    response = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers={"Authorization": f"Bearer {member_token}"},
        files=[
            ("files", ("valid.pdf", b"%PDF-1.7\
content", "application/pdf")),
            ("files", ("blocked.exe", b"MZ executable", "application/octet-stream")),
        ],
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert [item["accepted"] for item in payload["files"]] == [True, False]
    assert payload["files"][0]["scan_status"] == "PENDING_SCAN"
    assert payload["files"][1]["error_code"] == "FILE_TYPE_NOT_ALLOWED"

    document = db.scalar(select(Document).where(Document.project_id == uuid.UUID(project_id)))
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == document.id))
    assert document.original_uploader_id == data["member"].id
    assert version.uploaded_by == data["member"].id
    assert version.is_current is False
    assert version.scan_status == "PENDING_SCAN"
    assert (settings.private_storage_path / version.storage_key[:2] / version.storage_key).read_bytes() == b"%PDF-1.7\
content"


    # A new version is immutable and does not replace the existing version.
    revised = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions",
        headers={"Authorization": f"Bearer {member_token}"},
        files={"file": ("revision.pdf", b"%PDF-1.7\
revision", "application/pdf")},
    )
    assert revised.status_code == 200, revised.text
    revised_payload = revised.json()
    assert revised_payload["accepted"] is True
    assert revised_payload["version_number"] == 2
    assert revised_payload["scan_status"] == "PENDING_SCAN"
    assert revised_payload["download_available"] is False
    db.refresh(document)
    versions = db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_number)
    ).all()
    assert document.original_uploader_id == data["member"].id
    assert len(versions) == 2
    assert versions[0].id == version.id
    assert versions[0].uploaded_by == data["member"].id
    assert versions[0].is_current is False
    assert versions[1].uploaded_by == data["member"].id
    assert versions[1].scan_status == "PENDING_SCAN"
    assert versions[1].is_current is False

    # A CLEAN result promotes the version; failed scans remain quarantined.
    from app.services.document_scanning import record_scan_result

    record_scan_result(
        db,
        version.id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
        scanner_version="1.0",
        scan_result_code="CLEAN",
    )
    db.commit()
    db.refresh(version)
    assert version.scan_status == "CLEAN"
    assert version.is_current is True

    second_version_id = uuid.UUID(revised_payload["version_id"])
    pending_download = client.get(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{second_version_id}/download",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert pending_download.status_code == 404

    record_scan_result(
        db,
        second_version_id,
        scan_status="SCAN_FAILED",
        scanner_identifier="test-scanner",
        scanner_version="1.0",
        scan_result_code="SCANNER_UNAVAILABLE",
    )
    db.commit()
    db.refresh(version)
    second_version = db.get(DocumentVersion, second_version_id)
    assert version.is_current is True
    assert second_version.scan_status == "SCAN_FAILED"
    assert second_version.is_current is False
    failed_scan_download = client.get(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{second_version_id}/download",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert failed_scan_download.status_code == 404

    # A retry that returns CLEAN promotes the new version and demotes the old one.
    record_scan_result(
        db,
        second_version_id,
        scan_status="CLEAN",
        scanner_identifier="test-scanner",
        scanner_version="1.0",
        scan_result_code="CLEAN",
    )
    db.commit()
    db.refresh(version)
    db.refresh(second_version)
    assert version.is_current is False
    assert second_version.scan_status == "CLEAN"
    assert second_version.is_current is True

    # Only CLEAN versions can be downloaded; historical CLEAN versions remain available.
    download_url = (
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{version.id}/download"
    )
    historical_download = client.get(
        download_url, headers={"Authorization": f"Bearer {member_token}"}
    )
    assert historical_download.status_code == 200, historical_download.text
    assert historical_download.content == (
        settings.private_storage_path / version.storage_key[:2] / version.storage_key
    ).read_bytes()
    assert historical_download.headers["content-disposition"].startswith("attachment;")
    assert historical_download.headers["x-content-type-options"] == "nosniff"
    assert historical_download.headers["cache-control"] == "private, no-store"

    current_download = client.get(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{second_version.id}/download",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert current_download.status_code == 200, current_download.text

    coordinator_download = client.get(download_url, headers=coordinator_headers)
    assert coordinator_download.status_code == 200, coordinator_download.text
    admin_download = client.get(
        download_url, headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert admin_download.status_code == 200, admin_download.text

    # A CLEAN status does not make corrupted stored bytes safe to download.
    current_storage_path = (
        settings.private_storage_path
        / second_version.storage_key[:2]
        / second_version.storage_key
    )
    current_bytes = current_storage_path.read_bytes()
    current_storage_path.write_bytes(bytes([current_bytes[0] ^ 1]) + current_bytes[1:])
    corrupted_download = client.get(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{second_version.id}/download",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert corrupted_download.status_code == 409
    current_storage_path.write_bytes(current_bytes)

    # Admin and Coordinator privileges do not bypass a soft-deleted parent folder.
    folder = db.get(ProjectFolder, document.folder_id)
    assert folder is not None
    folder.deleted_at = datetime.now(UTC)
    db.commit()
    for headers in (
        {"Authorization": f"Bearer {member_token}"},
        coordinator_headers,
        {"Authorization": f"Bearer {admin_token}"},
    ):
        deleted_folder_download = client.get(download_url, headers=headers)
        assert deleted_folder_download.status_code == 404
    folder.deleted_at = None
    db.commit()

    # An infected version is never downloadable and does not replace the CLEAN current version.
    infected_upload = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions",
        headers={"Authorization": f"Bearer {member_token}"},
        files={"file": ("infected.pdf", b"%PDF-1.7\
infected", "application/pdf")},
    )
    assert infected_upload.status_code == 200, infected_upload.text
    infected_version_id = uuid.UUID(infected_upload.json()["version_id"])
    record_scan_result(
        db,
        infected_version_id,
        scan_status="INFECTED",
        scanner_identifier="test-scanner",
        scanner_version="1.0",
        scan_result_code="MALWARE_DETECTED",
    )
    db.commit()
    infected_download = client.get(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions/{infected_version_id}/download",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert infected_download.status_code == 404
    assert db.get(DocumentVersion, second_version_id).is_current is True

    # Infected quarantine bytes are purged after 30 days, independently of document deletion.
    from app.services.document_retention import purge_expired_infected_document_bytes

    infected_version = db.get(DocumentVersion, infected_version_id)
    infected_storage_path = (
        settings.private_storage_path / infected_version.storage_key[:2] / infected_version.storage_key
    )
    detected_at = infected_version.detected_at
    if detected_at.tzinfo is None:
        detected_at = detected_at.replace(tzinfo=UTC)
    infected_version.detected_at = detected_at - timedelta(days=29)
    db.commit()
    too_early_infected = purge_expired_infected_document_bytes(
        db, LocalFileStorage(settings.private_storage_path), now=detected_at
    )
    assert too_early_infected.eligible_versions == 0
    assert infected_storage_path.exists()

    infected_version.detected_at = detected_at - timedelta(days=30, seconds=1)
    db.commit()
    infected_purge = purge_expired_infected_document_bytes(
        db, LocalFileStorage(settings.private_storage_path), now=detected_at
    )
    assert infected_purge.eligible_versions == 1
    assert infected_purge.purged_versions == 1
    assert infected_purge.failed_versions == 0
    db.commit()
    db.refresh(infected_version)
    assert infected_version.scan_status == "INFECTED"
    assert infected_version.detected_at.replace(tzinfo=UTC) == (
        detected_at - timedelta(days=30, seconds=1)
    )
    assert infected_version.bytes_deleted_at.replace(tzinfo=UTC) == detected_at
    assert not infected_storage_path.exists()

    # Unassigned organization users cannot upload into a project folder.
    data["outsider"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    outsider_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["outsider"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    denied = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers={"Authorization": f"Bearer {outsider_token}"},
        files=[("files", ("outsider.pdf", b"%PDF-1.7\
content", "application/pdf"))],
    )
    assert denied.status_code == 404
    denied_download = client.get(
        download_url, headers={"Authorization": f"Bearer {outsider_token}"}
    )
    assert denied_download.status_code == 404
    denied_version = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions",
        headers={"Authorization": f"Bearer {outsider_token}"},
        files={"file": ("unauthorized.pdf", b"%PDF-1.7\
nope", "application/pdf")},
    )
    assert denied_version.status_code == 404

    # Batch limits reject every file before any storage or metadata writes.
    monkeypatch.setattr(settings, "max_upload_files_per_batch", 1)
    limited = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers={"Authorization": f"Bearer {member_token}"},
        files=[
            ("files", ("one.pdf", b"%PDF-1.7\
one", "application/pdf")),
            ("files", ("two.pdf", b"%PDF-1.7\
two", "application/pdf")),
        ],
    )
    assert limited.status_code == 200, limited.text
    assert [item["error_code"] for item in limited.json()["files"]] == [
        "BATCH_FILE_COUNT_EXCEEDED",
        "BATCH_FILE_COUNT_EXCEEDED",
    ]
    assert db.query(Document).count() == 1

    # Storage failures return a retryable per-file result and create no metadata.
    monkeypatch.setattr(settings, "max_upload_files_per_batch", 20)

    def fail_store(_self, _stream):
        raise OSError("simulated storage failure")

    monkeypatch.setattr(LocalFileStorage, "store", fail_store)
    failed = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers={"Authorization": f"Bearer {member_token}"},
        files=[("files", ("retry.pdf", b"%PDF-1.7\
retry", "application/pdf"))],
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["files"][0]["accepted"] is False
    assert failed.json()["files"][0]["error_code"] == "UPLOAD_STORAGE_OR_DATABASE_FAILED"
    assert db.query(Document).count() == 1

    # If metadata commit fails after bytes are written, remove the orphaned object.
    monkeypatch.undo()
    monkeypatch.setattr(settings, "private_storage_path", tmp_path / "private-files")
    from sqlalchemy.exc import SQLAlchemyError

    def fail_commit():
        raise SQLAlchemyError("simulated database failure")

    monkeypatch.setattr(db, "commit", fail_commit)
    failed_commit = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers={"Authorization": f"Bearer {member_token}"},
        files=[("files", ("db-failure.pdf", b"%PDF-1.7\
db-failure", "application/pdf"))],
    )
    assert failed_commit.status_code == 200, failed_commit.text
    assert failed_commit.json()["files"][0]["accepted"] is False
    assert failed_commit.json()["files"][0]["error_code"] == "UPLOAD_STORAGE_OR_DATABASE_FAILED"
    assert db.query(Document).count() == 1
    stored_objects = list((settings.private_storage_path).rglob("*"))
    assert len([path for path in stored_objects if path.is_file()]) == 2

    # Failed version metadata commits also remove the newly written object.
    failed_version_commit = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/versions",
        headers={"Authorization": f"Bearer {member_token}"},
        files={"file": ("revision-db-failure.pdf", b"%PDF-1.7\
revision-failure", "application/pdf")},
    )
    assert failed_version_commit.status_code == 200, failed_version_commit.text
    assert failed_version_commit.json()["accepted"] is False
    assert failed_version_commit.json()["error_code"] == "UPLOAD_STORAGE_OR_DATABASE_FAILED"
    assert db.query(DocumentVersion).filter(
        DocumentVersion.document_id == document.id
    ).count() == 3
    stored_objects = list(settings.private_storage_path.rglob("*"))
    assert len([path for path in stored_objects if path.is_file()]) == 2

    # Restore the real commit method before testing subsequent document operations.
    monkeypatch.undo()
    monkeypatch.setattr(settings, "private_storage_path", tmp_path / "private-files")

    # Document creator can rename within their folder scope; other roles cannot override ownership.
    renamed_document = client.patch(
        f"/api/v1/projects/{project_id}/documents/{document.id}/name",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"display_name": "  Final Project Report.pdf  "},
    )
    assert renamed_document.status_code == 200, renamed_document.text
    assert renamed_document.json()["display_name"] == "Final Project Report.pdf"
    db.refresh(document)
    assert document.display_name == "Final Project Report.pdf"
    assert document.original_filename == "valid.pdf"

    coordinator_rename = client.patch(
        f"/api/v1/projects/{project_id}/documents/{document.id}/name",
        headers=coordinator_headers,
        json={"display_name": "Coordinator Rename.pdf"},
    )
    assert coordinator_rename.status_code == 404

    # Only the original uploader can soft-delete; bytes and immutable versions are retained.
    coordinator_delete = client.request(
        "DELETE",
        f"/api/v1/projects/{project_id}/documents/{document.id}",
        headers=coordinator_headers,
        json={"reason": "Coordinator cannot delete owner content"},
    )
    assert coordinator_delete.status_code == 404

    storage_path = settings.private_storage_path / version.storage_key[:2] / version.storage_key
    original_bytes = storage_path.read_bytes()
    version_count_before_delete = db.query(DocumentVersion).filter(
        DocumentVersion.document_id == document.id
    ).count()
    deleted = client.request(
        "DELETE",
        f"/api/v1/projects/{project_id}/documents/{document.id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"reason": "No longer required by the project"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == "true"
    db.refresh(document)
    assert document.deleted_at is not None
    assert document.deleted_by == data["member"].id
    assert document.deletion_reason == "No longer required by the project"
    assert db.query(DocumentVersion).filter(
        DocumentVersion.document_id == document.id
    ).count() == version_count_before_delete
    assert storage_path.read_bytes() == original_bytes


    # Admin-only restore is available only within 90 days and requires live clean bytes.
    deleted_at = document.deleted_at
    if deleted_at.tzinfo is None:
        deleted_at = deleted_at.replace(tzinfo=UTC)
    document.deleted_at = deleted_at - timedelta(days=91)
    db.commit()
    expired_restore = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Restore an expired document"},
    )
    assert expired_restore.status_code == 409
    document.deleted_at = deleted_at
    db.commit()

    from unittest.mock import patch

    with patch.object(LocalFileStorage, "open", side_effect=FileNotFoundError):
        missing_bytes_restore = client.post(
            f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"reason": "Restore with missing bytes"},
        )
    assert missing_bytes_restore.status_code == 409

    # Corruption of the current CLEAN version must block document restoration.
    current_storage_path = (
        settings.private_storage_path
        / second_version.storage_key[:2]
        / second_version.storage_key
    )
    current_bytes = current_storage_path.read_bytes()
    current_storage_path.write_bytes(bytes([current_bytes[0] ^ 1]) + current_bytes[1:])
    corrupted_bytes_restore = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Restore with corrupted bytes"},
    )
    assert corrupted_bytes_restore.status_code == 409
    current_storage_path.write_bytes(current_bytes)

    member_restore = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"reason": "Member cannot restore"},
    )
    assert member_restore.status_code == 403
    coordinator_restore = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers=coordinator_headers,
        json={"reason": "Coordinator cannot restore"},
    )
    assert coordinator_restore.status_code == 403

    project = db.get(Project, uuid.UUID(project_id))
    for blocked_status in ("ON_HOLD", "COMPLETED", "CANCELLED"):
        project.status = blocked_status
        db.commit()
        blocked_restore = client.post(
            f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"reason": "Restore must be blocked outside active projects"},
        )
        assert blocked_restore.status_code == 409
    project.status = "ACTIVE"
    db.commit()

    # A document cannot be restored beneath a soft-deleted parent folder.
    parent_folder = db.get(ProjectFolder, document.folder_id)
    assert parent_folder is not None
    parent_folder.deleted_at = datetime.now(UTC)
    db.commit()
    deleted_parent_restore = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Restore beneath deleted folder"},
    )
    assert deleted_parent_restore.status_code == 409
    parent_folder.deleted_at = None
    db.commit()

    restored = client.post(
        f"/api/v1/projects/{project_id}/documents/{document.id}/restore",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Restore required project evidence"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["restored"] == "true"
    db.refresh(document)
    assert document.deleted_at is None
    assert document.deleted_by is None
    assert document.deletion_reason is None
    assert document.original_uploader_id == data["member"].id
    assert storage_path.read_bytes() == original_bytes

    # A purge pass must not select a document after Admin has restored it,
    # even when the original deletion timestamp is now beyond retention.
    from app.services.document_retention import purge_expired_document_bytes

    restored_purge = purge_expired_document_bytes(
        db,
        LocalFileStorage(settings.private_storage_path),
        now=deleted_at + timedelta(days=91),
    )
    assert restored_purge.eligible_versions == 0
    assert storage_path.read_bytes() == original_bytes

    restore_audit = db.scalar(
        select(DocumentRestoreAudit).where(DocumentRestoreAudit.document_id == document.id)
    )
    assert restore_audit is not None
    assert restore_audit.restored_by == data["admin"].id
    assert restore_audit.restore_reason == "Restore required project evidence"
    assert restore_audit.prior_deleted_by == data["member"].id
    assert restore_audit.prior_deletion_reason == "No longer required by the project"
    assert restore_audit.prior_deleted_at.replace(tzinfo=UTC) == deleted_at

    # Restored content can be soft-deleted again by its original uploader.
    deleted_again = client.request(
        "DELETE",
        f"/api/v1/projects/{project_id}/documents/{document.id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"reason": "Evidence is no longer required"},
    )
    assert deleted_again.status_code == 200, deleted_again.text
    db.refresh(document)
    assert document.deleted_at is not None
    assert db.query(DocumentRestoreAudit).filter(
        DocumentRestoreAudit.document_id == document.id
    ).count() == 1

    # Bytes remain available until the complete 90-day retention period expires.
    from app.models.document import DocumentVersion
    from app.services.document_retention import purge_expired_document_bytes
    from app.services.storage import LocalFileStorage

    deleted_at = document.deleted_at
    if deleted_at.tzinfo is None:
        deleted_at = deleted_at.replace(tzinfo=UTC)
    document.deleted_at = deleted_at - timedelta(days=89)
    db.commit()
    storage = LocalFileStorage(settings.private_storage_path)
    too_early = purge_expired_document_bytes(db, storage, now=deleted_at)
    assert too_early.eligible_versions == 0
    assert storage_path.exists()

    document.deleted_at = deleted_at
    db.commit()
    purge_time = deleted_at + timedelta(days=90, seconds=1)
    purged = purge_expired_document_bytes(db, storage, now=purge_time)
    assert purged.eligible_versions == version_count_before_delete - 1
    assert purged.purged_versions == version_count_before_delete - 1
    assert purged.failed_versions == 0
    db.commit()
    retained_versions = db.scalars(
        select(DocumentVersion).where(DocumentVersion.document_id == document.id)
    ).all()
    assert len(retained_versions) == version_count_before_delete
    assert all(item.bytes_deleted_at is not None for item in retained_versions)
    assert next(item for item in retained_versions if item.id == infected_version_id).bytes_deleted_at.replace(
        tzinfo=UTC
    ) == detected_at
    assert all(
        item.bytes_deleted_at.replace(tzinfo=UTC) == purge_time
        for item in retained_versions
        if item.id != infected_version_id
    )
    assert all(
        not (settings.private_storage_path / item.storage_key[:2] / item.storage_key).exists()
        for item in retained_versions
    )
    repeated_purge = purge_expired_document_bytes(db, storage, now=purge_time)
    assert repeated_purge.eligible_versions == 0
    assert repeated_purge.purged_versions == 0

    deleted_download = client.get(
        download_url, headers={"Authorization": f"Bearer {member_token}"}
    )
    assert deleted_download.status_code == 404
    repeated_delete = client.request(
        "DELETE",
        f"/api/v1/projects/{project_id}/documents/{document.id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"reason": "Repeated deletion request"},
    )
    assert repeated_delete.status_code == 404



def test_coordinator_can_hold_and_resume_project_schedule(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "LIFECYCLE-001",
            "name": "Lifecycle Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {coordinator_token}"}
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=headers)
    assert activated.status_code == 200, activated.text

    schedule = db.scalar(select(FolderSchedule).where(
        FolderSchedule.project_id == uuid.UUID(project_id)
    ))
    assert schedule is not None
    original_duration = schedule.duration_days
    held = client.post(f"/api/v1/projects/{project_id}/hold", headers=headers)
    assert held.status_code == 200, held.text
    assert held.json()["status"] == "ON_HOLD"
    db.refresh(schedule)
    assert schedule.schedule_state == "PAUSED"
    assert schedule.paused_remaining_days is not None
    remaining = schedule.paused_remaining_days

    resumed = client.post(f"/api/v1/projects/{project_id}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "ACTIVE"

    history = client.get(f"/api/v1/projects/{project_id}/lifecycle-history", headers=headers)
    assert history.status_code == 200, history.text
    assert [(item["from_status"], item["to_status"]) for item in history.json()] == [
        ("DRAFT", "ACTIVE"),
        ("ACTIVE", "ON_HOLD"),
        ("ON_HOLD", "ACTIVE"),
    ]
    assert all(item["actor_user_id"] == str(data["coordinator"].id) for item in history.json())

    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    denied_history = client.get(
        f"/api/v1/projects/{project_id}/lifecycle-history",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert denied_history.status_code == 404
    db.refresh(schedule)
    assert schedule.schedule_state in {"PLANNED", "AVAILABLE", "DELAYED"}
    assert schedule.paused_remaining_days is None
    assert schedule.paused_at is None
    assert schedule.duration_days == original_duration
    assert (schedule.planned_end_date - schedule.planned_start_date).days + 1 == original_duration
    assert (schedule.planned_end_date - datetime.now(UTC).date()).days + 1 == max(remaining, 1)
    latest_end_date = max(
        item.planned_end_date
        for item in db.scalars(
            select(FolderSchedule).where(FolderSchedule.project_id == uuid.UUID(project_id))
        ).all()
    )
    assert resumed.json()["calculated_end_date"] == latest_end_date.isoformat()


def test_project_hold_and_resume_reject_invalid_transitions(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    # A Coordinator without an active project assignment cannot operate on a project.
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "LIFECYCLE-DRAFT",
            "name": "Draft Lifecycle Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    assert client.post(f"/api/v1/projects/{project_id}/hold", headers=headers).status_code == 409
    assert client.post(f"/api/v1/projects/{project_id}/resume", headers=headers).status_code == 409
    missing = str(uuid.uuid4())
    assert client.post(f"/api/v1/projects/{missing}/hold", headers=headers).status_code == 404
    assert client.post(f"/api/v1/projects/{missing}/resume", headers=headers).status_code == 404


def test_admin_can_manage_project_lifecycle(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    data["coordinator"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "project_code": "LIFECYCLE-ADMIN",
            "name": "Admin Lifecycle Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    assert client.post(f"/api/v1/projects/{project_id}/hold", headers=headers).status_code == 409

    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    # Activation is restricted to the assigned Coordinator, not the Admin.
    configure_project_test_schedules(db, uuid.UUID(project_id))
    admin_activation = client.post(f"/api/v1/projects/{project_id}/activate", headers=headers)
    assert admin_activation.status_code == 404, admin_activation.text

    activated = client.post(
        f"/api/v1/projects/{project_id}/activate",
        headers=coordinator_headers,
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "ACTIVE"

    held = client.post(f"/api/v1/projects/{project_id}/hold", headers=headers)
    assert held.status_code == 200, held.text
    assert held.json()["status"] == "ON_HOLD"

    # Simulate a four-day hold and verify every official schedule retains its
    # duration and relative offsets when the project resumes.
    schedules = db.scalars(
        select(FolderSchedule)
        .where(FolderSchedule.project_id == uuid.UUID(project_id))
        .order_by(FolderSchedule.project_folder_id)
    ).all()
    original_dates = {
        item.project_folder_id: (item.planned_start_date, item.planned_end_date)
        for item in schedules
    }
    simulated_resume_date = datetime.now(UTC).date()
    for item in schedules:
        item.paused_at = datetime.combine(
            simulated_resume_date - timedelta(days=4),
            datetime.min.time(),
            tzinfo=UTC,
        )
    db.commit()

    resumed = client.post(f"/api/v1/projects/{project_id}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "ACTIVE"
    for item in schedules:
        db.refresh(item)
        original_start, original_end = original_dates[item.project_folder_id]
        assert item.planned_start_date == original_start + timedelta(days=4)
        assert item.planned_end_date == original_end + timedelta(days=4)
        assert item.paused_at is None
        assert item.paused_remaining_days is None

    history = client.get(f"/api/v1/projects/{project_id}/lifecycle-history", headers=headers)
    assert history.status_code == 200, history.text
    assert [(item["from_status"], item["to_status"]) for item in history.json()] == [
        ("DRAFT", "ACTIVE"),
        ("ACTIVE", "ON_HOLD"),
        ("ON_HOLD", "ACTIVE"),
    ]
    assert [item["actor_user_id"] for item in history.json()] == [
        str(data["coordinator"].id),
        str(data["admin"].id),
        str(data["admin"].id),
    ]



def test_project_cancellation_is_authorized_audited_and_read_only(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import Project, ProjectLifecycleAudit

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member_headers = {"Authorization": f"Bearer {member_token}"}
    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "CANCEL-001",
            "name": "Cancellation Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    # A project member cannot cancel, even with a valid reason.
    denied = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=member_headers,
        json={"reason": "Member is not authorized"},
    )
    assert denied.status_code == 404

    blank = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=coordinator_headers,
        json={"reason": "    "},
    )
    assert blank.status_code == 422
    configure_project_test_schedules(db, uuid.UUID(project_id))
    cancelled = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=coordinator_headers,
        json={"reason": "Project scope withdrawn"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"

    history = client.get(
        f"/api/v1/projects/{project_id}/lifecycle-history", headers=coordinator_headers
    )
    assert history.status_code == 200, history.text
    cancellation = history.json()[-1]
    assert cancellation["from_status"] == "DRAFT"
    assert cancellation["to_status"] == "CANCELLED"
    assert cancellation["actor_user_id"] == str(data["coordinator"].id)
    assert cancellation["reason"] == "Project scope withdrawn"

    project = db.get(Project, uuid.UUID(project_id))
    schedule = db.scalar(select(FolderSchedule).where(FolderSchedule.project_id == project.id))
    original_dates = (schedule.planned_start_date, schedule.planned_end_date, schedule.schedule_state)
    # Cancellation is terminal; lifecycle retries and member writes remain blocked.
    repeated = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=admin_headers,
        json={"reason": "Repeated cancellation"},
    )
    assert repeated.status_code == 409
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 409
    db.refresh(schedule)
    assert (schedule.planned_start_date, schedule.planned_end_date, schedule.schedule_state) == original_dates
    audit_rows = db.scalars(
        select(ProjectLifecycleAudit).where(ProjectLifecycleAudit.project_id == project.id)
    ).all()
    assert len(audit_rows) == 1




def test_project_completion_requires_100_percent_and_coordinator_confirmation(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import Project, ProjectLifecycleAudit

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    def token_for(key: str) -> str:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": data[key].email, "password": "Api-Test-Password-42"},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    coordinator_headers = {"Authorization": f"Bearer {token_for('coordinator')}"}
    member_headers = {"Authorization": f"Bearer {token_for('member')}"}
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {token_for('admin')}"},
        json={
            "project_code": "COMPLETE-001",
            "name": "Completion Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    )
    assert folder is not None
    assignment = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=coordinator_headers,
        json={"project_member_id": member.json()["id"]},
    )
    assert assignment.status_code == 201, assignment.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(
        f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers
    )
    assert activated.status_code == 200, activated.text

    completion_url = f"/api/v1/projects/{project_id}/complete"
    blocked = client.post(completion_url, headers=coordinator_headers)
    assert blocked.status_code == 409
    assert "100%" in blocked.json()["detail"]

    unauthorized = client.post(completion_url, headers=member_headers)
    assert unauthorized.status_code == 404

    progress = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress",
        headers=member_headers,
        json={"percentage": 100, "note": "All official work completed"},
    )
    assert progress.status_code == 200, progress.text
    completed = client.post(completion_url, headers=coordinator_headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "COMPLETED"
    assert completed.json()["progress_percentage"] == 100

    history = client.get(
        f"/api/v1/projects/{project_id}/lifecycle-history",
        headers=coordinator_headers,
    )
    assert history.status_code == 200, history.text
    completion = history.json()[-1]
    assert completion["from_status"] == "ACTIVE"
    assert completion["to_status"] == "COMPLETED"
    assert completion["actor_user_id"] == str(data["coordinator"].id)

    repeated = client.post(completion_url, headers=coordinator_headers)
    assert repeated.status_code == 409
    blocked_progress = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress",
        headers=member_headers,
        json={"percentage": 100, "note": "Attempt after completion"},
    )
    assert blocked_progress.status_code == 409

    project = db.get(Project, uuid.UUID(project_id))
    assert project is not None and project.status == "COMPLETED"
    audits = db.scalars(
        select(ProjectLifecycleAudit).where(ProjectLifecycleAudit.project_id == project.id)
    ).all()
    assert [(item.from_status, item.to_status) for item in audits] == [
        ("DRAFT", "ACTIVE"),
        ("ACTIVE", "COMPLETED"),
    ]




def test_overdue_folder_lock_and_delay_request_history(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import FolderDelayRequest, Project

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    def token_for(key: str) -> str:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": data[key].email, "password": "Api-Test-Password-42"},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    admin_headers = {"Authorization": f"Bearer {token_for('admin')}"}
    coordinator_headers = {"Authorization": f"Bearer {token_for('coordinator')}"}
    member_headers = {"Authorization": f"Bearer {token_for('member')}"}
    member2_headers = {"Authorization": f"Bearer {token_for('member2')}"}
    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "DELAY-001",
            "name": "Delay Workflow Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2026-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert member.status_code == 201, member.text
    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    )
    assert folder is not None
    assignment = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=coordinator_headers,
        json={"project_member_id": member.json()["id"]},
    )
    assert assignment.status_code == 201, assignment.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(
        f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers
    )
    assert activated.status_code == 200, activated.text

    schedule = db.scalar(
        select(FolderSchedule).where(FolderSchedule.project_folder_id == folder.id)
    )
    assert schedule is not None
    today = datetime.now(UTC).date()
    schedule.planned_end_date = today - timedelta(days=1)
    schedule.schedule_state = "DELAYED"
    db.commit()

    progress_url = f"/api/v1/projects/{project_id}/folders/{folder.id}/progress"
    locked_progress = client.patch(
        progress_url,
        headers=member_headers,
        json={"percentage": 25, "note": "Attempt while overdue"},
    )
    assert locked_progress.status_code == 409
    locked_folder_create = client.post(
        f"/api/v1/projects/{project_id}/folders",
        headers=member_headers,
        json={"parent_folder_id": str(folder.id), "name": "Blocked child folder"},
    )
    assert locked_folder_create.status_code == 409

    locked_upload = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/documents",
        headers=member_headers,
        files={"files": ("locked.txt", b"locked content", "text/plain")},
    )
    assert locked_upload.status_code == 409

    member2 = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member2"].id)},
    )
    assert member2.status_code == 201, member2.text
    member2_assignment = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=coordinator_headers,
        json={"project_member_id": member2.json()["id"]},
    )
    assert member2_assignment.status_code == 201, member2_assignment.text
    non_key_request = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/delay-requests",
        headers=member2_headers,
        json={"explanation": "Need more time to complete work"},
    )
    assert non_key_request.status_code == 403

    request_url = f"/api/v1/projects/{project_id}/folders/{folder.id}/delay-requests"
    submitted = client.post(
        request_url,
        headers=member_headers,
        json={"explanation": "External dependency delayed the work"},
    )
    assert submitted.status_code == 201, submitted.text
    request_id = submitted.json()["id"]
    duplicate = client.post(
        request_url,
        headers=member_headers,
        json={"explanation": "Submitting another pending request"},
    )
    assert duplicate.status_code == 409

    history = client.get(request_url, headers=member_headers)
    assert history.status_code == 200, history.text
    assert len(history.json()) == 1
    queue = client.get(
        f"/api/v1/projects/{project_id}/delay-requests",
        headers=coordinator_headers,
    )
    assert queue.status_code == 200, queue.text
    assert queue.json()[0]["id"] == request_id

    revised_start = schedule.planned_start_date
    revised_end = today + timedelta(days=14)
    admin_approval = client.post(
        f"/api/v1/projects/{project_id}/delay-requests/{request_id}/approve",
        headers=admin_headers,
        json={
            "revised_start_date": revised_start.isoformat(),
            "revised_end_date": revised_end.isoformat(),
        },
    )
    assert admin_approval.status_code == 404

    approved = client.post(
        f"/api/v1/projects/{project_id}/delay-requests/{request_id}/approve",
        headers=coordinator_headers,
        json={
            "revised_start_date": revised_start.isoformat(),
            "revised_end_date": revised_end.isoformat(),
            "decision_note": "Extension approved",
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    db.refresh(schedule)
    assert schedule.planned_end_date == revised_end
    unlocked_progress = client.patch(
        progress_url,
        headers=member_headers,
        json={"percentage": 25, "note": "Work resumed after approval"},
    )
    assert unlocked_progress.status_code == 200, unlocked_progress.text

    # A later overdue occurrence may create a fresh immutable submission.
    schedule.planned_end_date = today - timedelta(days=1)
    schedule.progress_percentage = 25
    db.commit()
    second_request = client.post(
        request_url,
        headers=member_headers,
        json={"explanation": "A further delay occurred"},
    )
    assert second_request.status_code == 201, second_request.text
    second_request_id = second_request.json()["id"]
    rejected = client.post(
        f"/api/v1/projects/{project_id}/delay-requests/{second_request_id}/reject",
        headers=coordinator_headers,
        json={"decision_note": "Insufficient supporting detail"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"
    still_locked = client.patch(
        progress_url,
        headers=member_headers,
        json={"percentage": 50, "note": "Still locked after rejection"},
    )
    assert still_locked.status_code == 409

    third_request = client.post(
        request_url,
        headers=member_headers,
        json={"explanation": "Updated explanation with new details"},
    )
    assert third_request.status_code == 201, third_request.text
    assert third_request.json()["id"] != second_request_id
    assert db.query(FolderDelayRequest).filter(
        FolderDelayRequest.project_id == uuid.UUID(project_id)
    ).count() == 3
    project = db.get(Project, uuid.UUID(project_id))
    assert project is not None and project.status == "ACTIVE"



def test_only_exact_key_person_can_update_official_folder_progress(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    def token_for(key: str) -> str:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": data[key].email, "password": "Api-Test-Password-42"},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    admin_headers = {"Authorization": f"Bearer {token_for('admin')}"}
    coordinator_headers = {"Authorization": f"Bearer {token_for('coordinator')}"}
    member_headers = {"Authorization": f"Bearer {token_for('member')}"}
    member2_headers = {"Authorization": f"Bearer {token_for('member2')}"}
    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "PROGRESS-001",
            "name": "Progress Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    member2 = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member2"].id)},
    )
    assert member.status_code == 201 and member2.status_code == 201
    folder = db.scalar(select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id)))
    assert folder is not None
    assignment = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=coordinator_headers,
        json={"project_member_id": member.json()["id"]},
    )
    assert assignment.status_code == 201, assignment.text
    second_assignment = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
        headers=coordinator_headers,
        json={"project_member_id": member2.json()["id"]},
    )
    assert second_assignment.status_code == 201, second_assignment.text
    role = client.post(
        f"/api/v1/projects/{project_id}/role-assignments",
        headers=coordinator_headers,
        json={
            "project_member_id": member.json()["id"],
            "template_work_role_id": str(data["work_role"].id),
        },
    )
    assert role.status_code == 201, role.text
    configure_project_test_schedules(db, uuid.UUID(project_id))
    activated = client.post(f"/api/v1/projects/{project_id}/activate", headers=coordinator_headers)
    assert activated.status_code == 200, activated.text
    project_detail = client.get(f"/api/v1/projects/{project_id}", headers=admin_headers)
    assert project_detail.status_code == 200, project_detail.text
    assert project_detail.json()["progress_percentage"] == 0
    schedule = db.scalar(select(FolderSchedule).where(FolderSchedule.project_folder_id == folder.id))
    assert schedule is not None and schedule.baseline_duration_days == schedule.duration_days == 5

    denied = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress",
        headers=member2_headers,
        json={"percentage": 25, "note": "Not the exact Key Person"},
    )
    assert denied.status_code == 403
    updated = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress",
        headers=member_headers,
        json={"percentage": 40, "note": "Initial work completed"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["percentage"] == 40
    assert updated.json()["note"] == "Initial work completed"
    project_detail = client.get(f"/api/v1/projects/{project_id}", headers=admin_headers)
    assert project_detail.status_code == 200, project_detail.text
    assert project_detail.json()["progress_percentage"] == 40
    history = client.get(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress-history",
        headers=member2_headers,
    )
    assert history.status_code == 200, history.text
    assert len(history.json()) == 1
    assert history.json()[0]["from_percentage"] == 0
    assert history.json()[0]["to_percentage"] == 40
    assert history.json()[0]["actor_user_id"] == str(data["member"].id)
    assert db.query(FolderProgressAudit).filter(
        FolderProgressAudit.project_folder_id == folder.id
    ).count() == 1

    invalid = client.patch(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/progress",
        headers=member_headers,
        json={"percentage": 101, "note": "Out of range"},
    )
    assert invalid.status_code == 422


def test_admin_template_api_creates_reads_and_publishes_valid_version(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/templates",
        headers=headers,
        json={"name": "Bridge Template", "description": "Reusable project structure"},
    )
    assert created.status_code == 201, created.text
    template = created.json()
    assert template["name"] == "Bridge Template"
    assert template["versions"][0]["status"] == "DRAFT"
    version_id = uuid.UUID(template["versions"][0]["id"])

    folder = TemplateFolder(
        template_version_id=version_id,
        name="Planning",
        sort_order=1,
    )
    db.add(folder)
    db.flush()
    db.add(
        TemplateFolderSchedule(
            template_version_id=version_id,
            template_folder_id=folder.id,
            duration_days=5,
        )
    )
    db.commit()

    detail = client.get(
        f"/api/v1/templates/{template['id']}/versions/{version_id}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["folders"][0]["name"] == "Planning"

    published = client.post(
        f"/api/v1/templates/{template['id']}/versions/{version_id}/publish",
        headers=headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "PUBLISHED"

    listed = client.get("/api/v1/templates", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == template["id"] for item in listed.json())


def test_non_admin_cannot_create_or_read_draft_template(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["member"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    denied = client.post(
        "/api/v1/templates",
        headers=headers,
        json={"name": "Forbidden Template"},
    )
    assert denied.status_code == 403



def test_template_draft_structure_can_be_built_and_published(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    created = client.post(
        "/api/v1/templates", headers=headers,
        json={"name": "Editable Template", "description": "Built through the API"},
    )
    assert created.status_code == 201, created.text
    template_id = created.json()["id"]
    version_id = created.json()["versions"][0]["id"]

    first = client.post(
        f"/api/v1/templates/{template_id}/versions/{version_id}/folders",
        headers=headers, json={"name": "Planning", "sort_order": 1},
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    second = client.post(
        f"/api/v1/templates/{template_id}/versions/{version_id}/folders",
        headers=headers,
        json={"name": "Execution", "parent_folder_id": first_id, "sort_order": 2},
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]

    role = client.post(
        f"/api/v1/templates/{template_id}/versions/{version_id}/work-roles",
        headers=headers, json={"name": "Project Engineer"},
    )
    assert role.status_code == 201, role.text
    role_id = role.json()["id"]

    requirement = client.post(
        f"/api/v1/templates/{template_id}/versions/{version_id}/folders/{second_id}/role-requirements",
        headers=headers,
        json={"template_work_role_id": role_id, "is_required": True},
    )
    assert requirement.status_code == 201, requirement.text

    published = client.post(
        f"/api/v1/templates/{template_id}/versions/{version_id}/publish",
        headers=headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "PUBLISHED"

    immutable = client.patch(
        f"/api/v1/templates/{template_id}/versions/{version_id}/folders/{first_id}",
        headers=headers, json={"name": "Changed", "sort_order": 1},
    )
    assert immutable.status_code == 409

    detail = client.get(
        f"/api/v1/templates/{template_id}/versions/{version_id}", headers=headers
    )
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["folders"]) == 2
    assert detail.json()["dependencies"] == []



def test_notification_creation_is_idempotent_and_transactional(api_data) -> None:
    _client, db, data = api_data
    event = {
        "recipient_user_id": data["member"].id,
        "event_type": "PROJECT_ACTIVATED",
        "title": "Project activated",
        "message": "The project is active.",
        "deduplication_key": "reliability:project-activated:member",
    }

    create_notification(db, **event)
    create_notification(
        db,
        **{**event, "title": "Duplicate title", "message": "Duplicate message"},
    )
    db.commit()

    notices = db.scalars(
        select(Notification).where(
            Notification.deduplication_key == event["deduplication_key"]
        )
    ).all()
    assert len(notices) == 1
    assert notices[0].title == "Project activated"
    assert notices[0].message == "The project is active."

    rolled_back_key = "reliability:rolled-back-event"
    create_notification(
        db,
        recipient_user_id=data["member"].id,
        event_type="PROJECT_RESUMED",
        title="Project resumed",
        message="This transaction will be rolled back.",
        deduplication_key=rolled_back_key,
    )
    db.rollback()
    assert db.scalar(
        select(Notification.id).where(
            Notification.deduplication_key == rolled_back_key
        )
    ) is None


def test_notification_centre_is_recipient_scoped_and_tracks_read_state(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "member", "outsider"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    first = Notification(
        recipient_user_id=data["member"].id,
        event_type="PROJECT_ACTIVATED",
        title="Project activated",
        message="Your project is now active.",
        deduplication_key="event-1:PROJECT_ACTIVATED:project:one:member",
    )
    second = Notification(
        recipient_user_id=data["member"].id,
        event_type="FOLDER_OVERDUE",
        title="Folder overdue",
        message="A folder is overdue.",
        deduplication_key="event-2:FOLDER_OVERDUE:folder:two:member",
    )
    private = Notification(
        recipient_user_id=data["outsider"].id,
        event_type="PROJECT_CANCELLED",
        title="Private notification",
        message="This belongs to another user.",
        deduplication_key="event-3:PROJECT_CANCELLED:project:three:outsider",
    )
    db.add_all([first, second, private])
    db.commit()

    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    listing = client.get("/api/v1/notifications", headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 2
    assert all(item["title"] != "Private notification" for item in listing.json()["items"])
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json() == {
        "unread_count": 2
    }

    marked = client.patch(
        f"/api/v1/notifications/{first.id}/read", headers=headers
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["is_read"] is True
    assert marked.json()["read_at"] is not None
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json() == {
        "unread_count": 1
    }

    outsider_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["outsider"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    hidden = client.patch(
        f"/api/v1/notifications/{second.id}/read",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert hidden.status_code == 404

    all_read = client.post("/api/v1/notifications/mark-all-read", headers=headers)
    assert all_read.status_code == 200, all_read.text
    assert all_read.json()["updated_count"] == 1
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json() == {
        "unread_count": 0
    }


def test_notification_retention_purges_only_expired_rows_in_batches(api_data) -> None:
    _client, db, data = api_data
    now = datetime.now(UTC)
    expired = Notification(
        recipient_user_id=data["member"].id,
        event_type="PROJECT_ON_HOLD",
        title="Old notification",
        message="This notification has expired.",
        deduplication_key="retention:expired",
        created_at=now - timedelta(days=366),
    )
    recent = Notification(
        recipient_user_id=data["member"].id,
        event_type="PROJECT_RESUMED",
        title="Recent notification",
        message="This notification must remain.",
        deduplication_key="retention:recent",
        created_at=now - timedelta(days=30),
    )
    db.add_all([expired, recent])
    db.commit()
    expired_id = expired.id
    recent_id = recent.id

    deleted = purge_expired_notifications(db, now=now, batch_size=1)
    db.commit()

    assert deleted == 1
    assert db.get(Notification, expired_id) is None
    assert db.get(Notification, recent_id) is not None


def test_scheduled_notification_jobs_are_idempotent_and_cover_deadlines(api_data) -> None:
    from app.models.project import Project, ProjectCoordinatorAssignment
    from app.services.notification_jobs import run_notification_maintenance

    _client, db, data = api_data
    today = datetime.now(UTC).date()
    project = Project(
        project_code="NOTIFY-JOB-001",
        name="Notification Job Project",
        template_version_id=data["template_version"].id,
        start_date=today - timedelta(days=10),
        calculated_end_date=today - timedelta(days=1),
        status="ACTIVE",
        created_by=data["admin"].id,
    )
    db.add(project)
    db.flush()
    member = ProjectMember(
        project_id=project.id,
        user_id=data["member"].id,
        status="ACTIVE",
    )
    folder = ProjectFolder(
        project_id=project.id,
        template_version_id=project.template_version_id,
        name="Overdue Root",
        folder_source="TEMPLATE",
        template_folder_id=data["template_folder"].id,
        created_by=data["admin"].id,
    )
    db.add_all([
        member,
        folder,
        ProjectCoordinatorAssignment(
            project_id=project.id,
            coordinator_user_id=data["coordinator"].id,
            assigned_by=data["admin"].id,
            is_active=True,
        ),
    ])
    db.flush()
    db.add_all([
        FolderSchedule(
            project_id=project.id,
            project_folder_id=folder.id,
            folder_source="TEMPLATE",
            planned_start_date=today - timedelta(days=10),
            planned_end_date=today - timedelta(days=1),
            duration_days=5,
            progress_percentage=50,
        ),
        FolderAssignment(
            project_id=project.id,
            project_folder_id=folder.id,
            project_member_id=member.id,
            assigned_by=data["coordinator"].id,
            status="ACTIVE",
            is_key_person=True,
        ),
    ])
    db.commit()

    first = run_notification_maintenance(db, now=datetime.now(UTC))
    db.commit()
    second = run_notification_maintenance(db, now=datetime.now(UTC))
    db.commit()

    assert first.folder_overdue_recipients == 2
    assert first.project_end_date_recipients == 1
    assert second.folder_overdue_recipients == 2
    assert second.project_end_date_recipients == 1
    notices = db.scalars(
        select(Notification).where(Notification.project_id == project.id)
    ).all()
    assert {notice.event_type for notice in notices} == {
        "FOLDER_OVERDUE",
        "PROJECT_END_DATE_REACHED",
    }
    assert len(notices) == 3
    project_notice = next(
        notice for notice in notices if notice.event_type == "PROJECT_END_DATE_REACHED"
    )
    assert "Overdue Root (50%, delay: NONE)" in project_notice.message


def test_notification_maintenance_command_returns_success(monkeypatch) -> None:
    from app.commands import run_notification_maintenance as command
    from app.services.notification_jobs import NotificationMaintenanceResult

    monkeypatch.setattr(
        command,
        "run_maintenance",
        lambda **_kwargs: NotificationMaintenanceResult(
            folder_overdue_recipients=2,
            project_end_date_recipients=1,
            purged_notifications=4,
        ),
    )

    assert command.main() == 0


def test_project_reopen_supports_reset_and_preserve_progress(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import FolderProgressAudit, ProjectLifecycleAudit

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "REOPEN-001",
            "name": "Reopen Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = uuid.UUID(created.json()["id"])
    added_member = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert added_member.status_code == 201, added_member.text
    configure_project_test_schedules(db, project_id)
    cancelled = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=coordinator_headers,
        json={"reason": "Project scope paused"},
    )
    assert cancelled.status_code == 200, cancelled.text

    schedule = db.scalar(select(FolderSchedule).where(FolderSchedule.project_id == project_id))
    assert schedule is not None
    folder_id = schedule.project_folder_id
    schedule.progress_percentage = 65
    schedule.progress_note = "Completed initial work"
    db.commit()
    start = schedule.planned_start_date.isoformat()
    end = schedule.planned_end_date.isoformat()

    preserved = client.post(
        f"/api/v1/projects/{project_id}/reopen",
        headers=coordinator_headers,
        json={"reason": "Resume remaining project work", "folders": [{
            "project_folder_id": str(folder_id),
            "planned_start_date": start,
            "planned_end_date": end,
            "progress_action": "PRESERVE",
        }]},
    )
    assert preserved.status_code == 200, preserved.text
    db.refresh(schedule)
    assert schedule.progress_percentage == 65
    assert schedule.progress_note == "Completed initial work"

    recancelled = client.post(
        f"/api/v1/projects/{project_id}/cancel",
        headers=coordinator_headers,
        json={"reason": "Pause project again"},
    )
    assert recancelled.status_code == 200, recancelled.text
    reset = client.post(
        f"/api/v1/projects/{project_id}/reopen",
        headers=coordinator_headers,
        json={"reason": "Restart this folder from zero", "folders": [{
            "project_folder_id": str(folder_id),
            "planned_start_date": start,
            "planned_end_date": end,
            "progress_action": "RESET",
        }]},
    )
    assert reset.status_code == 200, reset.text
    db.refresh(schedule)
    assert schedule.progress_percentage == 0
    assert schedule.progress_note is None
    progress_audit = db.scalar(select(FolderProgressAudit).where(
        FolderProgressAudit.project_folder_id == folder_id,
        FolderProgressAudit.to_percentage == 0,
    ))
    assert progress_audit is not None
    assert "reopening" in progress_audit.note.lower()
    lifecycle = db.scalars(select(ProjectLifecycleAudit).where(
        ProjectLifecycleAudit.project_id == project_id
    )).all()
    assert [(item.from_status, item.to_status) for item in lifecycle][-3:] == [
        ("CANCELLED", "ACTIVE"),
        ("ACTIVE", "CANCELLED"),
        ("CANCELLED", "ACTIVE"),
    ]
    notice = db.scalar(select(Notification).where(
        Notification.project_id == project_id,
        Notification.event_type == "PROJECT_REOPENED",
    ))
    assert notice is not None



def test_membership_leave_and_rejoin_requests_preserve_membership_cycles(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    from app.models.project import Project, ProjectMemberRequest

    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post("/api/v1/auth/login", json={
        "email": data["admin"].email, "password": "Api-Test-Password-42"
    }).json()["access_token"]
    coordinator_token = client.post("/api/v1/auth/login", json={
        "email": data["coordinator"].email, "password": "Api-Test-Password-42"
    }).json()["access_token"]
    member_token = client.post("/api/v1/auth/login", json={
        "email": data["member"].email, "password": "Api-Test-Password-42"
    }).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member_headers = {"Authorization": f"Bearer {member_token}"}
    created = client.post("/api/v1/projects", headers=admin_headers, json={
        "project_code": "MEMREQ-001",
        "name": "Membership Request Project",
        "template_version_id": str(data["template_version"].id),
        "start_date": "2027-01-01",
        "coordinator_user_id": str(data["coordinator"].id),
    })
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    project = db.get(Project, uuid.UUID(project_id))
    assert project is not None
    project.status = "ACTIVE"
    db.commit()
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=coordinator_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert added.status_code == 201, added.text
    original_member_id = added.json()["id"]

    leave = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=member_headers,
        json={"reason": "I need to leave this project"},
    )
    assert leave.status_code == 201, leave.text
    assert leave.json()["status"] == "PENDING"
    leave_notice = db.scalar(select(Notification).where(
        Notification.recipient_user_id == data["coordinator"].id,
        Notification.event_type == "PROJECT_MEMBER_LEAVE_REQUESTED",
    ))
    assert leave_notice is not None
    own_requests = client.get(
        f"/api/v1/projects/{project_id}/members/me/membership-requests",
        headers=member_headers,
    )
    assert own_requests.status_code == 200, own_requests.text
    assert own_requests.json()[0]["id"] == leave.json()["id"]
    duplicate = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=member_headers,
        json={"reason": "Another leave request"},
    )
    assert duplicate.status_code == 409
    pending_list = client.get(
        f"/api/v1/projects/{project_id}/membership-requests?request_status=PENDING",
        headers=coordinator_headers,
    )
    assert pending_list.status_code == 200, pending_list.text
    assert len(pending_list.json()) == 1

    approved_leave = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{leave.json()['id']}/decision",
        headers=coordinator_headers,
        json={"decision": "APPROVE"},
    )
    assert approved_leave.status_code == 200, approved_leave.text
    assert approved_leave.json()["status"] == "APPROVED"
    decision_notice = db.scalar(select(Notification).where(
        Notification.recipient_user_id == data["member"].id,
        Notification.event_type == "PROJECT_MEMBER_LEAVE_APPROVED",
    ))
    assert decision_notice is not None
    old_member = db.get(ProjectMember, uuid.UUID(original_member_id))
    assert old_member is not None and old_member.status == "LEFT"
    assert old_member.left_at is not None

    # Former members retain project discovery and metadata access so they can rejoin.
    member_projects = client.get("/api/v1/projects", headers=member_headers)
    assert member_projects.status_code == 200, member_projects.text
    assert any(item["id"] == project_id for item in member_projects.json())
    project_metadata = client.get(
        f"/api/v1/projects/{project_id}",
        headers=member_headers,
    )
    assert project_metadata.status_code == 200, project_metadata.text
    my_membership = client.get(
        f"/api/v1/projects/{project_id}/members/me",
        headers=member_headers,
    )
    assert my_membership.status_code == 200, my_membership.text
    assert my_membership.json()["status"] == "LEFT"

    rejoin = client.post(
        f"/api/v1/projects/{project_id}/members/me/rejoin-requests",
        headers=member_headers,
        json={"reason": "I would like to rejoin the project"},
    )
    assert rejoin.status_code == 201, rejoin.text
    assert rejoin.json()["request_type"] == "REJOIN"
    approved_rejoin = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{rejoin.json()['id']}/decision",
        headers=coordinator_headers,
        json={"decision": "APPROVE"},
    )
    assert approved_rejoin.status_code == 200, approved_rejoin.text
    assert approved_rejoin.json()["status"] == "APPROVED"
    assert approved_rejoin.json()["project_member_id"] == original_member_id
    cycles = db.scalars(select(ProjectMember).where(
        ProjectMember.project_id == uuid.UUID(project_id),
        ProjectMember.user_id == data["member"].id,
    )).all()
    assert len(cycles) == 2
    old_cycle = next(item for item in cycles if item.id == uuid.UUID(original_member_id))
    new_cycle = next(item for item in cycles if item.id != uuid.UUID(original_member_id))
    assert old_cycle.status == "LEFT"
    assert old_cycle.left_at is not None
    assert new_cycle.status == "ACTIVE"
    assert new_cycle.id != old_cycle.id
    duplicate_rejoin = client.post(
        f"/api/v1/projects/{project_id}/members/me/rejoin-requests",
        headers=member_headers,
        json={"reason": "I want to rejoin once more"},
    )
    assert duplicate_rejoin.status_code == 409
    assert db.scalar(select(ProjectMemberRequest).where(
        ProjectMemberRequest.id == uuid.UUID(rejoin.json()["id"])
    )).reviewed_at is not None


def test_membership_request_rejection_and_withdrawal_do_not_change_membership(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password
    for key in ("admin", "coordinator", "member"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    tokens = {}
    for key in ("admin", "coordinator", "member"):
        tokens[key] = client.post("/api/v1/auth/login", json={
            "email": data[key].email, "password": "Api-Test-Password-42"
        }).json()["access_token"]
    headers = {key: {"Authorization": f"Bearer {value}"} for key, value in tokens.items()}
    created = client.post("/api/v1/projects", headers=headers["admin"], json={
        "project_code": "MEMREQ-002",
        "name": "Membership Decision Project",
        "template_version_id": str(data["template_version"].id),
        "start_date": "2027-01-01",
        "coordinator_user_id": str(data["coordinator"].id),
    })
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=headers["coordinator"],
        json={"user_id": str(data["member"].id)},
    )
    member_id = uuid.UUID(added.json()["id"])
    request = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=headers["member"],
        json={"reason": "Please review my leave request"},
    )
    assert request.status_code == 201, request.text
    rejected = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{request.json()['id']}/decision",
        headers=headers["coordinator"],
        json={"decision": "REJECT", "review_note": "Please complete current work first"},
    )
    assert rejected.status_code == 200, rejected.text
    assert db.get(ProjectMember, member_id).status == "ACTIVE"

    second = client.post(
        f"/api/v1/projects/{project_id}/members/me/leave-requests",
        headers=headers["member"],
        json={"reason": "I am submitting another leave request"},
    )
    assert second.status_code == 201, second.text
    withdrawn = client.post(
        f"/api/v1/projects/{project_id}/membership-requests/{second.json()['id']}/withdraw",
        headers=headers["member"],
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "WITHDRAWN"
    assert db.get(ProjectMember, member_id).status == "ACTIVE"





def test_coordinator_reads_folder_assignment_history_and_members_cannot(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "API-ASSIGN-HISTORY",
            "name": "Folder Assignment History",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-11-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    member_ids = []
    for key in ("member", "member2"):
        response = client.post(
            f"/api/v1/projects/{project_id}/members",
            headers=coordinator_headers,
            json={"user_id": str(data[key].id)},
        )
        assert response.status_code == 201, response.text
        member_ids.append(response.json()["id"])

    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == uuid.UUID(project_id))
    )
    assignments = []
    for member_id in member_ids:
        response = client.post(
            f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments",
            headers=coordinator_headers,
            json={"project_member_id": member_id},
        )
        assert response.status_code == 201, response.text
        assignments.append(response.json())

    assert assignments[0]["is_key_person"] is True
    assert assignments[1]["is_key_person"] is False
    revoked = client.post(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments/{assignments[1]['id']}/revoke",
        headers=coordinator_headers,
        json={},
    )
    assert revoked.status_code == 200, revoked.text

    history = client.get(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments/history",
        headers=coordinator_headers,
    )
    assert history.status_code == 200, history.text
    records = history.json()
    assert len(records) == 2
    assert records[0]["status"] == "REVOKED"
    assert records[0]["project_member_id"] == member_ids[1]
    assert records[0]["member_name"] == data["member2"].full_name
    assert records[0]["assigned_at"]
    assert records[0]["ended_at"]
    assert records[1]["status"] == "ACTIVE"
    assert records[1]["project_member_id"] == member_ids[0]
    assert records[1]["is_key_person"] is True

    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    denied = client.get(
        f"/api/v1/projects/{project_id}/folders/{folder.id}/assignments/history",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert denied.status_code == 404



def test_admin_searches_only_eligible_unassigned_project_members(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}

    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "MEMBER-SEARCH",
            "name": "Member Search Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-01-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=admin_headers,
        json={"user_id": str(data["member"].id)},
    )
    assert added.status_code == 201, added.text
    assert added.json()["full_name"] == "Member"
    assert added.json()["email"] == "api-member@example.test"

    response = client.get(
        f"/api/v1/projects/{project_id}/members/search",
        params={"q": "member"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json() == [{
        "id": str(data["member2"].id),
        "full_name": "Member Two",
        "email": "api-member2@example.test",
    }]

    short_query = client.get(
        f"/api/v1/projects/{project_id}/members/search",
        params={"q": "m"},
        headers=admin_headers,
    )
    assert short_query.status_code == 200
    assert short_query.json() == []

    forbidden = client.get(
        f"/api/v1/projects/{project_id}/members/search",
        params={"q": "member"},
        headers=coordinator_headers,
    )
    assert forbidden.status_code == 200, forbidden.text


def test_project_work_roles_and_assignments_are_visible_with_member_scoping(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    for key in ("admin", "coordinator", "member", "member2"):
        data[key].password_hash = hash_password("Api-Test-Password-42")
    db.commit()

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    created = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "project_code": "ROLE-READ-001",
            "name": "Work Role Read Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-12-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}

    member_records = []
    for key in ("member", "member2"):
        added = client.post(
            f"/api/v1/projects/{project_id}/members",
            headers=coordinator_headers,
            json={"user_id": str(data[key].id)},
        )
        assert added.status_code == 201, added.text
        member_records.append(added.json())
        assigned = client.post(
            f"/api/v1/projects/{project_id}/role-assignments",
            headers=coordinator_headers,
            json={
                "project_member_id": added.json()["id"],
                "template_work_role_id": str(data["work_role"].id),
            },
        )
        assert assigned.status_code == 201, assigned.text

    coordinator_result = client.get(
        f"/api/v1/projects/{project_id}/work-roles",
        headers=coordinator_headers,
    )
    assert coordinator_result.status_code == 200, coordinator_result.text
    coordinator_payload = coordinator_result.json()
    assert [item["name"] for item in coordinator_payload["roles"]] == ["Engineer"]
    assert len(coordinator_payload["assignments"]) == 2

    member_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["member"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    member_result = client.get(
        f"/api/v1/projects/{project_id}/work-roles",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert member_result.status_code == 200, member_result.text
    member_payload = member_result.json()
    assert len(member_payload["roles"]) == 1
    assert len(member_payload["assignments"]) == 1
    assert member_payload["assignments"][0]["project_member_id"] == member_records[0]["id"]


def test_coordinator_can_configure_project_schedule(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    data["coordinator"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    created = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "project_code": "SCHEDULE-API",
            "name": "Schedule API Project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-02-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    coordinator_token = client.post(
        "/api/v1/auth/login",
        json={"email": data["coordinator"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    coordinator_headers = {"Authorization": f"Bearer {coordinator_token}"}
    folders = client.get(
        f"/api/v1/projects/{project_id}/schedule",
        headers=coordinator_headers,
    )
    assert folders.status_code == 200, folders.text
    folder_id = folders.json()["folders"][0]["project_folder_id"]

    saved = client.put(
        f"/api/v1/projects/{project_id}/schedule",
        headers=coordinator_headers,
        json={
            "folders": [
                {
                    "project_folder_id": folder_id,
                    "duration_days": 5,
                    "planned_start_date": "2027-02-01",
                }
            ],
            "dependencies": [],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["calculated_end_date"] == "2027-02-05"
    assert saved.json()["folders"][0]["planned_end_date"] == "2027-02-05"

    admin_read = client.get(
        f"/api/v1/projects/{project_id}/schedule",
        headers=admin_headers,
    )
    assert admin_read.status_code == 404



def test_admin_can_delete_untouched_draft_project(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "project_code": "DELETE-DRAFT",
            "name": "Draft to delete",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": str(data["coordinator"].id),
            "initial_member_user_ids": [str(data["member"].id)],
        },
    )
    assert created.status_code == 201, created.text
    project_id = uuid.UUID(created.json()["id"])
    configure_project_test_schedules(db, project_id)
    folder_ids = db.scalars(
        select(ProjectFolder.id).where(ProjectFolder.project_id == project_id)
    ).all()
    member_ids = db.scalars(
        select(ProjectMember.id).where(ProjectMember.project_id == project_id)
    ).all()
    project_folder = db.scalar(select(ProjectFolder).where(ProjectFolder.project_id == project_id))
    project_member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id))
    assert project_folder is not None and project_member is not None
    db.add_all([
        FolderAssignment(
            project_id=project_id,
            project_folder_id=project_folder.id,
            project_member_id=project_member.id,
            assigned_by=data["coordinator"].id,
            status="ACTIVE",
            is_key_person=True,
        ),
        ProjectRoleAssignment(
            project_id=project_id,
            template_version_id=data["template_version"].id,
            project_member_id=project_member.id,
            template_work_role_id=data["work_role"].id,
            assigned_by=data["coordinator"].id,
            status="ACTIVE",
        ),
    ])
    db.commit()

    deleted = client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert db.get(Project, project_id) is None
    assert db.scalar(select(ProjectFolder.id).where(ProjectFolder.id.in_(folder_ids))) is None
    assert db.scalar(select(ProjectMember.id).where(ProjectMember.id.in_(member_ids))) is None
    assert db.scalar(select(FolderSchedule.id).where(FolderSchedule.project_id == project_id)) is None
    assert db.scalar(select(FolderAssignment.id).where(FolderAssignment.project_id == project_id)) is None
    assert db.scalar(select(ProjectRoleAssignment.id).where(ProjectRoleAssignment.project_id == project_id)) is None


def test_admin_cannot_delete_non_draft_project(api_data) -> None:
    client, db, data = api_data
    from app.core.security import hash_password

    data["admin"].password_hash = hash_password("Api-Test-Password-42")
    db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"email": data["admin"].email, "password": "Api-Test-Password-42"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "project_code": "DELETE-ACTIVE",
            "name": "Active project",
            "template_version_id": str(data["template_version"].id),
            "start_date": "2027-03-01",
            "coordinator_user_id": str(data["coordinator"].id),
        },
    )
    assert created.status_code == 201, created.text
    project_id = uuid.UUID(created.json()["id"])
    project = db.get(Project, project_id)
    assert project is not None
    project.status = "ACTIVE"
    db.commit()

    deleted = client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert deleted.status_code == 409
    assert deleted.json()["detail"] == "Only DRAFT projects can be deleted"
    assert db.get(Project, project_id) is not None
