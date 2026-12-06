@echo off
setlocal EnableExtensions

rem ============================================================
rem NOVA Desktop Companion & Assistant Launcher
rem ============================================================

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo ============================================================
echo           NOVA DESKTOP COMPANION & LAUNCHER
echo ============================================================
echo Project Root: "%ROOT%"
echo.

rem Prefer virtual environment python if present
set "PYTHON_EXE=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
    set "PYTHON_EXE=python"
)

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm was not found. Please install Node.js.
    pause
    exit /b 1
)

echo Using Python: "%PYTHON_EXE%"
echo.

rem Launch the complete desktop ecosystem
"%PYTHON_EXE%" "%ROOT%\launch_nova_desktop.py"

if errorlevel 1 (
    echo.
    echo [ERROR] Launcher exited with error code %ERRORLEVEL%.
    pause
)
