# Builds a standalone single-file Windows executable (dist\LumenCitizen.exe)
# with all runtime dependencies bundled so end users need zero extra installs.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Building LumenCitizen.exe ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Virtual environment not found. Running setup.ps1 first..." -ForegroundColor Yellow
    powershell -ExecutionPolicy Bypass -File setup.ps1
    if ($LASTEXITCODE -ne 0) {
        throw "setup.ps1 failed."
    }
}

$PythonExe = ".\.venv\Scripts\python.exe"

# Ensure hidapi is installed (required for native VKB discovery and Feature Report 0x59 LED writes)
& $PythonExe -c "import hid" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "hidapi is missing from .venv. Run .\setup.ps1 first."
}

# Ensure PyInstaller is installed
& $PythonExe -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PyInstaller..." -ForegroundColor Green
    & $PythonExe -m pip install "pyinstaller>=6.10"
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller installation failed."
    }
}

Write-Host "Running PyInstaller..." -ForegroundColor Green
& $PythonExe -m PyInstaller --clean --noconfirm LumenCitizen.spec

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path $PSScriptRoot "dist\LumenCitizen.exe"
Write-Host ""
Write-Host "Build complete!" -ForegroundColor Cyan
Write-Host "Standalone executable: $ExePath" -ForegroundColor Green
Write-Host "Python, PySide6, hidapi, gRPC, requests, certifi, and assets are all bundled inside." -ForegroundColor Gray
Write-Host "Tip: Place updated Star Citizen stub files in a 'sc_proto\' folder next to the .exe." -ForegroundColor Gray
