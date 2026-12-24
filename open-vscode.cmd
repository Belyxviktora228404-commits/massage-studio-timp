@echo off
setlocal
cd /d "%~dp0" || exit /b 1
for %%V in ("%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" "%ProgramFiles%\Microsoft VS Code\Code.exe" "%USERPROFILE%\VSCode-Studio\Code.exe") do (
  if exist "%%~V" (
    start "" "%%~V" --new-window "%CD%\Studio.code-workspace" "%CD%\README.md" "%CD%\database\demo.sql" "%CD%\application\admin.py"
    exit /b 0
  )
)
where code >nul 2>&1
if not errorlevel 1 (
  call code --new-window Studio.code-workspace README.md database\demo.sql application\admin.py
  exit /b
)
echo Install Visual Studio Code from https://code.visualstudio.com/ and try again.
pause
exit /b 1
