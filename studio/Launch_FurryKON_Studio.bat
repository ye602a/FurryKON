@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0bridge\Z5iiPtpBridge.exe" (
    echo [Setup] Building Z5iiPtpBridge.exe from open-source C#...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bridge\build_bridge.ps1"
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
start "" pythonw "%~dp0z5ii_fpw_studio.py"
