@echo off
title XoProse Unified Desktop Voice Agent (Console Mode)
cd /d "%~dp0backend"

echo Starting XoProse Unified Daemon (API + Dashboard on :8765, Tray, Floating Pill HUD, Global Hotkeys)...
echo (For silent zero-console startup, double-click start_xoprose.vbs instead)
echo (Close this window or use Tray -^> Quit XoProse to stop)
echo.

.\.venv\Scripts\python.exe -m app.launcher %*

if errorlevel 1 (
    echo.
    echo XoProse exited with an error.
    pause
)
