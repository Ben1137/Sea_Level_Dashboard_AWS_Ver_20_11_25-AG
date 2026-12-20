@echo off
REM On-prem -> S3 push (HTTPS 443), one run. Task Scheduler: every 1 minute,
REM "If the task is already running: Do not start a new instance". See docs\aws\S3_PUSH_INGEST.md.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "LOGDIR=%ROOT%\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "PY=python"
if exist "%ROOT%\venv\Scripts\python.exe" set "PY=%ROOT%\venv\Scripts\python.exe"
cd /d "%ROOT%"
REM Only warnings and errors reach this file; the full log is s3_push.log (rotating, 10 MB x 5).
"%PY%" push_to_s3.py >> "%LOGDIR%\run_push.log" 2>&1
exit /b %ERRORLEVEL%
