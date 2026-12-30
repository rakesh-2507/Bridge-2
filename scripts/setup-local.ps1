$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

Write-Host "Bridge 2.0 local setup" -ForegroundColor Cyan

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI not found. Install Docker Desktop and reopen PowerShell."
}
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python launcher not found. Install Python 3.11+ and enable the Python launcher."
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js not found. Install Node.js 20+."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm not found. Reinstall Node.js with npm."
}

$PythonVersion = (& py -3.11 --version 2>&1)
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 is required. Detected: $PythonVersion"
}
$NodeMajor = [int]((node -p "process.versions.node.split('.')[0]") -as [string])
if ($NodeMajor -lt 20) {
    throw "Node.js 20+ is required. Detected major version: $NodeMajor"
}

Push-Location $RepoRoot
try {
    Write-Host "Starting PostgreSQL 16..." -ForegroundColor Yellow
    docker compose up -d db
    if ($LASTEXITCODE -ne 0) { throw "Could not start PostgreSQL. Check Docker Desktop." }

    $Backend = Join-Path $RepoRoot "backend"
    Push-Location $Backend
    try {
        if (-not (Test-Path ".env")) {
            Copy-Item ".env.example" ".env"
            Write-Host "Created backend/.env from the example." -ForegroundColor Green
        }
        if (-not (Test-Path ".venv")) {
            py -3.11 -m venv .venv
            if ($LASTEXITCODE -ne 0) { throw "Could not create backend virtual environment." }
        }
        & ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
        if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
        & ".\.venv\Scripts\python.exe" -m pip install -e ".[dev]"
        if ($LASTEXITCODE -ne 0) { throw "Backend dependency installation failed." }
    }
    finally { Pop-Location }

    $Frontend = Join-Path $RepoRoot "frontend"
    Push-Location $Frontend
    try {
        npm.cmd install
        if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
    }
    finally { Pop-Location }

    Write-Host ""
    Write-Host "Local dependencies installed." -ForegroundColor Green
    Write-Host "PostgreSQL container status:"
    docker compose ps
    Write-Host ""
    Write-Host "Next: run scripts\start-local.ps1"
}
finally { Pop-Location }
