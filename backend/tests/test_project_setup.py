"""Tests for project template instantiation and activation."""

from collections.abc import Generator
from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.document import Document, DocumentVersion
from app.models.identity import SystemRole, User, UserSystemRole
from app.models.project import (
    FolderAssignment,
    FolderSchedule,
    Project,
    ProjectCoordinatorAssignment,
    ProjectFolder,
    ProjectMember,
    ProjectRoleAssignment,
    ProjectTemplate,
    ScheduleDependency,
    TemplateFolder,
    TemplateFolderDependency,
    TemplateFolderRoleRequirement,
    TemplateFolderSchedule,
    TemplateVersion,
    TemplateWorkRole,
)
from app.services.project_setup import (
    ProjectSetupError,
    activate_project,
    instantiate_project_template,
    synchronize_role_folder_assignments,
    validate_project_activation,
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
def setup_data(db: Session) -> dict[str, object]:
    admin = User(full_name="Admin", email="admin-setup@example.test", password_hash="x")
    coordinator = User(full_name="Coordinator", email="coord-setup@example.test", password_hash="x")
    member_user = User(full_name="Member", email="member-setup@example.test", password_hash="x")
    db.add_all([admin, coordinator, member_user])
    db.flush()
    coordinator_role = SystemRole(code="COORDINATOR", name="Coordinator")
    member_role = SystemRole(code="PROJECT_MEMBER", name="Project Member")
    db.add_all([coordinator_role, member_role])
    db.flush()
    db.add_all([
        UserSystemRole(user_id=coordinator.id, role_id=coordinator_role.id),
        UserSystemRole(user_id=member_user.id, role_id=member_role.id),
    ])
    template = ProjectTemplate(name="Build", created_by=admin.id)
    db.add(template)
    db.flush()
    version = TemplateVersion(template_id=template.id, version_number=1, status="PUBLISHED")
    db.add(version)
    db.flush()
    root = TemplateFolder(template_version_id=version.id, name="Root", sort_order=1)
    child = TemplateFolder(template_version_id=version.id, name="Child", sort_order=2)
    sibling = TemplateFolder(template_version_id=version.id, name="Sibling", sort_order=3)
    db.add_all([root, child, sibling])
    db.flush()
    child.parent_folder_id = root.id
    role = TemplateWorkRole(template_version_id=version.id, name="Engineer")
    db.add(role)
    db.flush()
    db.add_all([
        TemplateFolderRoleRequirement(
            template_version_id=version.id,
            template_folder_id=root.id,
            template_work_role_id=role.id,
            is_required=True,
        ),
        TemplateFolderSchedule(
            template_version_id=version.id, template_folder_id=root.id, duration_days=20
        ),
        TemplateFolderSchedule(
            template_version_id=version.id, template_folder_id=child.id, duration_days=4
        ),
        TemplateFolderSchedule(
            template_version_id=version.id, template_folder_id=sibling.id, duration_days=2
        ),
        TemplateFolderDependency(
            template_version_id=version.id,
            predecessor_folder_id=child.id,
            successor_folder_id=sibling.id,
            lag_days=0,
        ),
    ])
    project = Project(
        project_code="SETUP-001",
        name="Setup Test",
        template_version_id=version.id,
        start_date=date(2027, 1, 1),
        status="DRAFT",
        created_by=admin.id,
    )
    db.add(project)
    db.flush()
    db.add(ProjectCoordinatorAssignment(
        project_id=project.id, coordinator_user_id=coordinator.id
    ))
    member = ProjectMember(project_id=project.id, user_id=member_user.id, status="ACTIVE")
    db.add(member)
    db.flush()
    db.add(ProjectRoleAssignment(
        project_id=project.id,
        template_version_id=version.id,
        project_member_id=member.id,
        template_work_role_id=role.id,
        status="ACTIVE",
    ))
    db.commit()
    return {
        "admin": admin, "coordinator": coordinator, "member_user": member_user,
        "member": member, "project": project, "version": version,
        "root_template": root, "child_template": child, "sibling_template": sibling, "role": role,
    }


def test_template_instantiation_copies_hierarchy_schedules_and_dependencies(
    db: Session, setup_data: dict[str, object]
) -> None:
    project = instantiate_project_template(db, setup_data["project"].id)
    folders = db.scalars(select(ProjectFolder).where(ProjectFolder.project_id == project.id)).all()
    assert len(folders) == 3
    by_template = {item.template_folder_id: item for item in folders}
    root = by_template[setup_data["root_template"].id]
    child = by_template[setup_data["child_template"].id]
    sibling = by_template[setup_data["sibling_template"].id]
    assert child.parent_folder_id == root.id
    schedules = {
        item.project_folder_id: item
        for item in db.scalars(select(FolderSchedule).where(FolderSchedule.project_id == project.id))
    }
    assert schedules[root.id].planned_start_date == date(2027, 1, 1)
    assert schedules[root.id].planned_end_date == date(2027, 1, 20)
    assert schedules[child.id].planned_start_date == date(2027, 1, 1)
    assert schedules[child.id].planned_end_date == date(2027, 1, 4)
    assert schedules[sibling.id].planned_start_date == date(2027, 1, 5)
    assert schedules[sibling.id].planned_end_date == date(2027, 1, 6)
    dependencies = db.scalars(
        select(ScheduleDependency).where(ScheduleDependency.project_id == project.id)
    ).all()
    assert len(dependencies) == 1
    assert project.calculated_end_date == date(2027, 1, 20)


def test_instantiation_rejects_missing_template_schedule(
    db: Session, setup_data: dict[str, object]
) -> None:
    db.query(TemplateFolderSchedule).filter_by(
        template_folder_id=setup_data["child_template"].id
    ).delete()
    db.flush()
    with pytest.raises(ProjectSetupError, match="Every template folder"):
        instantiate_project_template(db, setup_data["project"].id)


def test_role_mapping_creates_direct_assignment_and_auto_selects_key_person(
    db: Session, setup_data: dict[str, object]
) -> None:
    project = setup_data["project"]
    instantiate_project_template(db, project.id)
    created = synchronize_role_folder_assignments(db, project.id, setup_data["admin"].id)
    assert created == 1
    root = db.scalar(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.template_folder_id == setup_data["root_template"].id,
        )
    )
    assignment = db.scalar(
        select(FolderAssignment).where(FolderAssignment.project_folder_id == root.id)
    )
    assert assignment is not None and assignment.is_key_person


