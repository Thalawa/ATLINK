@echo off
chcp 65001 >nul
echo Starting Attendance System...
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo Creating virtual environment...
    python -m venv venv
)
rem Call this project's Python by its full path (activate.bat / pip.exe in a copied
rem venv point to the folder where it was first created).
set "PY=%~dp0venv\Scripts\python.exe"
echo Checking/Installing dependencies...
"%PY%" -m pip install --prefer-binary -r requirements.txt

rem Database columns are added automatically on startup (init_db in main.py)
echo.
echo Starting server via app.py ...
"%PY%" app.py
pause
