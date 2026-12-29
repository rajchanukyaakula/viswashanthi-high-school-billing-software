@echo off
title Viswashanthi High School - Fee Billing Software
cd /d "%~dp0"

echo ========================================================
echo   Viswashanthi High School - Fee Management Software
echo ========================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3 is not installed on this computer.
    echo Please install Python 3 from https://www.python.org/downloads/
    echo (Check the box "Add Python to PATH" during installation.)
    pause
    exit /b 1
)

python -c "import openpyxl, reportlab" >nul 2>nul
if errorlevel 1 (
    echo Installing required packages (openpyxl, reportlab)...
    python -m pip install --quiet openpyxl reportlab
)

echo Starting server on http://localhost:8787 ...
start "" http://localhost:8787
python app.py 8787
pause
