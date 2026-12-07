@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
    echo Extract ALL files from the FitTrack ZIP before starting.
    pause
    exit /b 1
)
set "FITTRACK_NO_DOWNLOAD=1"
"runtime\python.exe" -B -s -u -X utf8 scripts/launch_fittrack.py %*
if errorlevel 1 pause
