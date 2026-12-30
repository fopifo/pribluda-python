@echo off
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel% neq 0 (
  echo Python 3 not found. Installing via winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo Restart start_all.bat after installation.
  pause
  exit /b
)
python tools\auto_update.py
python -m pip install -r requirements.txt
python tools\first_setup.py
python tools\shell.py
if %errorlevel% neq 0 pause
