"""Document metadata and immutable version records."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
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


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    folder_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    original_uploader_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    deletion_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("project_id", "id", name="uq_document_project_id"),
        ForeignKeyConstraint(
            ["project_id", "folder_id"],
            ["project_folders.project_id", "project_folders.id"],
            ondelete="RESTRICT",
            name="fk_document_project_folder",
        ),
        CheckConstraint("length(trim(display_name)) > 0", name="ck_document_display_name_nonblank"),
        CheckConstraint("length(trim(original_filename)) > 0", name="ck_document_filename_nonblank"),
        CheckConstraint(
            "(deleted_at IS NULL AND deleted_by IS NULL AND deletion_reason IS NULL) OR "
            "(deleted_at IS NOT NULL AND deleted_by IS NOT NULL AND length(trim(deletion_reason)) > 0)",
            name="ck_document_deletion_metadata",
        ),
        Index("ix_documents_project_folder_deleted", "project_id", "folder_id", "deleted_at"),
        Index("ix_documents_original_uploader", "original_uploader_id"),
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(180), nullable=False)
    detected_mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scan_status: Mapped[str] = mapped_column(String(20), default="PENDING_SCAN", nullable=False)
    scan_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scanner_identifier: Mapped[str | None] = mapped_column(String(120))
    scanner_version: Mapped[str | None] = mapped_column(String(80))
    scan_result_code: Mapped[str | None] = mapped_column(String(80))
    detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    bytes_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),
        UniqueConstraint("document_id", "id", name="uq_document_version_document_id"),
        UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        CheckConstraint("version_number > 0", name="ck_document_version_number_positive"),
        CheckConstraint("size_bytes > 0", name="ck_document_version_size_positive"),
        CheckConstraint("length(trim(storage_key)) > 0", name="ck_document_version_storage_key_nonblank"),
        CheckConstraint("length(trim(detected_mime_type)) > 0", name="ck_document_version_mime_nonblank"),
        CheckConstraint("length(trim(original_filename)) > 0", name="ck_document_version_filename_nonblank"),
        CheckConstraint("length(sha256) = 64", name="ck_document_version_sha256_length"),
        CheckConstraint(
            "scan_status IN ('PENDING_SCAN','CLEAN','INFECTED','SCAN_FAILED')",
            name="ck_document_version_scan_status",
        ),
        CheckConstraint("NOT is_current OR scan_status = 'CLEAN'", name="ck_document_version_current_clean"),
        CheckConstraint(
            "scan_status <> 'INFECTED' OR detected_at IS NOT NULL",
            name="ck_document_version_infected_detected_at",
        ),
        Index(
            "uq_document_version_current",
            "document_id",
            unique=True,
            postgresql_where=text("is_current = TRUE"),
            sqlite_where=text("is_current = 1"),
        ),
        Index("ix_document_versions_scan_status_created", "scan_status", "created_at"),
        Index("ix_document_versions_bytes_deleted", "bytes_deleted_at"),
    )


class DocumentRestoreAudit(Base):
    """Append-only record of an Admin restoring a soft-deleted document."""

    __tablename__ = "document_restore_audits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    restored_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    restored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    restore_reason: Mapped[str] = mapped_column(Text, nullable=False)
    prior_deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prior_deleted_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    prior_deletion_reason: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "document_id"],
            ["documents.project_id", "documents.id"],
            ondelete="RESTRICT",
            name="fk_document_restore_audit_project_document",
        ),
        CheckConstraint("length(trim(restore_reason)) > 0", name="ck_document_restore_reason_nonblank"),
        CheckConstraint("length(trim(prior_deletion_reason)) > 0", name="ck_document_restore_prior_reason_nonblank"),
        Index("ix_document_restore_audits_document_time", "document_id", "restored_at"),
        Index("ix_document_restore_audits_project_time", "project_id", "restored_at"),
    )
