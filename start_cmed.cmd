@echo off
setlocal EnableExtensions
title CMED Tutoring Hub - Launcher
cd /d "%~dp0"

echo ============================================================
echo                 CMED TUTORING HUB
echo ============================================================
echo.

if not exist "streamlit_app.py" (
    echo ERROR: streamlit_app.py was not found.
    echo Keep this CMD file in the main CMED project folder.
    pause
    exit /b 1
)

if not exist "backend\db.py" (
    echo ERROR: backend\db.py was not found.
    echo The backend folder must remain beside streamlit_app.py.
    pause
    exit /b 1
)

if not exist "backend\.env" (
    echo ERROR: backend\.env is missing.
    echo Database settings are required to connect to the project database.
    pause
    exit /b 1
)

set "PYTHON_CMD="
py -3.13 --version >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=py -3.13"
if not defined PYTHON_CMD (
    py -3.12 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=py -3.12"
)
if not defined PYTHON_CMD (
    py -3.11 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=py -3.11"
)
if not defined PYTHON_CMD (
    py -3.10 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=py -3.10"
)
if not defined PYTHON_CMD (
    python --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=python"
)

if not defined PYTHON_CMD (
    echo ERROR: Python 3.10 or newer was not found.
    echo Install Python from https://www.python.org/downloads/
    echo Select "Add Python to PATH" during installation.
    pause
    exit /b 1
)

echo Using: %PYTHON_CMD%
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating the project virtual environment...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo ERROR: Could not create the Python environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Existing project environment found.
)

echo.
echo [2/4] Updating pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo ERROR: Could not update pip. Check your internet connection.
    pause
    exit /b 1
)

echo.
echo [3/4] Installing required packages...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Package installation failed.
    echo Check your internet connection and requirements.txt.
    pause
    exit /b 1
)

echo.
echo [4/4] Checking the configured MySQL database...
".venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, 'backend'); from db import test_connection; db, ver = test_connection(); print('DATABASE CONNECTION OK:', db, '| MySQL:', ver)"
if errorlevel 1 (
    echo.
    echo WARNING: The configured MySQL database could not be reached.
    echo The app will still start, but database features and login may fail.
    echo Check the database server, network/VPN access, and backend\.env.
) else (
    echo.
    echo Database connection verified.
)

echo.
echo Starting the CMED Tutoring Hub...
echo Your browser will open at http://localhost:8501
echo Keep this window open while using the website.
echo Press CTRL+C in this window to stop the website.
echo.

start "" http://localhost:8501
set "PYTHONPATH=%CD%\backend;%PYTHONPATH%"
".venv\Scripts\python.exe" -m streamlit run streamlit_app.py --server.port 8501

echo.
echo CMED Tutoring Hub has stopped.
pause
