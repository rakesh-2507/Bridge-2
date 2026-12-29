# Bridge 2.0 — Architecture

## Architectural style

Modular monolith. Keep domain modules separated within one backend deployment and one frontend application. Do not introduce microservices without a demonstrated need.

## Technology

- Backend: Python + FastAPI
- Persistence: PostgreSQL
- ORM/migrations: to be selected during implementation planning
- Frontend: React + TypeScript
- API: versioned REST under /api/v1
- File bytes: application-server local filesystem for Release 1; metadata in PostgreSQL. File operations go through a replaceable storage service interface so a future S3-compatible or other provider can be introduced without changing document APIs or business logic.

## Repository structure

```text
Bridge-2/
  backend/
    app/
      core/
      modules/
      shared/
    migrations/
    tests/
  frontend/
    src/
      app/
      modules/
      components/
      services/
      hooks/
      types/
      utils/
  docs/
```

## Backend module boundaries

- auth
- users
- roles and permissions
- templates
- projects and project setup
- memberships and assignments
- folders
- scheduling
- progress
- documents
- notifications
- audit
- dashboard and reports

Each module owns its schemas, service logic, API routes and persistence concerns. Cross-module workflows should be coordinated through service-layer operations and database transactions.

## Frontend module boundaries

- authentication and application shell
- admin user and role management
- template builder
- project creation and setup
- coordinator project workspace
- folder browser and document management
- progress and schedule views
- notifications
- reports

## API conventions

- Prefix endpoints with /api/v1.
- Use UUIDs for public resource identifiers.
- Paginate collection endpoints.
- Validate permissions in backend services, not only in the UI.
- Use consistent error response shapes.
- Use transactions for multi-record business operations such as project generation, assignment changes and progress updates.

## Security and data integrity

- Store password hashes, never plaintext passwords.
- Keep secrets in environment variables.
- Enforce authorization server-side.
- Preserve audit and ownership history.
- Use soft deletion where business history must remain available.
- Never cascade-delete member-owned content without an explicit authorized process.

- INFECTED bytes remain isolated for 30 days from detection, then are permanently deleted by an internal cleanup process; scan metadata and audit history remain (D-044).
- PENDING_SCAN remains quarantined until resolved. SCAN_FAILED remains quarantined and is retried operationally; the infected-file retention timer does not apply unless a later scan reports INFECTED.
- Soft-deleted document bytes follow the separate 90-day retention rule (D-043).

## Implementation gate

Do not begin feature implementation until the core database design, data dictionary and API contracts have been reviewed. The first implementation milestone is authentication and user/RBAC foundation, followed by templates and project setup.


## File storage adapter

Release 1 stores uploaded file bytes on the application server's local filesystem, outside PostgreSQL. Files are not stored on the user's browser/computer. The storage directory must be private and must not be served as a public static directory. The application accesses files only through an internal storage service using opaque generated keys; APIs never return filesystem paths. Quarantine and clean objects remain access-controlled, and only CLEAN versions may be streamed through authorized download endpoints. Keep the storage interface provider-neutral so a future move to S3-compatible or another object store changes the adapter/configuration rather than document workflows or API contracts. Deployment must define a persistent volume/path, restrictive OS permissions, capacity monitoring and backups before production.


## Malware scanning service

Release 1 uses ClamAV as the initial self-hosted malware scanning engine (D-045). The upload workflow writes each incoming file/version to private local quarantine and creates its database metadata in `PENDING_SCAN`. An internal scanner adapter/worker submits the quarantined content to the locally controlled ClamAV service and reports a constrained result to the application. The application, not the scanner or browser, owns the authoritative state transition and validates the document-version identity before recording the result.

Only `CLEAN` versions can be streamed through authorized download endpoints. `INFECTED` content remains isolated for the approved 30-day evidence period (D-044); `SCAN_FAILED` and unavailable scanner outcomes remain quarantined and are retried. The previous clean current version remains current while a replacement version is scanning. ClamAV is an implementation choice behind an adapter, not a public API dependency; a future scanner can replace it without changing document APIs. ClamAV does not guarantee detection of every malicious file, so extension/content validation, access controls, quarantine and non-execution safeguards remain mandatory.
