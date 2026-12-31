# Bridge 2.0 Backend

FastAPI + SQLAlchemy 2 + PostgreSQL.

## Local setup

1. Create and activate a Python 3.11+ virtual environment.
2. From this directory install dependencies: pip install -e ".[dev]"
3. Copy .env.example to .env and configure DATABASE_URL.
4. Start PostgreSQL from the repository root with docker compose up -d db.
5. Start the API: uvicorn app.main:app --reload
6. Open Swagger UI at http://localhost:8000/docs.

## Initial endpoints

- GET / — service information
- GET /api/v1/health — liveness check (no database required)
- GET /api/v1/health/ready — readiness check (verifies PostgreSQL connectivity)

The initial commit establishes configuration, database connectivity, API routing, CORS and a smoke test. Domain models and Alembic migrations will be added in reviewed feature slices; draft schema decisions are not silently treated as final.


## Document retention purge

Soft-deleted document bytes are retained for 90 days, and infected quarantined bytes
are retained for 30 days after detection. Run the one-shot purge command once per day;
it removes eligible private-storage objects and commits the corresponding
`bytes_deleted_at` markers while preserving document/version metadata.

From the backend directory:

```powershell
.\.venv\Scripts\python.exe -m app.commands.purge_expired_documents
```

The command exits with code 0 when the pass completes without storage failures and
code 1 when one or more objects need retrying (or the command encounters an
unhandled database/configuration error). Missing objects are treated as already
purged, so reruns are safe.

### Windows Task Scheduler

Create a daily task (for example, 2:00 AM) with:

- **Program/script:** the full path to `backend\.venv\Scripts\python.exe`
- **Add arguments:** `-m app.commands.purge_expired_documents`
- **Start in:** the full path to the `backend` directory

Run it under the same service account/environment that can access the configured
PostgreSQL database and private storage directory. Configure Task Scheduler to retry
on a non-zero exit code. Do not run the task concurrently on multiple machines unless
the database supports row-level `SKIP LOCKED` locking.


## Notification maintenance

Run the notification maintenance command once per day. It generates idempotent
`FOLDER_OVERDUE` and `PROJECT_END_DATE_REACHED` in-app notifications, then removes
notification rows older than one year. Re-running the same day's job is safe: each
scheduled event is deduplicated by its resource and due-date occurrence.

From the backend directory:

```powershell
.\\.venv\\Scripts\\python.exe -m app.commands.run_notification_maintenance
```

Add a separate daily Windows Task Scheduler task (or add this command to the existing
daily maintenance runner):

- **Program/script:** the full path to `backend\\.venv\\Scripts\\python.exe`
- **Add arguments:** `-m app.commands.run_notification_maintenance`
- **Start in:** the full path to the `backend` directory

Run it with the same service account and environment as the API. The command uses one
database transaction for scheduled notification generation and retention cleanup.
