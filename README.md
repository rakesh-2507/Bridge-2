# Bridge 2.0

A project and work management platform built around reusable project templates, hierarchical folders, role-based assignments, Key Person ownership, calendar-based scheduling, document versioning and progress tracking.

## Technology

- Backend: Python 3.11+, FastAPI, SQLAlchemy 2
- Database: PostgreSQL (local Windows installation for development)
- Frontend: React 18, TypeScript, Vite
- File storage: private local filesystem for Release 1; PostgreSQL stores metadata

## Local development

See [Local Development Setup](docs/LOCAL_DEVELOPMENT.md) for Windows prerequisites, one-command setup, PostgreSQL connection details and start commands.

## Repository layout

- backend/ — FastAPI application and tests
- frontend/ — React + TypeScript application
- docs/ — requirements, decisions, database design and API contracts
- scripts/ — Windows local setup and startup scripts

## Initial scope

- Single organization and multiple Admin users
- Template-driven project creation
- Coordinator-led project setup
- Key Person-managed official folder progress
- Duration-weighted project progress
- Hierarchical folder and document management

## Development status

The application foundation is now in the repository: backend health endpoints, PostgreSQL connectivity configuration, a responsive frontend shell and local PostgreSQL setup. Feature implementation will proceed in vertical slices, starting with authentication and system RBAC, then templates/projects and project execution workflows.

See [Project Overview](docs/PROJECT_OVERVIEW.md), [Architecture](docs/ARCHITECTURE.md), [Decision Log](docs/DECISION_LOG.md), and [Database Design Status](docs/DATABASE_DESIGN_STATUS.md).
