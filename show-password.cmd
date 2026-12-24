@echo off
echo Logins: client client2 staff staff2 staff3 staff4 admin
call "%~dp0studio-launch.cmd" password
set "studio_result=%errorlevel%"
pause
exit /b %studio_result%
