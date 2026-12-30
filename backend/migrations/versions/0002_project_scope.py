"""Add template, project, membership, folder and assignment foundation."""

from alembic import op
import sqlalchemy as sa

revision = "0002_project_scope"
down_revision = "0001_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_templates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_table(
        "template_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("project_templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), server_default="DRAFT", nullable=False),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("template_id", "version_number", name="uq_template_version_number"),
        sa.UniqueConstraint("id", "template_id", name="uq_template_version_id_template"),
        sa.CheckConstraint("version_number > 0", name="ck_template_version_number_positive"),
        sa.CheckConstraint("status IN ('DRAFT','PUBLISHED','ARCHIVED')", name="ck_template_version_status"),
    )
    op.create_table(
        "template_folders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_version_id", sa.Uuid(), sa.ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parent_folder_id", sa.Uuid()),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("template_version_id", "id", name="uq_template_folder_version_id"),
        sa.ForeignKeyConstraint(["template_version_id", "parent_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_folder_parent_same_version"),
        sa.CheckConstraint("parent_folder_id IS NULL OR parent_folder_id <> id", name="ck_template_folder_not_own_parent"),
    )
    op.create_index("ix_template_folders_parent", "template_folders", ["template_version_id", "parent_folder_id"])

    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_code", sa.String(50), nullable=False, unique=True),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("template_version_id", sa.Uuid(), sa.ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("calculated_end_date", sa.Date()),
        sa.Column("status", sa.String(20), server_default="DRAFT", nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("id", "template_version_id", name="uq_project_id_template_version"),
        sa.CheckConstraint("status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_status"),
    )
    op.create_index("ix_projects_status_end_date", "projects", ["status", "calculated_end_date"])
    op.create_index("ix_projects_template_version", "projects", ["template_version_id"])

    op.create_table(
        "project_coordinator_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("coordinator_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("(is_active AND ended_at IS NULL) OR (NOT is_active AND ended_at IS NOT NULL)", name="ck_coordinator_end_date"),
    )
    op.create_index("uq_project_active_coordinator", "project_coordinator_assignments", ["project_id"], unique=True, postgresql_where=sa.text("is_active"))
    op.create_index("ix_coordinator_user_active", "project_coordinator_assignments", ["coordinator_user_id", "is_active"])

    op.create_table(
        "project_members",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("project_id", "id", name="uq_project_member_project_id"),
        sa.CheckConstraint("status IN ('ACTIVE','REMOVED','LEFT')", name="ck_project_member_status"),
        sa.CheckConstraint("(status='ACTIVE' AND left_at IS NULL) OR (status IN ('REMOVED','LEFT') AND left_at IS NOT NULL)", name="ck_project_member_dates"),
    )
    op.create_index("uq_active_project_member", "project_members", ["project_id", "user_id"], unique=True, postgresql_where=sa.text("status='ACTIVE'"))
    op.create_index("ix_project_members_user_status", "project_members", ["user_id", "status"])

    op.create_table(
        "project_folders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("template_version_id", sa.Uuid(), nullable=False),
        sa.Column("parent_folder_id", sa.Uuid()),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("folder_source", sa.String(20), nullable=False),
        sa.Column("template_folder_id", sa.Uuid()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["project_id", "template_version_id"], ["projects.id", "projects.template_version_id"], ondelete="RESTRICT", name="fk_project_folder_project_template"),
        sa.UniqueConstraint("project_id", "id", name="uq_project_folder_project_id"),
        sa.UniqueConstraint("project_id", "id", "folder_source", name="uq_project_folder_project_id_source"),
        sa.ForeignKeyConstraint(["project_id", "parent_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_project_folder_parent_same_project"),
        sa.ForeignKeyConstraint(["template_version_id", "template_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_project_folder_template_origin"),
        sa.CheckConstraint("folder_source IN ('TEMPLATE','MEMBER_CREATED')", name="ck_project_folder_source"),
        sa.CheckConstraint("(folder_source='TEMPLATE' AND template_folder_id IS NOT NULL) OR (folder_source='MEMBER_CREATED' AND template_folder_id IS NULL)", name="ck_project_folder_origin"),
        sa.CheckConstraint("parent_folder_id IS NULL OR parent_folder_id <> id", name="ck_project_folder_not_own_parent"),
    )
    op.create_index("uq_project_template_folder_origin", "project_folders", ["project_id", "template_folder_id"], unique=True, postgresql_where=sa.text("folder_source='TEMPLATE'"))
    op.create_index("ix_project_folders_parent", "project_folders", ["project_id", "parent_folder_id"])

    op.create_table(
        "folder_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("project_folder_id", sa.Uuid(), nullable=False),
        sa.Column("project_member_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("is_key_person", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "project_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_folder_assignment_folder"),
        sa.ForeignKeyConstraint(["project_id", "project_member_id"], ["project_members.project_id", "project_members.id"], ondelete="RESTRICT", name="fk_folder_assignment_member"),
        sa.CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_folder_assignment_status"),
        sa.CheckConstraint("NOT is_key_person OR status='ACTIVE'", name="ck_folder_assignment_key_person"),
        sa.CheckConstraint("(status='ACTIVE' AND ended_at IS NULL) OR (status='REVOKED' AND ended_at IS NOT NULL)", name="ck_folder_assignment_dates"),
    )
    op.create_index("uq_active_folder_member", "folder_assignments", ["project_folder_id", "project_member_id"], unique=True, postgresql_where=sa.text("status='ACTIVE'"))
    op.create_index("uq_active_folder_key_person", "folder_assignments", ["project_folder_id"], unique=True, postgresql_where=sa.text("is_key_person=TRUE AND status='ACTIVE'"))
    op.create_index("ix_folder_assignments_member_status", "folder_assignments", ["project_member_id", "status"])
    op.create_index("ix_folder_assignments_folder_status", "folder_assignments", ["project_folder_id", "status"])


def downgrade() -> None:
    op.drop_table("folder_assignments")
    op.drop_index("ix_project_folders_parent", table_name="project_folders")
    op.drop_index("uq_project_template_folder_origin", table_name="project_folders")
    op.drop_table("project_folders")
    op.drop_index("ix_project_members_user_status", table_name="project_members")
    op.drop_index("uq_active_project_member", table_name="project_members")
    op.drop_table("project_members")
    op.drop_index("ix_coordinator_user_active", table_name="project_coordinator_assignments")
    op.drop_index("uq_project_active_coordinator", table_name="project_coordinator_assignments")
    op.drop_table("project_coordinator_assignments")
    op.drop_index("ix_projects_template_version", table_name="projects")
    op.drop_index("ix_projects_status_end_date", table_name="projects")
    op.drop_table("projects")
    op.drop_index("ix_template_folders_parent", table_name="template_folders")
    op.drop_table("template_folders")
    op.drop_table("template_versions")
    op.drop_table("project_templates")
