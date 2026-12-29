# Bridge 2.0

A project and work management platform built around reusable project templates, hierarchical folders, role-based assignments, Key Person ownership, calendar-based scheduling, document versioning, and progress tracking.

## Technology

- Backend: Python, FastAPI
- Database: PostgreSQL
- Frontend: React, TypeScript
- File storage: private local filesystem for Release 1; PostgreSQL stores metadata

## Repository layout

```text
backend/       FastAPI application
frontend/      React + TypeScript application
docs/          Requirements, architecture, database design and API documentation
```

## Initial scope

- Single organization
- Multiple Admin users
- Template-driven project creation
- Coordinator-led project setup
- Key Person-managed official folder progress
- Duration-weighted project progress
- Hierarchical folder and document management

## Development status

Requirements and initial design decisions are consolidated enough to begin implementation. Remaining contract details will be finalized alongside migrations, API schemas and automated tests.

See [Project Overview](docs/PROJECT_OVERVIEW.md), [Architecture](docs/ARCHITECTURE.md), [Decision Log](docs/DECISION_LOG.md), and [Database Design Status](docs/DATABASE_DESIGN_STATUS.md).
