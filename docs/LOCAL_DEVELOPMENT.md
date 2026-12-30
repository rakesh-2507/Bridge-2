# Bridge 2.0 — Local Development

This setup matches the repository's committed stack: Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, React 18, TypeScript and Vite.

## Prerequisites (Windows)

- Git
- Python 3.11 (Python launcher `py` recommended)
- Node.js 20 LTS or newer (npm included)
- Docker Desktop with Linux containers enabled and running
- PowerShell 5.1+ or PowerShell 7

Verify prerequisites:

```powershell
git --version
py -3.11 --version
node --version
npm --version
docker --version
docker compose version
```

## Clone the repository

If this is a new local checkout:

```powershell
git clone https://github.com/rakesh-2507/Bridge-2.git
cd Bridge-2
git switch main
git pull --ff-only origin main
```

If the repository is already cloned, open PowerShell in its root and run:

```powershell
git status
git switch main
git pull --ff-only origin main
```

Commit or stash local changes before pulling. Do not use `git reset --hard` to resolve local changes.

## One-command setup

From the repository root:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\setup-local.ps1
```

The script starts PostgreSQL, creates `backend/.venv`, copies `backend/.env.example` to `backend/.env` if needed, installs backend dependencies and runs `npm install` in the frontend. It does not delete existing data or overwrite an existing .env file.

## Start the application

```powershell
.\scripts\start-local.ps1
```

The script opens separate PowerShell windows for the backend and frontend.

- Frontend: http://localhost:5173
- API root: http://localhost:8000/
- Swagger: http://localhost:8000/docs
- Liveness: http://localhost:8000/api/v1/health
- Database readiness: http://localhost:8000/api/v1/health/ready

## Database details

Docker Compose starts PostgreSQL 16 with the local development values:

- Host: localhost
- Port: 5432
- Database: bridge2
- User: bridge2
- Password: bridge2

Connection string:

`postgresql+psycopg://bridge2:bridge2@localhost:5432/bridge2`

These are local-only development credentials. Do not reuse them in production or commit a real .env file.

Useful commands from repository root:

```powershell
docker compose ps
docker compose logs -f db
docker compose stop db
docker compose start db
```

To remove the local database volume and all local database data (destructive):

```powershell
docker compose down -v
```

Do not run that destructive command unless you intentionally want to erase the local database.

## Current migration state

Alembic is configured, but the initial domain migration has not yet been created. The SQL file under `docs/sql` is a design draft, not a migration to apply directly. Do not run it with psql. The first reviewed migration will establish identity/system RBAC tables, then authentication endpoints and tests will be added.

## Git workflow

Before starting work:

```powershell
git status
git pull --ff-only origin main
```

After changes:

```powershell
git add .
git commit -m "Describe the change"
git push origin main
```

Never commit `backend/.env`, `.venv`, `node_modules`, build output, local uploads or database data.
