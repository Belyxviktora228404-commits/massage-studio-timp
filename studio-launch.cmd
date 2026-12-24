@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="all" if not exist ".venv\Scripts\python.exe" (
  call first-run.cmd prepare || exit /b 1
)
set "STUDIO_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%STUDIO_PY%" set "STUDIO_PY=%~dp0.venv\tools\python.exe"
if not exist "%STUDIO_PY%" (
  echo Python is missing. Run first-run.cmd in this folder.
  exit /b 1
)
if not defined LOCALAPPDATA exit /b 1
if /i "%~1"=="all" (
  "%STUDIO_PY%" viewer.py || exit /b 1
)
if "%~1"=="password" (
  "%STUDIO_PY%" -c "import local,dotenv,sys; p=dotenv.dotenv_values(local.ENV).get('DEMO_PASSWORD'); p or sys.exit('DEMO_PASSWORD is missing from '+str(local.ENV)); print('Demo password:',p)"
) else (
  "%STUDIO_PY%" local.py start
)
exit /b %errorlevel%
