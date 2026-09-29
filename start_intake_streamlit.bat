@echo off
REM Double-click this to start the Streamlit version of the intake site.
REM Same data as start_intake_site.bat (intake\intake.db). If Streamlit won't install on
REM this laptop, use start_intake_site.bat instead.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First time on this computer: setting up Python. This takes a minute...
  py -3 -m venv .venv
)
echo Checking the add-ons are installed...
.venv\Scripts\python.exe -m pip install -q -r requirements-streamlit.txt
.venv\Scripts\python.exe -m streamlit run app\intake.py
pause
