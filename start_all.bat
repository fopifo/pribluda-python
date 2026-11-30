@echo off
chcp 65001 >nul
start "" powershell.exe -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0start_all.ps1"