@echo off
call "%~dp0studio-launch.cmd" start
if errorlevel 1 (
  pause
  exit /b 1
)
