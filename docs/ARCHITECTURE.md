# Bridge 2.0 — Architecture

## Architectural style

Modular monolith. Keep domain modules separated within one backend deployment and one frontend application. Do not introduce microservices without a demonstrated need.

## Technology

- Backend: Python + FastAPI
- Persistence: PostgreSQL
- ORM/migrations: to be selected during implementation planning
- Frontend: React + TypeScript
- API: versioned REST under /api/v1
- File bytes: external/object storage; metadata in PostgreSQL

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

## Implementation gate

Do not begin feature implementation until the core database design, data dictionary and API contracts have been reviewed. The first implementation milestone is authentication and user/RBAC foundation, followed by templates and project setup.
