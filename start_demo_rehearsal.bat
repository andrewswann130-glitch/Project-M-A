@echo off
REM Double-click this to start a PRACTICE copy of the Tieout demo on this laptop, for rehearsing or as a
REM fallback when the hosted site or Wi-Fi fails. It holds the SYNTHETIC Hollins Creek room only.
REM Every start throws away the last rehearsal and rebuilds the room, so each run begins the same way.
REM It never touches the hosted site, its inquiry database, real email or the backup store.
cd /d "%~dp0"
title Tieout REHEARSAL (synthetic) - leave this window open

for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5055" ^| findstr "LISTENING"') do (
  echo Stopping the last rehearsal copy...
  taskkill /PID %%p /F >nul 2>&1
)

set PYTHONPATH=tools
set DEMO_MODE=true
set DEMO_ALLOW_UPLOADS=true
set DATA_DIR=%TEMP%\tieout_rehearsal
set MAIL_PROVIDER=outbox
REM Nothing below may point at a real service during a rehearsal.
set DATABASE_URL=
set ADMIN_PASSWORD=
set ANTHROPIC_API_KEY=
set SMTP_HOST=
set SMTP_PASSWORD=
set BACKUP_S3_BUCKET=
set BACKUP_S3_ACCESS_KEY=
set BACKUP_S3_SECRET_KEY=
set TIEOUT_DEPLOYMENT=

if exist "%DATA_DIR%" rmdir /s /q "%DATA_DIR%"
echo.
echo Rehearsal copy: http://127.0.0.1:5055   (logins are in README.md, "Demo logins")
.venv\Scripts\python.exe -m intake --port 5055 %*
pause
