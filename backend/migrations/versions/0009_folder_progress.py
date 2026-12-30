"""Add official folder progress and immutable progress history."""

from alembic import op
import sqlalchemy as sa

revision = "0009_folder_progress"
down_revision = "0008_project_lifecycle_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("folder_schedules", sa.Column("progress_percentage", sa.Integer(), server_default="0", nullable=False))
    op.add_column("folder_schedules", sa.Column("progress_note", sa.Text(), nullable=True))
    op.add_column("folder_schedules", sa.Column("progress_updated_by", sa.Uuid(), nullable=True))
    op.add_column("folder_schedules", sa.Column("progress_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_folder_schedule_progress_percentage",
        "folder_schedules",
        "progress_percentage BETWEEN 0 AND 100",
    )
    op.create_foreign_key(
        "fk_folder_schedules_progress_updated_by",
        "folder_schedules",
        "users",
        ["progress_updated_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "folder_progress_audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("project_folder_id", sa.Uuid(), nullable=False),
        sa.Column("from_percentage", sa.Integer(), nullable=False),
        sa.Column("to_percentage", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["project_id", "project_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_folder_progress_audit_folder",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("from_percentage BETWEEN 0 AND 100", name="ck_folder_progress_audit_from"),
        sa.CheckConstraint("to_percentage BETWEEN 0 AND 100", name="ck_folder_progress_audit_to"),
    )
    op.create_index(
        "ix_folder_progress_audits_folder_time",
        "folder_progress_audits",
        ["project_folder_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_folder_progress_audits_folder_time", table_name="folder_progress_audits")
    op.drop_table("folder_progress_audits")
    op.drop_constraint("fk_folder_schedules_progress_updated_by", "folder_schedules", type_="foreignkey")
    op.drop_constraint("ck_folder_schedule_progress_percentage", "folder_schedules", type_="check")
    op.drop_column("folder_schedules", "progress_updated_at")
    op.drop_column("folder_schedules", "progress_updated_by")
    op.drop_column("folder_schedules", "progress_note")
    op.drop_column("folder_schedules", "progress_percentage")
