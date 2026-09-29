@echo off
REM Double-click this to run the intake tests. You want the last line to say "N of N passed" (same number twice).
cd /d "%~dp0"
set PYTHONPATH=tools
.venv\Scripts\python.exe tools\tests\test_intake.py
pause
