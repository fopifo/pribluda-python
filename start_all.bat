@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [!] На этом компьютере не найден Python 3.
    echo Причина: программа написана на Python, без него запуск невозможен.
    echo.
    set /p ans="Установить Python 3.12 автоматически через Windows? (y - да / n - выход): "
    if /i "%ans%"=="y" (
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        echo.
        echo Установка завершена. Закройте это окно и запустите start_all.bat заново.
    ) else (
        echo Скачайте Python с официального сайта python.org и при установке отметьте "Add Python to PATH".
    )
    pause
    exit /b
)

echo Проверка библиотек...
python -m pip install -q -r requirements.txt
echo Проверка первичной настройки...
python tools\first_setup.py
echo Запуск торгового комплекса...
start "" pythonw tools\shell.py
