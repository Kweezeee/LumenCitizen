# One-shot developer setup script for LumenCitizen
$ErrorActionPreference = "Stop"

Write-Host "=== LumenCitizen Setup ===" -ForegroundColor Cyan

# Check for Python 3.12+
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Python was not found on PATH." -ForegroundColor Yellow
    Write-Host "Install Python 3.12 via: winget install Python.Python.3.12" -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Green
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create virtual environment."
    }
}

Write-Host "Installing dependencies from requirements.txt..." -ForegroundColor Green
.\.venv\Scripts\python.exe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "Failed to upgrade pip."
}
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install requirements."
}

Write-Host ""
Write-Host "Setup complete! Launch the app with: .\run.bat" -ForegroundColor Cyan
