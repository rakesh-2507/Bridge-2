"""Template and project execution models for release-one project scope."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProjectTemplate(Base):
    __tablename__ = "project_templates"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class TemplateVersion(Base):
    __tablename__ = "template_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_templates.id", ondelete="RESTRICT"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False)
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("template_id", "version_number", name="uq_template_version_number"),
        UniqueConstraint("id", "template_id", name="uq_template_version_id_template"),
        CheckConstraint("version_number > 0", name="ck_template_version_number_positive"),
        CheckConstraint("status IN ('DRAFT','PUBLISHED','ARCHIVED')", name="ck_template_version_status"),
    )


class TemplateFolder(Base):
    __tablename__ = "template_folders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False)
    parent_folder_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("template_version_id", "id", name="uq_template_folder_version_id"),
        ForeignKeyConstraint(["template_version_id", "parent_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_folder_parent_same_version"),
        CheckConstraint("parent_folder_id IS NULL OR parent_folder_id <> id", name="ck_template_folder_not_own_parent"),
        Index("ix_template_folders_parent", "template_version_id", "parent_folder_id"),
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    template_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    calculated_end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("id", "template_version_id", name="uq_project_id_template_version"),
        CheckConstraint("status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_status"),
        Index("ix_projects_status_end_date", "status", "calculated_end_date"),
        Index("ix_projects_template_version", "template_version_id"),
    )


class ProjectCoordinatorAssignment(Base):
    __tablename__ = "project_coordinator_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    coordinator_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        CheckConstraint("(is_active AND ended_at IS NULL) OR (NOT is_active AND ended_at IS NOT NULL)", name="ck_coordinator_end_date"),
        Index("uq_project_active_coordinator", "project_id", unique=True, postgresql_where=text("is_active"), sqlite_where=text("is_active")),
        Index("ix_coordinator_user_active", "coordinator_user_id", "is_active"),
    )


class ProjectMember(Base):
    __tablename__ = "project_members"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removal_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("project_id", "id", name="uq_project_member_project_id"),
        CheckConstraint("status IN ('ACTIVE','REMOVED','LEFT')", name="ck_project_member_status"),
        CheckConstraint("(status='ACTIVE' AND left_at IS NULL) OR (status IN ('REMOVED','LEFT') AND left_at IS NOT NULL)", name="ck_project_member_dates"),
        Index("uq_active_project_member", "project_id", "user_id", unique=True, postgresql_where=text("status = 'ACTIVE'"), sqlite_where=text("status = 'ACTIVE'")),
        Index("ix_project_members_user_status", "user_id", "status"),
    )


class ProjectMemberRequest(Base):
    __tablename__ = "project_member_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    project_member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_members.id", ondelete="RESTRICT"), nullable=False)
    request_type: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("request_type IN ('LEAVE','REJOIN')", name="ck_project_member_request_type"),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','WITHDRAWN')", name="ck_project_member_request_status"),
        CheckConstraint(
            "(status='PENDING' AND reviewed_at IS NULL AND withdrawn_at IS NULL) OR "
            "(status IN ('APPROVED','REJECTED') AND reviewed_at IS NOT NULL AND withdrawn_at IS NULL) OR "
            "(status='WITHDRAWN' AND reviewed_at IS NULL AND withdrawn_at IS NOT NULL)",
            name="ck_project_member_request_timestamps",
        ),
        Index(
            "uq_project_member_request_pending",
            "project_member_id",
            unique=True,
            postgresql_where=text("status='PENDING'"),
            sqlite_where=text("status='PENDING'"),
        ),
        Index("ix_project_member_requests_project_status", "project_id", "status", "created_at"),
    )


class ProjectFolder(Base):
    __tablename__ = "project_folders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    parent_folder_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    folder_source: Mapped[str] = mapped_column(String(20), nullable=False)
    template_folder_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(["project_id", "template_version_id"], ["projects.id", "projects.template_version_id"], ondelete="RESTRICT", name="fk_project_folder_project_template"),
        UniqueConstraint("project_id", "id", name="uq_project_folder_project_id"),
        UniqueConstraint("project_id", "id", "folder_source", name="uq_project_folder_project_id_source"),
        ForeignKeyConstraint(["project_id", "parent_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_project_folder_parent_same_project"),
        ForeignKeyConstraint(["template_version_id", "template_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_project_folder_template_origin"),
        CheckConstraint("folder_source IN ('TEMPLATE','MEMBER_CREATED')", name="ck_project_folder_source"),
        CheckConstraint("(folder_source='TEMPLATE' AND template_folder_id IS NOT NULL) OR (folder_source='MEMBER_CREATED' AND template_folder_id IS NULL)", name="ck_project_folder_origin"),
        CheckConstraint("parent_folder_id IS NULL OR parent_folder_id <> id", name="ck_project_folder_not_own_parent"),
        Index("uq_project_template_folder_origin", "project_id", "template_folder_id", unique=True, postgresql_where=text("folder_source='TEMPLATE'"), sqlite_where=text("folder_source='TEMPLATE'")),
        Index("ix_project_folders_parent", "project_id", "parent_folder_id"),
    )


class FolderAssignment(Base):
    __tablename__ = "folder_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_member_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    is_key_person: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(["project_id", "project_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_folder_assignment_folder"),
        ForeignKeyConstraint(["project_id", "project_member_id"], ["project_members.project_id", "project_members.id"], ondelete="RESTRICT", name="fk_folder_assignment_member"),
        CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_folder_assignment_status"),
        CheckConstraint("NOT is_key_person OR status='ACTIVE'", name="ck_folder_assignment_key_person"),
        CheckConstraint("(status='ACTIVE' AND ended_at IS NULL) OR (status='REVOKED' AND ended_at IS NOT NULL)", name="ck_folder_assignment_dates"),
        Index("uq_active_folder_member", "project_folder_id", "project_member_id", unique=True, postgresql_where=text("status='ACTIVE'"), sqlite_where=text("status='ACTIVE'")),
        Index("uq_active_folder_key_person", "project_folder_id", unique=True, postgresql_where=text("is_key_person=TRUE AND status='ACTIVE'"), sqlite_where=text("is_key_person=1 AND status='ACTIVE'")),
        Index("ix_folder_assignments_member_status", "project_member_id", "status"),
        Index("ix_folder_assignments_folder_status", "project_folder_id", "status"),
    )



class TemplateWorkRole(Base):
    __tablename__ = "template_work_roles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("template_version_id", "name", name="uq_template_work_role_version_name"),
        UniqueConstraint("template_version_id", "id", name="uq_template_work_role_version_id"),
    )


class TemplateFolderRoleRequirement(Base):
    __tablename__ = "template_folder_role_requirements"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_work_role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_version_id", "template_folder_id"],
            ["template_folders.template_version_id", "template_folders.id"],
            ondelete="RESTRICT",
            name="fk_template_role_requirement_folder",
        ),
        ForeignKeyConstraint(
            ["template_version_id", "template_work_role_id"],
            ["template_work_roles.template_version_id", "template_work_roles.id"],
            ondelete="RESTRICT",
            name="fk_template_role_requirement_role",
        ),
        UniqueConstraint("template_folder_id", "template_work_role_id", name="uq_template_folder_role_requirement"),
    )


class TemplateFolderSchedule(Base):
    __tablename__ = "template_folder_schedules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_version_id", "template_folder_id"],
            ["template_folders.template_version_id", "template_folders.id"],
            ondelete="RESTRICT",
            name="fk_template_folder_schedule_folder",
        ),
        UniqueConstraint("template_folder_id", name="uq_template_folder_schedule_folder"),
        CheckConstraint("duration_days > 0", name="ck_template_folder_schedule_duration"),
    )


class TemplateFolderDependency(Base):
    __tablename__ = "template_folder_dependencies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    predecessor_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    successor_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dependency_type: Mapped[str] = mapped_column(String(2), default="FS", nullable=False)
    lag_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_version_id", "predecessor_folder_id"],
            ["template_folders.template_version_id", "template_folders.id"],
            ondelete="RESTRICT",
            name="fk_template_dependency_predecessor",
        ),
        ForeignKeyConstraint(
            ["template_version_id", "successor_folder_id"],
            ["template_folders.template_version_id", "template_folders.id"],
            ondelete="RESTRICT",
            name="fk_template_dependency_successor",
        ),
        UniqueConstraint(
            "template_version_id", "predecessor_folder_id", "successor_folder_id",
            name="uq_template_folder_dependency",
        ),
        CheckConstraint("predecessor_folder_id <> successor_folder_id", name="ck_template_dependency_not_self"),
        CheckConstraint("dependency_type = 'FS'", name="ck_template_dependency_type_fs"),
        CheckConstraint("lag_days >= 0", name="ck_template_dependency_lag"),
        Index("ix_template_dependencies_successor", "template_version_id", "successor_folder_id"),
    )


class ProjectRoleAssignment(Base):
    __tablename__ = "project_role_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_member_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    template_work_role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "template_version_id"],
            ["projects.id", "projects.template_version_id"],
            ondelete="RESTRICT",
            name="fk_project_role_assignment_project_template",
        ),
        ForeignKeyConstraint(
            ["project_id", "project_member_id"],
            ["project_members.project_id", "project_members.id"],
            ondelete="RESTRICT",
            name="fk_project_role_assignment_member",
        ),
        ForeignKeyConstraint(
            ["template_version_id", "template_work_role_id"],
            ["template_work_roles.template_version_id", "template_work_roles.id"],
            ondelete="RESTRICT",
            name="fk_project_role_assignment_template_role",
        ),
        CheckConstraint("status IN ('ACTIVE','ENDED')", name="ck_project_role_assignment_status"),
        CheckConstraint(
            "(status='ACTIVE' AND ended_at IS NULL) OR (status='ENDED' AND ended_at IS NOT NULL)",
            name="ck_project_role_assignment_dates",
        ),
        Index(
            "uq_active_project_member_work_role",
            "project_member_id", "template_work_role_id",
            unique=True,
            postgresql_where=text("status='ACTIVE'"),
            sqlite_where=text("status='ACTIVE'"),
        ),
        Index("ix_project_role_assignments_project_role", "project_id", "template_work_role_id", "status"),
    )


class FolderSchedule(Base):
    __tablename__ = "folder_schedules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    folder_source: Mapped[str] = mapped_column(String(20), default="TEMPLATE", nullable=False)
    planned_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_duration_days: Mapped[int | None] = mapped_column(Integer)
    progress_percentage: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    progress_note: Mapped[str | None] = mapped_column(Text)
    progress_updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    progress_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    schedule_state: Mapped[str] = mapped_column(String(20), default="PLANNED", nullable=False)
    paused_remaining_days: Mapped[int | None] = mapped_column(Integer)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "project_folder_id", "folder_source"],
            ["project_folders.project_id", "project_folders.id", "project_folders.folder_source"],
            ondelete="RESTRICT",
            name="fk_folder_schedule_official_folder",
        ),
        UniqueConstraint("project_folder_id", name="uq_folder_schedule_folder"),
        CheckConstraint("folder_source = 'TEMPLATE'", name="ck_folder_schedule_official_only"),
        CheckConstraint("planned_end_date >= planned_start_date", name="ck_folder_schedule_date_order"),
        CheckConstraint("duration_days > 0", name="ck_folder_schedule_duration"),
        CheckConstraint("progress_percentage BETWEEN 0 AND 100", name="ck_folder_schedule_progress_percentage"),
        CheckConstraint(
            "baseline_duration_days IS NULL OR baseline_duration_days > 0",
            name="ck_folder_schedule_baseline_duration",
        ),
        CheckConstraint(
            "schedule_state IN ('PLANNED','AVAILABLE','DELAYED','PAUSED')",
            name="ck_folder_schedule_state",
        ),
        CheckConstraint(
            "paused_remaining_days IS NULL OR paused_remaining_days >= 0",
            name="ck_folder_schedule_paused_remaining",
        ),
        Index("ix_folder_schedules_planned_end_state", "planned_end_date", "schedule_state"),
    )


class FolderProgressAudit(Base):
    __tablename__ = "folder_progress_audits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    from_percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    to_percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "project_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_folder_progress_audit_folder",
        ),
        CheckConstraint("from_percentage BETWEEN 0 AND 100", name="ck_folder_progress_audit_from"),
        CheckConstraint("to_percentage BETWEEN 0 AND 100", name="ck_folder_progress_audit_to"),
        Index("ix_folder_progress_audits_folder_time", "project_folder_id", "occurred_at"),
    )


class FolderDelayRequest(Base):
    __tablename__ = "folder_delay_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    submitted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revised_start_date: Mapped[date | None] = mapped_column(Date)
    revised_end_date: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "project_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_folder_delay_request_folder",
        ),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED')", name="ck_folder_delay_request_status"),
        CheckConstraint("length(trim(explanation)) > 0", name="ck_folder_delay_request_explanation"),
        CheckConstraint(
            "(status = 'PENDING' AND decided_by IS NULL AND decided_at IS NULL "
            "AND revised_start_date IS NULL AND revised_end_date IS NULL) OR "
            "(status = 'APPROVED' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND revised_start_date IS NOT NULL AND revised_end_date IS NOT NULL) OR "
            "(status = 'REJECTED' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND revised_start_date IS NULL AND revised_end_date IS NULL "
            "AND decision_note IS NOT NULL AND length(trim(decision_note)) > 0)",
            name="ck_folder_delay_request_decision",
        ),
        CheckConstraint(
            "(revised_start_date IS NULL AND revised_end_date IS NULL) OR "
            "(revised_start_date IS NOT NULL AND revised_end_date IS NOT NULL AND revised_end_date >= revised_start_date)",
            name="ck_folder_delay_request_revised_dates",
        ),
        Index(
            "uq_folder_delay_request_pending",
            "project_folder_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
            sqlite_where=text("status = 'PENDING'"),
        ),
        Index("ix_folder_delay_requests_folder_time", "project_folder_id", "submitted_at"),
    )


class ScheduleDependency(Base):
    __tablename__ = "schedule_dependencies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    predecessor_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    successor_folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dependency_type: Mapped[str] = mapped_column(String(2), default="FS", nullable=False)
    lag_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "predecessor_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_schedule_dependency_predecessor",
        ),
        ForeignKeyConstraint(
            ["project_id", "successor_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_schedule_dependency_successor",
        ),
        UniqueConstraint(
            "project_id", "predecessor_folder_id", "successor_folder_id",
            name="uq_project_schedule_dependency",
        ),
        CheckConstraint("predecessor_folder_id <> successor_folder_id", name="ck_schedule_dependency_not_self"),
        CheckConstraint("dependency_type = 'FS'", name="ck_schedule_dependency_type_fs"),
        CheckConstraint("lag_days >= 0", name="ck_schedule_dependency_lag"),
        Index("ix_schedule_dependencies_successor", "project_id", "successor_folder_id"),
    )



class ProjectLifecycleAudit(Base):
    __tablename__ = "project_lifecycle_audits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    from_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("from_status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_lifecycle_from_status"),
        CheckConstraint("to_status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_lifecycle_to_status"),
        CheckConstraint("from_status <> to_status", name="ck_project_lifecycle_status_change"),
        Index("ix_project_lifecycle_audits_project_time", "project_id", "occurred_at"),
    )
