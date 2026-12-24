@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running setup.ps1 first...
    powershell -ExecutionPolicy Bypass -File setup.ps1
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
".venv\Scripts\python.exe" main.py
