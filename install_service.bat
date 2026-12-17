@echo off
REM ElRezeiky Pharmacy Platform - Windows Service Installer
REM Run this as Administrator
REM Requires NSSM (Non-Sucking Service Manager): https://nssm.cc/

SET PYTHON=C:\Users\basse\OneDrive\ElRezeiky Depts\IT Software Development\Claude Development\Reservation Module\venv\Scripts\python.exe
REM main-runtime worktree = merged main (2026-12-17); the venv stays in the main checkout
SET APP_DIR=C:\Users\basse\OneDrive\ElRezeiky Depts\IT Software Development\Claude Development\Reservation Module\.claude\worktrees\main-runtime
SET LOG_DIR=%APP_DIR%\logs

REM Must run as Administrator (installing a service needs it)
net session >nul 2>&1
if errorlevel 1 (
    echo ERROR: run this from a PowerShell or Command Prompt opened with "Run as administrator".
    pause
    exit /b 1
)

REM Find nssm: on PATH, else where winget installs it (a shell opened before the install has no PATH entry)
SET NSSM=
for /f "delims=" %%N in ('where nssm 2^>nul') do if not defined NSSM SET "NSSM=%%N"
if not defined NSSM for /d /r "%LOCALAPPDATA%\Microsoft\WinGet\Packages" %%D in (win64) do if exist "%%D\nssm.exe" if not defined NSSM SET "NSSM=%%D\nssm.exe"
if not defined NSSM (
    echo ERROR: nssm.exe not found. Install it with: winget install NSSM.NSSM
    pause
    exit /b 1
)
echo Using NSSM: %NSSM%

echo =============================================
echo  ElRezeiky Platform - Windows Service Setup
echo =============================================

REM Create logs directory
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

REM Same server as start_server.bat: no collectstatic, no migrations here (run migrate yourself after a deploy).

REM Test Sybase connection
echo Testing Sybase connection...
"%PYTHON%" "%APP_DIR%\manage.py" test_sybase_connection

REM Install service with NSSM
echo Installing Windows service...
REM Same command as start_server.bat: daphne on the office network (0.0.0.0:8000), as the office ran it
"%NSSM%" install ElRezeikyPlatform "%PYTHON%" -m daphne -b 0.0.0.0 -p 8000 config.asgi:application
if errorlevel 1 goto :failed
"%NSSM%" set ElRezeikyPlatform AppDirectory "%APP_DIR%"
"%NSSM%" set ElRezeikyPlatform AppEnvironmentExtra DJANGO_SETTINGS_MODULE=config.settings
"%NSSM%" set ElRezeikyPlatform DisplayName "ElRezeiky Pharmacy Platform"
"%NSSM%" set ElRezeikyPlatform Description "ElRezeiky Pharmacy CRM and Reservation Platform"
"%NSSM%" set ElRezeikyPlatform Start SERVICE_AUTO_START
"%NSSM%" set ElRezeikyPlatform AppStdout "%LOG_DIR%\service.log"
"%NSSM%" set ElRezeikyPlatform AppStderr "%LOG_DIR%\error.log"
"%NSSM%" set ElRezeikyPlatform AppRotateFiles 1
"%NSSM%" set ElRezeikyPlatform AppRotateBytes 10485760

REM Scheduler: its own service (manage.py run_scheduler). Only one scheduler may run against the
REM database (apps/sync/scheduler_lock.py), so stop any scheduler running in a terminal first.
echo Installing scheduler service...
"%NSSM%" install ElRezeikyScheduler "%PYTHON%" manage.py run_scheduler
if errorlevel 1 goto :failed
"%NSSM%" set ElRezeikyScheduler AppDirectory "%APP_DIR%"
"%NSSM%" set ElRezeikyScheduler AppEnvironmentExtra DJANGO_SETTINGS_MODULE=config.settings
"%NSSM%" set ElRezeikyScheduler DisplayName "ElRezeiky Pharmacy Scheduler"
"%NSSM%" set ElRezeikyScheduler Description "ElRezeiky sync and background jobs (run_scheduler)"
"%NSSM%" set ElRezeikyScheduler Start SERVICE_AUTO_START
"%NSSM%" set ElRezeikyScheduler AppStdout "%LOG_DIR%\scheduler.log"
"%NSSM%" set ElRezeikyScheduler AppStderr "%LOG_DIR%\scheduler-error.log"
"%NSSM%" set ElRezeikyScheduler AppRotateFiles 1
"%NSSM%" set ElRezeikyScheduler AppRotateBytes 10485760

REM Start the services
net start ElRezeikyPlatform
if errorlevel 1 goto :failed
net start ElRezeikyScheduler
if errorlevel 1 goto :failed

echo.
echo =============================================
echo  Platform running at http://127.0.0.1:8000 (and this PC's office IP)
echo  Admin panel:       http://127.0.0.1:8000/admin/
echo  Scheduler service:  ElRezeikyScheduler (logs\scheduler.log)
echo =============================================
pause
exit /b 0

:failed
echo.
echo ERROR: the step above failed - the services are NOT running. Check the messages above.
echo To remove a half-installed service: "%NSSM%" remove ElRezeikyPlatform confirm
echo                                     "%NSSM%" remove ElRezeikyScheduler confirm
pause
exit /b 1
