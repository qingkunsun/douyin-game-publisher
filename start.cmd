@echo off
setlocal
set "py=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe"
if not exist "%py%" (
echo Codex Python runtime missing. See README.
pause
exit /b 1
)
start "" "%py%" "%~dp0scripts\app.py"