def test_activation_requires_assignments_for_every_official_folder(
    db: Session, setup_data: dict[str, object]
) -> None:
    project = setup_data["project"]
    instantiate_project_template(db, project.id)
    blockers = validate_project_activation(db, project.id)
    assert any("Child" in issue and "assignee" in issue for issue in blockers)
    assert any("Sibling" in issue and "assignee" in issue for issue in blockers)
    with pytest.raises(ProjectSetupError, match="cannot be activated"):
        activate_project(db, project.id)
    assert project.status == "DRAFT"


def test_activation_succeeds_after_every_folder_has_direct_assignee_and_key_person(
    db: Session, setup_data: dict[str, object]
) -> None:
    project = setup_data["project"]
    instantiate_project_template(db, project.id)
    synchronize_role_folder_assignments(db, project.id)
    child = db.scalar(
        select(ProjectFolder).where(
            ProjectFolder.project_id == project.id,
            ProjectFolder.template_folder_id == setup_data["child_template"].id,
        )
    )
    db.add_all([
        FolderAssignment(
            project_id=project.id,
            project_folder_id=child.id,
            project_member_id=setup_data["member"].id,
            status="ACTIVE",
            is_key_person=True,
        ),
        FolderAssignment(
            project_id=project.id,
            project_folder_id=db.scalar(
                select(ProjectFolder).where(
                    ProjectFolder.project_id == project.id,
                    ProjectFolder.template_folder_id == setup_data["sibling_template"].id,
                )
            ).id,
            project_member_id=setup_data["member"].id,
            status="ACTIVE",
            is_key_person=True,
        ),
    ])
    db.flush()
    activated = activate_project(db, project.id)
    assert activated.status == "ACTIVE"



def test_document_versions_preserve_uploader_and_promote_only_clean_current_version(
    db: Session, setup_data: dict[str, object]
) -> None:
    project = instantiate_project_template(db, setup_data["project"].id)
    folder = db.scalar(
        select(ProjectFolder).where(ProjectFolder.project_id == project.id)
    )
    original_uploader = setup_data["member_user"]
    later_uploader = setup_data["admin"]
    document = Document(
        project_id=project.id,
        folder_id=folder.id,
        original_uploader_id=original_uploader.id,
        display_name="Design brief",
        original_filename="design.pdf",
    )
    db.add(document)
    db.flush()

    first = DocumentVersion(
        document_id=document.id,
        version_number=1,
        uploaded_by=original_uploader.id,
        original_filename="design.pdf",
        storage_key="opaque-version-one",
        detected_mime_type="application/pdf",
        size_bytes=128,
        sha256="a" * 64,
        scan_status="CLEAN",
        is_current=True,
    )
    second = DocumentVersion(
        document_id=document.id,
        version_number=2,
        uploaded_by=later_uploader.id,
        original_filename="design-revised.pdf",
        storage_key="opaque-version-two",
        detected_mime_type="application/pdf",
        size_bytes=256,
        sha256="b" * 64,
        scan_status="PENDING_SCAN",
        is_current=False,
    )
    db.add_all([first, second])
    db.flush()

    assert document.original_uploader_id == original_uploader.id
    assert first.uploaded_by == original_uploader.id
    assert second.uploaded_by == later_uploader.id
    assert first.is_current is True
    assert second.is_current is False

    # Release the partial unique current-version index before promotion.
    first.is_current = False
    db.flush()
    second.scan_status = "CLEAN"
    second.is_current = True
    db.flush()
    assert first.is_current is False
    assert second.is_current is True
