$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

Write-Host "Bridge 2.0 local setup (existing PostgreSQL server)" -ForegroundColor Cyan

if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python launcher not found. Install Python 3.11+." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js not found. Install Node.js 20+." }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "npm not found. Reinstall Node.js with npm." }

$PythonVersion = (& py -3 --version 2>&1)
if ($LASTEXITCODE -ne 0) { throw "Python 3.11+ is required. Detected: $PythonVersion" }
$NodeMajor = [int](node -p "process.versions.node.split('.')[0]")
if ($NodeMajor -lt 20) { throw "Node.js 20+ is required. Detected major version: $NodeMajor" }

$Backend = Join-Path $RepoRoot "backend"
Push-Location $Backend
try {
    if (-not (Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
        Write-Host "Configure the local PostgreSQL connection." -ForegroundColor Yellow
        $DbHost = Read-Host "PostgreSQL host [localhost]"
        if ([string]::IsNullOrWhiteSpace($DbHost)) { $DbHost = "localhost" }
        $DbPort = Read-Host "PostgreSQL port [5432]"
        if ([string]::IsNullOrWhiteSpace($DbPort)) { $DbPort = "5432" }
        $DbName = Read-Host "Database name [bridge2]"
        if ([string]::IsNullOrWhiteSpace($DbName)) { $DbName = "bridge2" }
        $DbUser = Read-Host "PostgreSQL username [postgres]"
        if ([string]::IsNullOrWhiteSpace($DbUser)) { $DbUser = "postgres" }
        $DbPasswordSecure = Read-Host "PostgreSQL password" -AsSecureString
        $DbPasswordPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($DbPasswordSecure)
        try { $DbPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($DbPasswordPtr) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($DbPasswordPtr) }

        $EncodedUser = [Uri]::EscapeDataString($DbUser)
        $EncodedPassword = [Uri]::EscapeDataString($DbPassword)
        $DatabaseUrl = "postgresql+psycopg://" + $EncodedUser + ":" + $EncodedPassword + "@" + $DbHost + ":" + $DbPort + "/" + $DbName
        $EnvContent = Get-Content ".env" -Raw
        $EnvContent = [regex]::Replace($EnvContent, "(?m)^DATABASE_URL=.*$", "DATABASE_URL=$DatabaseUrl")
        Set-Content -Path ".env" -Value $EnvContent -Encoding UTF8
        Remove-Variable DbPassword, DbPasswordSecure -ErrorAction SilentlyContinue
        Write-Host "Saved connection string in backend/.env (not committed to Git)." -ForegroundColor Green
        Write-Host "Make sure database '$DbName' exists in PostgreSQL before starting." -ForegroundColor Yellow
    }
    else { Write-Host "Keeping existing backend/.env; it will not be overwritten." -ForegroundColor Yellow }

    if (-not (Test-Path ".venv")) {
        py -3 -m venv .venv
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
Write-Host "Next: run scripts\start-local.ps1"
