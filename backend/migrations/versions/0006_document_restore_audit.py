"""Add immutable document restore audit records."""

from alembic import op
import sqlalchemy as sa

revision = "0006_document_restore_audit"
down_revision = "0005_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_restore_audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("restored_by", sa.Uuid(), nullable=False),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("restore_reason", sa.Text(), nullable=False),
        sa.Column("prior_deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prior_deleted_by", sa.Uuid(), nullable=False),
        sa.Column("prior_deletion_reason", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["project_id", "document_id"],
            ["documents.project_id", "documents.id"],
            ondelete="RESTRICT",
            name="fk_document_restore_audit_project_document",
        ),
        sa.ForeignKeyConstraint(["restored_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["prior_deleted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("length(trim(restore_reason)) > 0", name="ck_document_restore_reason_nonblank"),
        sa.CheckConstraint("length(trim(prior_deletion_reason)) > 0", name="ck_document_restore_prior_reason_nonblank"),
    )
    op.create_index(
        "ix_document_restore_audits_document_time",
        "document_restore_audits",
        ["document_id", "restored_at"],
    )
    op.create_index(
        "ix_document_restore_audits_project_time",
        "document_restore_audits",
        ["project_id", "restored_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_document_restore_audits_project_time", table_name="document_restore_audits")
    op.drop_index("ix_document_restore_audits_document_time", table_name="document_restore_audits")
    op.drop_table("document_restore_audits")
