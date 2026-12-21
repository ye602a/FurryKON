@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bridge\build_bridge.ps1" -IfNeeded
if errorlevel 1 (
    pause
    exit /b 1
)
start "" pythonw "%~dp0z5ii_fpw_studio.py"
