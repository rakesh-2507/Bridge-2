"""Add project lifecycle audit history."""

from alembic import op
import sqlalchemy as sa

revision = "0008_project_lifecycle_audit"
down_revision = "0007_user_lifecycle_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_lifecycle_audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=False),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("from_status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_lifecycle_from_status"),
        sa.CheckConstraint("to_status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')", name="ck_project_lifecycle_to_status"),
        sa.CheckConstraint("from_status <> to_status", name="ck_project_lifecycle_status_change"),
    )
    op.create_index(
        "ix_project_lifecycle_audits_project_time",
        "project_lifecycle_audits",
        ["project_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_project_lifecycle_audits_project_time", table_name="project_lifecycle_audits")
    op.drop_table("project_lifecycle_audits")
