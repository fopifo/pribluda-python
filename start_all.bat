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
python -m pip install -q -r requirements.txt
python tools\first_setup.py
start "" pythonw tools\shell.py

