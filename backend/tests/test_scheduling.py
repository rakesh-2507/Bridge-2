from collections.abc import Generator
from datetime import UTC, date, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.project_scope import (
    require_exact_key_person,
    require_folder_access,
    require_project_coordinator,
    require_project_member,
)
from app.db.base import Base
from app.models.identity import SystemRole, User, UserSystemRole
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
def db() -> Generator[Session, None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def project_data(db: Session) -> dict[str, object]:
    coordinator = User(full_name="Coordinator", email="coord@example.test", password_hash="x")
    member_user = User(full_name="Member", email="member@example.test", password_hash="x")
    outsider = User(full_name="Outsider", email="outsider@example.test", password_hash="x")
    db.add_all([coordinator, member_user, outsider])
    db.flush()
    coordinator_role = SystemRole(code="COORDINATOR", name="Coordinator")
    member_role = SystemRole(code="PROJECT_MEMBER", name="Project Member")
    db.add_all([coordinator_role, member_role])
    db.flush()
    db.add_all([
        UserSystemRole(user_id=coordinator.id, role_id=coordinator_role.id),
        UserSystemRole(user_id=member_user.id, role_id=member_role.id),
        UserSystemRole(user_id=outsider.id, role_id=member_role.id),
    ])

    template = ProjectTemplate(name="Template", created_by=coordinator.id)
    db.add(template)
    db.flush()
    version = TemplateVersion(template_id=template.id, version_number=1, status="PUBLISHED")
    db.add(version)
    db.flush()
    template_folder = TemplateFolder(template_version_id=version.id, name="Official root")
    db.add(template_folder)
    db.flush()

    project = Project(
        project_code="PRJ-001", name="Test Project", template_version_id=version.id,
        start_date=date(2026, 1, 1), status="ACTIVE", created_by=coordinator.id,
    )
    db.add(project)
    db.flush()
    db.add(ProjectCoordinatorAssignment(project_id=project.id, coordinator_user_id=coordinator.id))
    member = ProjectMember(project_id=project.id, user_id=member_user.id, status="ACTIVE")
    outsider_member = ProjectMember(project_id=project.id, user_id=outsider.id, status="ACTIVE")
    db.add_all([member, outsider_member])
    db.flush()

    root = ProjectFolder(
        project_id=project.id, template_version_id=version.id, name="Root",
        folder_source="TEMPLATE", template_folder_id=template_folder.id,
    )
    db.add(root)
    db.flush()
    child = ProjectFolder(
        project_id=project.id, template_version_id=version.id, parent_folder_id=root.id,
        name="Child", folder_source="MEMBER_CREATED",
    )
    sibling = ProjectFolder(
        project_id=project.id, template_version_id=version.id, name="Sibling",
        folder_source="MEMBER_CREATED",
    )
    db.add_all([child, sibling])
    db.flush()
    db.add(FolderAssignment(
        project_id=project.id, project_folder_id=root.id, project_member_id=member.id,
        status="ACTIVE", is_key_person=True,
    ))
    db.commit()
    return {"coordinator": coordinator, "member_user": member_user, "outsider": outsider,
            "project": project, "member": member, "root": root, "child": child, "sibling": sibling}


def test_active_coordinator_and_member_are_project_scoped(db: Session, project_data: dict[str, object]) -> None:
    data = project_data
    project_id = str(data["project"].id)
    assert require_project_coordinator(project_id)(user=data["coordinator"], db=db) is data["coordinator"]
    assert require_project_member(project_id)(user=data["member_user"], db=db) is data["member_user"]
    with pytest.raises(HTTPException) as error:
        require_project_coordinator(project_id)(user=data["member_user"], db=db)
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        require_project_member(project_id)(user=data["coordinator"], db=db)
    assert error.value.status_code == 404


def test_parent_assignment_grants_descendant_browse_only(db: Session, project_data: dict[str, object]) -> None:
    data = project_data
    assert require_folder_access(str(data["child"].id))(user=data["member_user"], db=db).id == data["child"].id
    with pytest.raises(HTTPException) as error:
        require_folder_access(str(data["sibling"].id))(user=data["member_user"], db=db)
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        require_folder_access(str(data["root"].id))(user=data["outsider"], db=db)
    assert error.value.status_code == 404


def test_key_person_authority_is_exact_folder_and_direct(db: Session, project_data: dict[str, object]) -> None:
    data = project_data
    assert require_exact_key_person(str(data["root"].id))(user=data["member_user"], db=db).id == data["root"].id
    with pytest.raises(HTTPException) as error:
        require_exact_key_person(str(data["child"].id))(user=data["member_user"], db=db)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        require_exact_key_person(str(data["root"].id))(user=data["outsider"], db=db)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        require_exact_key_person(str(data["root"].id))(user=data["coordinator"], db=db)
    assert error.value.status_code == 404


def test_removed_membership_loses_project_and_folder_access(db: Session, project_data: dict[str, object]) -> None:
    data = project_data
    data["member"].status = "REMOVED"
    data["member"].left_at = datetime.now(UTC)
    db.commit()
    with pytest.raises(HTTPException) as error:
        require_project_member(str(data["project"].id))(user=data["member_user"], db=db)
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        require_folder_access(str(data["root"].id))(user=data["member_user"], db=db)
    assert error.value.status_code == 404


from datetime import date

import pytest

from app.services.scheduling import calculate_fs_schedule


def test_finish_to_start_schedule_uses_inclusive_calendar_days_and_lag() -> None:
    start = date(2027, 1, 1)
    result = calculate_fs_schedule(
        start,
        {"a": 3, "b": 2, "c": 1},
        [("a", "b", 1), ("a", "c", 0)],
    )
    assert result["a"] == (date(2027, 1, 1), date(2027, 1, 3))
    assert result["b"] == (date(2027, 1, 5), date(2027, 1, 6))
    assert result["c"] == (date(2027, 1, 4), date(2027, 1, 4))


def test_multiple_predecessors_wait_for_latest_finish() -> None:
    result = calculate_fs_schedule(
        date(2027, 2, 1),
        {"a": 2, "b": 5, "c": 2},
        [("a", "c", 0), ("b", "c", 0)],
    )
    assert result["c"] == (date(2027, 2, 6), date(2027, 2, 7))


def test_parent_bounds_child_schedule() -> None:
    result = calculate_fs_schedule(
        date(2027, 3, 1),
        {"parent": 10, "child": 4},
        [],
        {"child": "parent"},
    )
    assert result["child"] == (date(2027, 3, 1), date(2027, 3, 4))


def test_invalid_durations_and_cycles_are_rejected() -> None:
    with pytest.raises(ValueError, match="duration"):
        calculate_fs_schedule(date(2027, 1, 1), {"a": 0}, [])
    with pytest.raises(ValueError, match="cycle"):
        calculate_fs_schedule(
            date(2027, 1, 1),
            {"a": 1, "b": 1},
            [("a", "b", 0), ("b", "a", 0)],
        )


def test_child_must_fit_within_parent_schedule() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        calculate_fs_schedule(
            date(2027, 4, 1),
            {"parent": 2, "child": 3},
            [],
            {"child": "parent"},
        )
