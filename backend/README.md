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
