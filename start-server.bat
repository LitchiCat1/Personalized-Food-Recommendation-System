@echo off
setlocal EnableExtensions

title Start NutriLens Server

set "ROOT_DIR=%~dp0"
set "APP_DIR=%ROOT_DIR%Personalized-Food-Recommendation-System-v1.0.5"
set "BACKEND_DIR=%APP_DIR%\backend"
set "BG_SCRIPT=%BACKEND_DIR%\scripts\run_in_background.py"
set "PORT=5000"

if not exist "%BG_SCRIPT%" (
    echo [ERROR] Cannot find backend script: "%BG_SCRIPT%"
    pause
    exit /b 1
)

REM ── 1. Ensure adaptive SQLite path if backend\.env.local has not set one ──
if not defined DATABASE_PATH (
    set "DATABASE_PATH=%USERPROFILE%\NutriLensData\nutrilens.db"
)

REM ── 2. Start Backend (Scheduled Task if configured, otherwise portable launch) ──
schtasks /Query /TN "NutriLens Backend" >nul 2>&1
if not errorlevel 1 (
    schtasks /Run /TN "NutriLens Backend" >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Failed to start scheduled task "NutriLens Backend".
        pause
        exit /b 1
    )
    echo [OK] Started via Windows Scheduled Task "NutriLens Backend".
) else (
    set "PY_EXE="
    if exist "%BACKEND_DIR%\.venv\Scripts\pythonw.exe" (
        set "PY_EXE=%BACKEND_DIR%\.venv\Scripts\pythonw.exe"
    ) else if exist "%BACKEND_DIR%\.venv\Scripts\python.exe" (
        set "PY_EXE=%BACKEND_DIR%\.venv\Scripts\python.exe"
    ) else (
        for /f "delims=" %%P in ('where pythonw 2^>nul') do if not defined PY_EXE set "PY_EXE=%%P"
        if not defined PY_EXE (
            for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY_EXE set "PY_EXE=%%P"
        )
    )

    if not defined PY_EXE (
        echo [ERROR] Python was not found in PATH or backend\.venv.
        echo Please install Python 3.11+ or create backend\.venv first.
        pause
        exit /b 1
    )

    echo [INFO] Starting NutriLens backend in background...
    start "NutriLens Backend" /B "%PY_EXE%" "%BG_SCRIPT%"
    echo [OK] Backend started. SQLite path defaults to "%DATABASE_PATH%" (or backend\.env.local).
)

REM ── 3. Enable Tailscale Funnel automatically if Tailscale is installed ──
set "TS_EXE="
for /f "delims=" %%T in ('where tailscale 2^>nul') do if not defined TS_EXE set "TS_EXE=%%T"
if not defined TS_EXE if exist "%ProgramFiles%\Tailscale\tailscale.exe" set "TS_EXE=%ProgramFiles%\Tailscale\tailscale.exe"

if defined TS_EXE (
    "%TS_EXE%" funnel --bg %PORT% >nul 2>&1
    if errorlevel 1 (
        echo [WARN] Tailscale was found, but Funnel could not be enabled automatically.
        echo        Make sure Tailscale is logged in and Funnel is enabled in your tailnet ACL.
    ) else (
        echo [OK] Tailscale Funnel is active on port %PORT%:
        "%TS_EXE%" funnel status
    )
) else (
    echo [INFO] Tailscale not found. Local server is available at http://127.0.0.1:%PORT%
)

exit /b 0
