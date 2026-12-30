# Bridge 2.0 — Local Development

This setup uses a PostgreSQL server installed on your Windows machine. Docker is not required. The stack is Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, React 18, TypeScript and Vite.

## Prerequisites (Windows)

- Git
- Python 3.11+ (Python launcher \`py\` recommended)
- Node.js 20+ (npm included)
- PostgreSQL server installed and running locally
- pgAdmin 4
- PowerShell 5.1+ or PowerShell 7

Verify:

\`\`\`powershell
git --version
py -3 --version
node --version
npm --version
\`\`\`

## Clone or update the repository

For a new checkout:

\`\`\`powershell
git clone https://github.com/rakesh-2507/Bridge-2.git
cd Bridge-2
git switch main
git pull --ff-only origin main
\`\`\`

For an existing checkout, open PowerShell in the repository root:

\`\`\`powershell
git status
git switch main
git pull --ff-only origin main
\`\`\`

Commit or stash local changes before pulling. Do not use \`git reset --hard\` to resolve local changes.

## Create the local database in pgAdmin 4

1. Open pgAdmin 4 and connect to your local PostgreSQL server.
2. Expand **Servers → your server → Databases**.
3. Right-click **Databases → Create → Database**.
4. Set the database name to \`bridge2\`.
5. Select your local PostgreSQL owner (commonly \`postgres\`) and save.

Alternatively, open pgAdmin Query Tool while connected to the maintenance database (usually \`postgres\`) and run:

\`\`\`sql
CREATE DATABASE bridge2;
\`\`\`

If \`bridge2\` already exists, do not create it again.

## One-command setup

From the repository root:

\`\`\`powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\\scripts\\setup-local.ps1
\`\`\`

The script asks for PostgreSQL host, port, database name, username and password, then saves the connection string in \`backend/.env\`. Defaults are localhost, 5432, bridge2 and postgres. The password is entered through a hidden secure prompt. It then creates the Python virtual environment, installs backend dependencies and runs \`npm install\` in the frontend.

If \`backend/.env\` already exists, it is preserved and not overwritten. Edit it manually if connection details change. Never commit \`backend/.env\`.

## Start the application

\`\`\`powershell
.\\scripts\\start-local.ps1
\`\`\`

Separate PowerShell windows open for backend and frontend.

- Frontend: http://localhost:5173
- API root: http://localhost:8000/
- Swagger: http://localhost:8000/docs
- Liveness: http://localhost:8000/api/v1/health
- Database readiness: http://localhost:8000/api/v1/health/ready

If readiness reports a database error, verify the PostgreSQL Windows service is running, the database exists, and \`backend/.env\` contains the correct connection values.

## Database connection

The setup script writes a URL in this format:

\`postgresql+psycopg://USERNAME:PASSWORD@localhost:5432/bridge2\`

Use your actual PostgreSQL username, password and port. Special characters in the username/password are URL-encoded. pgAdmin 4 is the management client; the PostgreSQL server service must be running for the API to connect.

## Current migration state

Alembic is configured, but the initial domain migration has not yet been created. The SQL file under \`docs/sql\` is a design draft, not a migration to apply directly. Do not run it with pgAdmin Query Tool or psql. The first reviewed migration will establish identity/system RBAC tables, then authentication endpoints and tests will be added.

## Git workflow

Before starting work:

\`\`\`powershell
git status
git pull --ff-only origin main
\`\`\`

After changes:

\`\`\`powershell
git add .
git commit -m "Describe the change"
git push origin main
\`\`\`

Never commit \`backend/.env\`, \`.venv\`, \`node_modules\`, build output, local uploads or database data.
