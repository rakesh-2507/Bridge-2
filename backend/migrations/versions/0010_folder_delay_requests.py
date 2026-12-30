"""Add immutable folder delay request history."""

from alembic import op
import sqlalchemy as sa

revision = "0010_folder_delay_requests"
down_revision = "0009_folder_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "folder_delay_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("project_folder_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="PENDING", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revised_start_date", sa.Date(), nullable=True),
        sa.Column("revised_end_date", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["project_id", "project_folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_folder_delay_request_folder",
        ),
        sa.ForeignKeyConstraint(["submitted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED')",
            name="ck_folder_delay_request_status",
        ),
        sa.CheckConstraint(
            "length(trim(explanation)) > 0",
            name="ck_folder_delay_request_explanation",
        ),
        sa.CheckConstraint(
            "(status = 'PENDING' AND decided_by IS NULL AND decided_at IS NULL "
            "AND revised_start_date IS NULL AND revised_end_date IS NULL) OR "
            "(status = 'APPROVED' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND revised_start_date IS NOT NULL AND revised_end_date IS NOT NULL) OR "
            "(status = 'REJECTED' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND revised_start_date IS NULL AND revised_end_date IS NULL "
            "AND decision_note IS NOT NULL AND length(trim(decision_note)) > 0)",
            name="ck_folder_delay_request_decision",
        ),
        sa.CheckConstraint(
            "(revised_start_date IS NULL AND revised_end_date IS NULL) OR "
            "(revised_start_date IS NOT NULL AND revised_end_date IS NOT NULL "
            "AND revised_end_date >= revised_start_date)",
            name="ck_folder_delay_request_revised_dates",
        ),
    )
    op.create_index(
        "uq_folder_delay_request_pending",
        "folder_delay_requests",
        ["project_folder_id"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
        sqlite_where=sa.text("status = 'PENDING'"),
    )
    op.create_index(
        "ix_folder_delay_requests_folder_time",
        "folder_delay_requests",
        ["project_folder_id", "submitted_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_folder_delay_requests_folder_time", table_name="folder_delay_requests")
    op.drop_index("uq_folder_delay_request_pending", table_name="folder_delay_requests")
    op.drop_table("folder_delay_requests")
