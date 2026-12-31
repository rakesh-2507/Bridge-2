"""Run scheduled workflow notifications and one-year notification retention."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.db.session import SessionLocal
from app.services.notification_jobs import (
    NotificationMaintenanceResult,
    run_notification_maintenance,
)

logger = logging.getLogger(__name__)


def run_maintenance(*, now: datetime | None = None) -> NotificationMaintenanceResult:
    """Run one maintenance pass in a single database transaction."""
    with SessionLocal.begin() as db:
        return run_notification_maintenance(db, now=now)


def main() -> int:
    """Return a process exit code suitable for Windows Task Scheduler or cron."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    result = run_maintenance(now=datetime.now(UTC))
    logger.info(
        "Notification maintenance complete: folder_overdue=%d project_end_date=%d purged=%d",
        result.folder_overdue_recipients,
        result.project_end_date_recipients,
        result.purged_notifications,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
