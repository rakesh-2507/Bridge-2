"""Add immutable user lifecycle audit records."""

from alembic import op
import sqlalchemy as sa

revision = "0007_user_lifecycle_audit"
down_revision = "0006_document_restore_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_lifecycle_audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=2000), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("action IN ('DEACTIVATED','REACTIVATED')", name="ck_user_lifecycle_action"),
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_user_lifecycle_reason_nonblank"),
    )
    op.create_index("ix_user_lifecycle_audits_user_time", "user_lifecycle_audits", ["user_id", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_user_lifecycle_audits_user_time", table_name="user_lifecycle_audits")
    op.drop_table("user_lifecycle_audits")
