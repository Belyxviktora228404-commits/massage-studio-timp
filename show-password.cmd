@echo off
cd /d "%~dp0"
echo Logins: client client2 staff staff2 staff3 staff4 admin
".venv\Scripts\python.exe" -c "import local,dotenv; print('Demo password:',dotenv.dotenv_values(local.ENV)['DEMO_PASSWORD'])"
pause
