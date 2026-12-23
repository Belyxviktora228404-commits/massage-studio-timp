@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.ps1 first
  pause
  exit /b 1
)
".venv\Scripts\python.exe" local.py start
if errorlevel 1 pause
