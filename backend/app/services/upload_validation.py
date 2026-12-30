"""Secure, streaming validation for document upload batches."""

from __future__ import annotations

import struct
import zipfile

import olefile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import BinaryIO


@dataclass(frozen=True)
class UploadPolicy:
    max_files: int = 20
    max_file_bytes: int = 100 * 1024 * 1024
    max_batch_bytes: int = 500 * 1024 * 1024


@dataclass(frozen=True)
class UploadCandidate:
    filename: str
    size_bytes: int
    stream: BinaryIO


@dataclass(frozen=True)
class FileValidationResult:
    filename: str
    accepted: bool
    detected_mime_type: str | None = None
    error_code: str | None = None
    message: str | None = None


@dataclass(frozen=True)
class BatchValidationResult:
    accepted: bool
    files: tuple[FileValidationResult, ...]


_ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx", ".csv",
    ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip",
}
_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


class UploadValidationError(ValueError):
    """Raised for invalid upload policy configuration."""


def validate_upload_batch(
    files: Sequence[UploadCandidate],
    policy: UploadPolicy = UploadPolicy(),
) -> BatchValidationResult:
    """Validate each file independently, rejecting an oversized batch atomically."""
    if policy.max_files < 1 or policy.max_file_bytes < 1 or policy.max_batch_bytes < 1:
        raise UploadValidationError("Upload limits must be positive")
    if len(files) > policy.max_files:
        return _reject_batch(files, "BATCH_FILE_COUNT_EXCEEDED", "Too many files in one batch")
    if any(file.size_bytes < 0 for file in files):
        return _reject_batch(files, "INVALID_FILE_SIZE", "File size cannot be negative")
    if sum(file.size_bytes for file in files) > policy.max_batch_bytes:
        return _reject_batch(files, "BATCH_SIZE_EXCEEDED", "Combined upload size exceeds the batch limit")
    results = tuple(_validate_file(file, policy) for file in files)
    return BatchValidationResult(all(result.accepted for result in results), results)


def _reject_batch(files: Sequence[UploadCandidate], code: str, message: str) -> BatchValidationResult:
    return BatchValidationResult(
        False,
        tuple(FileValidationResult(file.filename, False, error_code=code, message=message) for file in files),
    )


def _validate_file(file: UploadCandidate, policy: UploadPolicy) -> FileValidationResult:
    filename = PurePath(file.filename.replace("\\", "/")).name
    extension = PurePath(filename).suffix.lower()
    if not filename or filename in {".", ".."} or not extension:
        return _failure(file.filename, "INVALID_FILENAME", "A filename with an extension is required")
    if extension not in _ALLOWED_EXTENSIONS:
        return _failure(file.filename, "FILE_TYPE_NOT_ALLOWED", "This file extension is not allowed")
    if file.size_bytes == 0:
        return _failure(file.filename, "EMPTY_FILE", "Empty files are not accepted")
    if file.size_bytes > policy.max_file_bytes:
        return _failure(file.filename, "FILE_SIZE_EXCEEDED", "File exceeds the individual size limit")
    try:
        position = file.stream.tell()
        file.stream.seek(0, 2)
        actual_size = file.stream.tell()
        file.stream.seek(position)
        if actual_size != file.size_bytes:
            return _failure(file.filename, "FILE_SIZE_MISMATCH", "Reported file size does not match its content")
        header = file.stream.read(8192)
        file.stream.seek(position)
    except (AttributeError, OSError):
        return _failure(file.filename, "STREAM_NOT_SEEKABLE", "Upload stream must support seeking")
    if not isinstance(header, bytes):
        return _failure(file.filename, "INVALID_STREAM", "Upload stream must provide binary data")
    mime = _detect_mime(extension, header, file.stream)
    if mime is None:
        return _failure(file.filename, "CONTENT_TYPE_MISMATCH", "File content does not match its extension")
    return FileValidationResult(file.filename, True, detected_mime_type=mime)


def _detect_mime(extension: str, header: bytes, stream: BinaryIO) -> str | None:
    if extension == ".pdf":
        return "application/pdf" if header.startswith(b"%PDF-") else None
    if extension in {".jpg", ".jpeg"}:
        return "image/jpeg" if header.startswith(bytes.fromhex("FFD8FF")) else None
    if extension == ".png":
        return "image/png" if header.startswith(bytes.fromhex("89504E470D0A1A0A")) else None
    if extension == ".gif":
        return "image/gif" if header.startswith((b"GIF87a", b"GIF89a")) else None
    if extension == ".webp":
        return "image/webp" if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP" else None
    if extension in {".doc", ".xls", ".ppt"}:
        if not header.startswith(_OLE_SIGNATURE):
            return None
        compound_file = None
        try:
            stream.seek(0)
            compound_file = olefile.OleFileIO(stream)
            directory_entries = compound_file.listdir(streams=True, storages=True)
        except (olefile.OleFileError, OSError, ValueError, struct.error, IndexError):
            return None
        finally:
            if compound_file is not None:
                compound_file.close()
            stream.seek(0)

        macro_markers = {"vba", "macros", "_vba_project", "_vba_project_cur", "project", "projectwm"}
        if any(
            component.casefold() in macro_markers
            or "vba" in component.casefold()
            for entry in directory_entries
            for component in entry
        ):
            return None
        return {
            ".doc": "application/msword",
            ".xls": "application/vnd.ms-excel",
            ".ppt": "application/vnd.ms-powerpoint",
        }[extension]
    if extension in {".docx", ".xlsx", ".pptx", ".zip"}:
        if not header.startswith(_ZIP_SIGNATURES):
            return None
        try:
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                names = set(archive.namelist())
                normalized_names = {
                    name.replace("\\", "/").casefold() for name in names
                }
                office_types = {
                    ".docx": ({"[Content_Types].xml", "word/document.xml"}, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                    ".xlsx": ({"[Content_Types].xml", "xl/workbook.xml"}, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                    ".pptx": ({"[Content_Types].xml", "ppt/presentation.xml"}, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
                }
                if extension in office_types:
                    required, mime = office_types[extension]
                    if not {name.casefold() for name in required} <= normalized_names:
                        return None
                    if any(
                        name == "vbaproject.bin" or name.endswith("/vbaproject.bin")
                        for name in normalized_names
                    ):
                        return None
                    try:
                        content_types_info = archive.getinfo("[Content_Types].xml")
                    except KeyError:
                        return None
                    if content_types_info.file_size > 1024 * 1024:
                        return None
                    content_types = archive.read("[Content_Types].xml").lower()
                    if b"macroenabled" in content_types or b"vbaproject" in content_types:
                        return None
                    return mime
                office_markers = {
                    "[content_types].xml",
                    "word/document.xml",
                    "xl/workbook.xml",
                    "ppt/presentation.xml",
                }
                return "application/zip" if not normalized_names.intersection(office_markers) else None
        except (OSError, zipfile.BadZipFile, ValueError):
            return None
        finally:
            stream.seek(0)
    if extension in {".txt", ".csv"}:
        if b"\x00" in header:
            return None
        try:
            header.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
        return "text/csv" if extension == ".csv" else "text/plain"
    return None


def _failure(filename: str, code: str, message: str) -> FileValidationResult:
    return FileValidationResult(filename, False, error_code=code, message=message)
