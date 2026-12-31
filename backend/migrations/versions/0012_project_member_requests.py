"""Add auditable project membership leave/rejoin requests."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_project_member_requests"
down_revision = "0011_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_member_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_type", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="PENDING", nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_member_id"], ["project_members.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("request_type IN ('LEAVE','REJOIN')", name="ck_project_member_request_type"),
        sa.CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','WITHDRAWN')", name="ck_project_member_request_status"),
        sa.CheckConstraint(
            "(status='PENDING' AND reviewed_at IS NULL AND withdrawn_at IS NULL) OR "
            "(status IN ('APPROVED','REJECTED') AND reviewed_at IS NOT NULL AND withdrawn_at IS NULL) OR "
            "(status='WITHDRAWN' AND reviewed_at IS NULL AND withdrawn_at IS NOT NULL)",
            name="ck_project_member_request_timestamps",
        ),
    )
    op.create_index(
        "uq_project_member_request_pending",
        "project_member_requests",
        ["project_member_id"],
        unique=True,
        postgresql_where=sa.text("status='PENDING'"),
    )
    op.create_index(
        "ix_project_member_requests_project_status",
        "project_member_requests",
        ["project_id", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_project_member_requests_project_status", table_name="project_member_requests")
    op.drop_index("uq_project_member_request_pending", table_name="project_member_requests")
    op.drop_table("project_member_requests")
