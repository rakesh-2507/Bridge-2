"""Add document metadata and immutable version records."""

from alembic import op
import sqlalchemy as sa

revision = "0005_documents"
down_revision = "0004_member_removal_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("folder_id", sa.Uuid(), nullable=False),
        sa.Column("original_uploader_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(), nullable=True),
        sa.Column("deletion_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "id", name="uq_document_project_id"),
        sa.ForeignKeyConstraint(["project_id", "folder_id"], ["project_folders.project_id", "project_folders.id"], ondelete="RESTRICT", name="fk_document_project_folder"),
        sa.ForeignKeyConstraint(["original_uploader_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["deleted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("length(trim(display_name)) > 0", name="ck_document_display_name_nonblank"),
        sa.CheckConstraint("length(trim(original_filename)) > 0", name="ck_document_filename_nonblank"),
        sa.CheckConstraint("(deleted_at IS NULL AND deleted_by IS NULL AND deletion_reason IS NULL) OR (deleted_at IS NOT NULL AND deleted_by IS NOT NULL AND length(trim(deletion_reason)) > 0)", name="ck_document_deletion_metadata"),
    )
    op.create_index("ix_documents_project_folder_deleted", "documents", ["project_id", "folder_id", "deleted_at"])
    op.create_index("ix_documents_original_uploader", "documents", ["original_uploader_id"])

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=180), nullable=False),
        sa.Column("detected_mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("scan_status", sa.String(length=20), server_default="PENDING_SCAN", nullable=False),
        sa.Column("scan_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scanner_identifier", sa.String(length=120), nullable=True),
        sa.Column("scanner_version", sa.String(length=80), nullable=True),
        sa.Column("scan_result_code", sa.String(length=80), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_current", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("bytes_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),
        sa.UniqueConstraint("document_id", "id", name="uq_document_version_document_id"),
        sa.UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        sa.CheckConstraint("version_number > 0", name="ck_document_version_number_positive"),
        sa.CheckConstraint("size_bytes > 0", name="ck_document_version_size_positive"),
        sa.CheckConstraint("length(trim(storage_key)) > 0", name="ck_document_version_storage_key_nonblank"),
        sa.CheckConstraint("length(trim(detected_mime_type)) > 0", name="ck_document_version_mime_nonblank"),
        sa.CheckConstraint("length(trim(original_filename)) > 0", name="ck_document_version_filename_nonblank"),
        sa.CheckConstraint("length(sha256) = 64", name="ck_document_version_sha256_length"),
        sa.CheckConstraint("scan_status IN ('PENDING_SCAN','CLEAN','INFECTED','SCAN_FAILED')", name="ck_document_version_scan_status"),
        sa.CheckConstraint("NOT is_current OR scan_status = 'CLEAN'", name="ck_document_version_current_clean"),
        sa.CheckConstraint("scan_status <> 'INFECTED' OR detected_at IS NOT NULL", name="ck_document_version_infected_detected_at"),
    )
    op.create_index(
        "uq_document_version_current",
        "document_versions",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("is_current = TRUE"),
        sqlite_where=sa.text("is_current = 1"),
    )
    op.create_index("ix_document_versions_scan_status_created", "document_versions", ["scan_status", "created_at"])
    op.create_index("ix_document_versions_bytes_deleted", "document_versions", ["bytes_deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_document_versions_bytes_deleted", table_name="document_versions")
    op.drop_index("ix_document_versions_scan_status_created", table_name="document_versions")
    op.drop_index("uq_document_version_current", table_name="document_versions")
    op.drop_table("document_versions")
    op.drop_index("ix_documents_original_uploader", table_name="documents")
    op.drop_index("ix_documents_project_folder_deleted", table_name="documents")
    op.drop_table("documents")
