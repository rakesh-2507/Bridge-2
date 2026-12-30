$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $RepoRoot "backend"
$Frontend = Join-Path $RepoRoot "frontend"

if (-not (Test-Path (Join-Path $Backend ".venv\Scripts\python.exe"))) {
    throw "Backend environment missing. Run scripts\setup-local.ps1 first."
}
if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    throw "Frontend dependencies missing. Run scripts\setup-local.ps1 first."
}

Push-Location $RepoRoot
try {
    docker compose up -d db
    if ($LASTEXITCODE -ne 0) { throw "Could not start PostgreSQL." }
}
finally { Pop-Location }

Start-Process powershell -WorkingDirectory $Backend -ArgumentList @("-NoExit", "-Command", "& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --reload")
Start-Process powershell -WorkingDirectory $Frontend -ArgumentList @("-NoExit", "-Command", "npm.cmd run dev")

Write-Host "Backend: http://localhost:8000/docs" -ForegroundColor Green
Write-Host "Frontend: http://localhost:5173" -ForegroundColor Green
Write-Host "Readiness: http://localhost:8000/api/v1/health/ready" -ForegroundColor Green
