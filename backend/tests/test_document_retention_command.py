"""Tests for the scheduled document retention command."""

from app.commands import purge_expired_documents
from app.services.document_retention import DocumentPurgeResult


def test_main_returns_success_when_all_eligible_versions_are_purged(monkeypatch):
    monkeypatch.setattr(
        purge_expired_documents,
        "run_purge",
        lambda: DocumentPurgeResult(
            eligible_versions=3,
            purged_versions=3,
            failed_versions=0,
        ),
    )

    assert purge_expired_documents.main() == 0


def test_main_returns_failure_when_storage_deletions_need_retry(monkeypatch):
    monkeypatch.setattr(
        purge_expired_documents,
        "run_purge",
        lambda: DocumentPurgeResult(
            eligible_versions=3,
            purged_versions=2,
            failed_versions=1,
        ),
    )

    assert purge_expired_documents.main() == 1
