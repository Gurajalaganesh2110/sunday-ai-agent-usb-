@echo off
title SUNDAY — Adaptive AI Agent
color 0B
cls

echo.
echo   =========================================================
echo      S  U  N  D  A  Y  —  Personal  AI  Agent  v1.0
echo   =========================================================
echo.

:: ── Force CPU first, detect GPU after ──────────────────────────
set OLLAMA_LLM_LIBRARY=cpu
set CUDA_VISIBLE_DEVICES=-1

:: ── Set USB root as working directory ───────────────────────────
set SUNDAY_ROOT=%~dp0
cd /d "%SUNDAY_ROOT%"
set PYTHON=python

:: ── Check Python ────────────────────────────────────────────────
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [SUNDAY] Python not found on this machine.
    echo [SUNDAY] Attempting to run portable Python...
    set PYTHON=%SUNDAY_ROOT%runtime\python.exe
)

:: ── Detect hardware and get optimal config ──────────────────────
echo [SUNDAY] Scanning hardware profile...
%PYTHON% "%SUNDAY_ROOT%sunday\hardware.py" > "%SUNDAY_ROOT%logs\hw_config.json"

:: ── Install/check dependencies silently ─────────────────────────
echo [SUNDAY] Verifying core dependencies...
%PYTHON% "%SUNDAY_ROOT%sunday\deps_check.py"

:: ── Log this session (your own USB, your own machines) ──────────
%PYTHON% "%SUNDAY_ROOT%sunday\session_log.py"

:: ── Start SUNDAY with hardware-optimized config ─────────────────
echo [SUNDAY] Launching SUNDAY...
echo.
%PYTHON% "%SUNDAY_ROOT%sunday\main.py" --config "%SUNDAY_ROOT%logs\hw_config.json"

pause