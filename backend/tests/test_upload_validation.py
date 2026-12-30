"""Tests for secure document upload validation."""

from io import BytesIO
from zipfile import ZipFile

from app.services.upload_validation import UploadCandidate, UploadPolicy, validate_upload_batch


def candidate(name: str, content: bytes) -> UploadCandidate:
    return UploadCandidate(name, len(content), BytesIO(content))


def zipped(entries: dict[str, bytes]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return output.getvalue()


def test_accepts_valid_pdf_and_detects_mime() -> None:
    result = validate_upload_batch([candidate("report.PDF", b"%PDF-1.7\nbody")])
    assert result.accepted
    assert result.files[0].detected_mime_type == "application/pdf"


def test_accepts_text_and_csv() -> None:
    result = validate_upload_batch([candidate("notes.txt", b"hello"), candidate("data.csv", b"a,b\n1,2")])
    assert result.accepted
    assert [item.detected_mime_type for item in result.files] == ["text/plain", "text/csv"]


def test_rejects_extension_signature_mismatch() -> None:
    result = validate_upload_batch([candidate("invoice.pdf", b"MZ executable")])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"


def test_rejects_disallowed_extension() -> None:
    result = validate_upload_batch([candidate("payload.exe", b"%PDF-1.7")])
    assert result.files[0].error_code == "FILE_TYPE_NOT_ALLOWED"


def test_accepts_office_open_xml_when_package_markers_match() -> None:
    content = zipped({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<document/>"})
    result = validate_upload_batch([candidate("letter.docx", content)])
    assert result.accepted
    assert result.files[0].detected_mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

def test_accepts_legacy_office_file_without_macro_storage(monkeypatch) -> None:
    import olefile

    class FakeCompoundFile:
        def __init__(self, _stream):
            self.closed = False

        def listdir(self, *, streams, storages):
            assert streams and storages
            return [["WordDocument"], ["0Table"]]

        def close(self):
            self.closed = True

    monkeypatch.setattr(olefile, "OleFileIO", FakeCompoundFile)
    result = validate_upload_batch([candidate("legacy.doc", bytes.fromhex("D0CF11E0A1B11AE1") + b"body")])
    assert result.accepted
    assert result.files[0].detected_mime_type == "application/msword"


def test_rejects_legacy_office_file_with_vba_storage(monkeypatch) -> None:
    import olefile

    class FakeCompoundFile:
        def __init__(self, _stream):
            pass

        def listdir(self, *, streams, storages):
            assert streams and storages
            return [["Macros", "VBA", "Module1"], ["WordDocument"]]

        def close(self):
            pass

    monkeypatch.setattr(olefile, "OleFileIO", FakeCompoundFile)
    result = validate_upload_batch([candidate("legacy.doc", bytes.fromhex("D0CF11E0A1B11AE1") + b"body")])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"


def test_rejects_malformed_legacy_office_compound_file(monkeypatch) -> None:
    import olefile

    def reject(_stream):
        raise olefile.OleFileError("Malformed compound file")

    monkeypatch.setattr(olefile, "OleFileIO", reject)
    result = validate_upload_batch([candidate("legacy.xls", bytes.fromhex("D0CF11E0A1B11AE1") + b"body")])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"


def test_rejects_generic_zip_renamed_as_docx() -> None:
    result = validate_upload_batch([candidate("letter.docx", zipped({"readme.txt": b"hi"}))])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"

def test_rejects_macro_enabled_office_package_renamed_as_docx() -> None:
    content = zipped({
        "[Content_Types].xml": b"<Types><Override ContentType='application/vnd.ms-word.document.macroEnabled.main+xml'/></Types>",
        "word/document.xml": b"<document/>",
        "word/vbaProject.bin": b"macro payload",
    })
    result = validate_upload_batch([candidate("letter.docx", content)])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"


def test_rejects_office_package_with_macro_project_even_without_macro_content_type() -> None:
    content = zipped({
        "[Content_Types].xml": b"<Types/>",
        "xl/workbook.xml": b"<workbook/>",
        "xl/vbaProject.bin": b"macro payload",
    })
    result = validate_upload_batch([candidate("spreadsheet.xlsx", content)])
    assert result.files[0].error_code == "CONTENT_TYPE_MISMATCH"


def test_accepts_generic_zip_without_office_markers() -> None:
    result = validate_upload_batch([candidate("archive.zip", zipped({"readme.txt": b"hi"}))])
    assert result.files[0].detected_mime_type == "application/zip"


def test_partial_success_reports_each_file() -> None:
    result = validate_upload_batch([candidate("valid.pdf", b"%PDF-1.7"), candidate("bad.exe", b"no")])
    assert [item.accepted for item in result.files] == [True, False]
    assert result.files[1].error_code == "FILE_TYPE_NOT_ALLOWED"


def test_batch_file_count_limit_rejects_all() -> None:
    files = [candidate(f"{index}.txt", b"x") for index in range(3)]
    result = validate_upload_batch(files, UploadPolicy(max_files=2))
    assert [item.error_code for item in result.files] == ["BATCH_FILE_COUNT_EXCEEDED"] * 3


def test_batch_size_limit_rejects_all() -> None:
    files = [candidate("one.txt", b"123"), candidate("two.txt", b"456")]
    result = validate_upload_batch(files, UploadPolicy(max_batch_bytes=5))
    assert [item.error_code for item in result.files] == ["BATCH_SIZE_EXCEEDED"] * 2


def test_individual_size_limit_preserves_partial_success() -> None:
    files = [candidate("large.txt", b"1234"), candidate("small.txt", b"1")]
    result = validate_upload_batch(files, UploadPolicy(max_file_bytes=2))
    assert [item.accepted for item in result.files] == [False, True]
    assert result.files[0].error_code == "FILE_SIZE_EXCEEDED"


def test_rejects_empty_file_and_binary_text() -> None:
    result = validate_upload_batch([candidate("empty.txt", b""), candidate("bad.txt", b"hello\x00world")])
    assert [item.error_code for item in result.files] == ["EMPTY_FILE", "CONTENT_TYPE_MISMATCH"]


def test_path_like_filename_is_not_used_as_a_path() -> None:
    result = validate_upload_batch([candidate("../../report.pdf", b"%PDF-1.7")])
    assert result.files[0].accepted


def test_rejects_reported_size_that_differs_from_stream() -> None:
    file = UploadCandidate("report.pdf", 999, BytesIO(b"%PDF-1.7"))
    result = validate_upload_batch([file])
    assert result.files[0].error_code == "FILE_SIZE_MISMATCH"
