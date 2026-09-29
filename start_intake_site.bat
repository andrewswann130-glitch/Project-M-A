@echo off
REM Double-click this to start the Tieout intake website.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First time on this computer: setting up Python. This takes a minute...
  py -3 -m venv .venv
)
echo Checking the add-ons are installed...
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
set PYTHONPATH=tools
.venv\Scripts\python.exe -m intake
pause
