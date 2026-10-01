@echo off
REM Double-click this to start the Tieout website:
REM About, Files, Numbers, Add-backs, Issues, Value, Buyer summary.
cd /d "%~dp0"
title Tieout website - leave this window open

REM If an older copy of the site is still running, stop it first.
REM Otherwise the browser keeps showing the old version.
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5050" ^| findstr "LISTENING"') do (
  echo Stopping the old copy of the site...
  taskkill /PID %%p /F >nul 2>&1
)

REM Throw away any cached copies of the old code.
if exist "tools\intake\__pycache__" rmdir /s /q "tools\intake\__pycache__"

if not exist ".venv\Scripts\python.exe" (
  echo First time on this computer: setting up Python. This takes a minute...
  py -3 -m venv .venv
)
echo Checking the add-ons are installed...
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
set PYTHONPATH=tools
echo.
echo Starting Tieout. You should see 7 tabs: About, Files, Numbers, Add-backs, Issues, Value, Buyer summary.
.venv\Scripts\python.exe -m intake
pause
