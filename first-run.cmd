@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.14 -V || goto missing
if not exist ".venv\Scripts\python.exe" py -3.14 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
".venv\Scripts\python.exe" local.py setup || goto failed
echo Ready. Use show-password.cmd to see your local demo password.
if /i "%~1"=="prepare" exit /b 0
call start.cmd
exit /b
:missing
echo Please install Python 3.14 x64 with the py launcher.
:failed
pause
exit /b 1
exit /b 1
