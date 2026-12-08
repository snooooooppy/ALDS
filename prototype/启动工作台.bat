@echo off
chcp 65001 >nul
title Box Recommendation Workbench
cd /d "%~dp0"
echo Starting local workbench (127.0.0.1 only) ...
echo Close this window or press Ctrl+C to stop.
echo.
python workbench.py
if errorlevel 1 (
  echo.
  echo Python not found or startup failed.
  echo Try: py workbench.py
)
pause
