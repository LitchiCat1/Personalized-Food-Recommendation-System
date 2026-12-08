@echo off
setlocal EnableExtensions

title Stop NutriLens Server

set "PORT=5000"

REM ── 1. Stop Windows Scheduled Task if present ──
schtasks /Query /TN "NutriLens Backend" >nul 2>&1
if not errorlevel 1 (
    schtasks /End /TN "NutriLens Backend" >nul 2>&1
    echo [OK] Requested stop for scheduled task "NutriLens Backend".
)

REM ── 2. Stop any local NutriLens backend process listening on PORT ──
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    taskkill /PID %%P /F >nul 2>&1
)

REM ── 3. Disable Tailscale Funnel if Tailscale is installed ──
set "TS_EXE="
for /f "delims=" %%T in ('where tailscale 2^>nul') do if not defined TS_EXE set "TS_EXE=%%T"
if not defined TS_EXE if exist "%ProgramFiles%\Tailscale\tailscale.exe" set "TS_EXE=%ProgramFiles%\Tailscale\tailscale.exe"

if defined TS_EXE (
    "%TS_EXE%" funnel --https=443 off >nul 2>&1
)

echo [OK] Server shutdown requested. SQLite data is retained.
exit /b 0
