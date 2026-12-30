"""Add template work roles and FS scheduling foundations."""

from alembic import op
import sqlalchemy as sa

revision = "0003_roles_scheduling"
down_revision = "0002_project_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "template_work_roles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_version_id", sa.Uuid(), sa.ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("template_version_id", "name", name="uq_template_work_role_version_name"),
        sa.UniqueConstraint("template_version_id", "id", name="uq_template_work_role_version_id"),
    )
    op.create_table(
        "template_folder_role_requirements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_version_id", sa.Uuid(), nullable=False),
        sa.Column("template_folder_id", sa.Uuid(), nullable=False),
        sa.Column("template_work_role_id", sa.Uuid(), nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.ForeignKeyConstraint(["template_version_id", "template_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_role_requirement_folder"),
        sa.ForeignKeyConstraint(["template_version_id", "template_work_role_id"], ["template_work_roles.template_version_id", "template_work_roles.id"], ondelete="RESTRICT", name="fk_template_role_requirement_role"),
        sa.UniqueConstraint("template_folder_id", "template_work_role_id", name="uq_template_folder_role_requirement"),
    )
    op.create_table(
        "template_folder_schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_version_id", sa.Uuid(), nullable=False),
        sa.Column("template_folder_id", sa.Uuid(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["template_version_id", "template_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_folder_schedule_folder"),
        sa.UniqueConstraint("template_folder_id", name="uq_template_folder_schedule_folder"),
        sa.CheckConstraint("duration_days > 0", name="ck_template_folder_schedule_duration"),
    )
    op.create_table(
        "template_folder_dependencies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_version_id", sa.Uuid(), nullable=False),
        sa.Column("predecessor_folder_id", sa.Uuid(), nullable=False),
        sa.Column("successor_folder_id", sa.Uuid(), nullable=False),
        sa.Column("dependency_type", sa.String(2), server_default="FS", nullable=False),
        sa.Column("lag_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["template_version_id", "predecessor_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_dependency_predecessor"),
        sa.ForeignKeyConstraint(["template_version_id", "successor_folder_id"], ["template_folders.template_version_id", "template_folders.id"], ondelete="RESTRICT", name="fk_template_dependency_successor"),
        sa.UniqueConstraint("template_version_id", "predecessor_folder_id", "successor_folder_id", name="uq_template_folder_dependency"),
        sa.CheckConstraint("predecessor_folder_id <> successor_folder_id", name="ck_template_dependency_not_self"),
        sa.CheckConstraint("dependency_type = 'FS'", name="ck_template_dependency_type_fs"),
        sa.CheckConstraint("lag_days >= 0", name="ck_template_dependency_lag"),
    )
    op.create_index("ix_template_dependencies_successor", "template_folder_dependencies", ["template_version_id", "successor_folder_id"])

    op.create_table(
        "project_role_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("template_version_id", sa.Uuid(), nullable=False),
        sa.Column("project_member_id", sa.Uuid(), nullable=False),
        sa.Column("template_work_role_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        sa.ForeignKeyConstraint(["project_id", "template_version_id"], ["projects.id", "projects.template_version_id"], ondelete="RESTRICT", name="fk_project_role_assignment_project_template"),
        sa.ForeignKeyConstraint(["project_id", "project_member_id"], ["project_members.project_id", "project_members.id"], ondelete="RESTRICT", name="fk_project_role_assignment_member"),
        sa.ForeignKeyConstraint(["template_version_id", "template_work_role_id"], ["template_work_roles.template_version_id", "template_work_roles.id"], ondelete="RESTRICT", name="fk_project_role_assignment_template_role"),
        sa.CheckConstraint("status IN ('ACTIVE','ENDED')", name="ck_project_role_assignment_status"),
        sa.CheckConstraint("(status='ACTIVE' AND ended_at IS NULL) OR (status='ENDED' AND ended_at IS NOT NULL)", name="ck_project_role_assignment_dates"),
    )
    op.create_index("uq_active_project_member_work_role", "project_role_assignments", ["project_member_id", "template_work_role_id"], unique=True, postgresql_where=sa.text("status='ACTIVE'"))
    op.create_index("ix_project_role_assignments_project_role", "project_role_assignments", ["project_id", "template_work_role_id", "status"])

    op.create_table(
        "folder_schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("project_folder_id", sa.Uuid(), nullable=False),
        sa.Column("folder_source", sa.String(20), server_default="TEMPLATE", nullable=False),
        sa.Column("planned_start_date", sa.Date(), nullable=False),
        sa.Column("planned_end_date", sa.Date(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("baseline_duration_days", sa.Integer()),
        sa.Column("schedule_state", sa.String(20), server_default="PLANNED", nullable=False),
        sa.Column("paused_remaining_days", sa.Integer()),
        sa.Column("paused_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "project_folder_id", "folder_source"], ["project_folders.project_id", "project_folders.id", "project_folders.folder_source"], ondelete="RESTRICT", name="fk_folder_schedule_official_folder"),
        sa.UniqueConstraint("project_folder_id", name="uq_folder_schedule_folder"),
        sa.CheckConstraint("folder_source = 'TEMPLATE'", name="ck_folder_schedule_official_only"),
        sa.CheckConstraint("planned_end_date >= planned_start_date", name="ck_folder_schedule_date_order"),
        sa.CheckConstraint("duration_days > 0", name="ck_folder_schedule_duration"),
        sa.CheckConstraint("baseline_duration_days IS NULL OR baseline_duration_days > 0", name="ck_folder_schedule_baseline_duration"),
        sa.CheckConstraint("schedule_state IN ('PLANNED','AVAILABLE','DELAYED','PAUSED')", name="ck_folder_schedule_state"),
        sa.CheckConstraint("paused_remaining_days IS NULL OR paused_remaining_days >= 0", name="ck_folder_schedule_paused_remaining"),
    )
    op.create_index("ix_folder_schedules_planned_end_state", "folder_schedules", ["planned_end_date", "schedule_state"])

    op.create_table(
        "schedule_dependencies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("predecessor_folder_id", sa.Uuid(), nullable=False),
        sa.Column("successor_folder_id", sa.Uuid(), nullable=False),
        sa.Column("dependency_type", sa.String(2), server_default="FS", nullable=False),
        sa.Column("lag_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "predecessor_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_schedule_dependency_predecessor"),
        sa.ForeignKeyConstraint(["project_id", "successor_folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_schedule_dependency_successor"),
        sa.UniqueConstraint("project_id", "predecessor_folder_id", "successor_folder_id", name="uq_project_schedule_dependency"),
        sa.CheckConstraint("predecessor_folder_id <> successor_folder_id", name="ck_schedule_dependency_not_self"),
        sa.CheckConstraint("dependency_type = 'FS'", name="ck_schedule_dependency_type_fs"),
        sa.CheckConstraint("lag_days >= 0", name="ck_schedule_dependency_lag"),
    )
    op.create_index("ix_schedule_dependencies_successor", "schedule_dependencies", ["project_id", "successor_folder_id"])


def downgrade() -> None:
    op.drop_index("ix_schedule_dependencies_successor", table_name="schedule_dependencies")
    op.drop_table("schedule_dependencies")
    op.drop_index("ix_folder_schedules_planned_end_state", table_name="folder_schedules")
    op.drop_table("folder_schedules")
    op.drop_index("ix_project_role_assignments_project_role", table_name="project_role_assignments")
    op.drop_index("uq_active_project_member_work_role", table_name="project_role_assignments")
    op.drop_table("project_role_assignments")
    op.drop_index("ix_template_dependencies_successor", table_name="template_folder_dependencies")
    op.drop_table("template_folder_dependencies")
    op.drop_table("template_folder_schedules")
    op.drop_table("template_folder_role_requirements")
    op.drop_table("template_work_roles")
