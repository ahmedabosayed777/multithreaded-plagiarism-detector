@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install it from https://python.org and tick "Add to PATH".
    pause
    exit /b 1
)
python gui.py
if errorlevel 1 pause
