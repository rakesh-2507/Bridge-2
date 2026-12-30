"""Run the document byte-retention purge as a one-shot scheduled job."""

from __future__ import annotations

import logging

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.document_retention import (
    DocumentPurgeResult,
    purge_expired_document_bytes,
    purge_expired_infected_document_bytes,
)
from app.services.storage import LocalFileStorage

logger = logging.getLogger(__name__)


def run_purge() -> DocumentPurgeResult:
    """Purge eligible document bytes and commit their retention markers."""
    storage = LocalFileStorage(settings.private_storage_path)
    with SessionLocal.begin() as db:
        deleted = purge_expired_document_bytes(db, storage)
        infected = purge_expired_infected_document_bytes(db, storage)
        return DocumentPurgeResult(
            eligible_versions=deleted.eligible_versions + infected.eligible_versions,
            purged_versions=deleted.purged_versions + infected.purged_versions,
            failed_versions=deleted.failed_versions + infected.failed_versions,
        )


def main() -> int:
    """Return a process exit code suitable for Task Scheduler or cron."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    result = run_purge()
    logger.info(
        "Document retention pass complete: eligible=%d purged=%d failed=%d",
        result.eligible_versions,
        result.purged_versions,
        result.failed_versions,
    )
    if result.failed_versions:
        logger.error("Some document objects could not be purged; the next run will retry.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
