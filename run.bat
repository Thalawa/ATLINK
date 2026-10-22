@echo off
chcp 65001 >nul
echo Starting Attendance System...
cd /d "%~dp0"
if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
)
call .\venv\Scripts\activate
echo Checking/Installing dependencies...
pip install --prefer-binary -r requirements.txt

rem Database columns are added automatically on startup (init_db in main.py)
echo.
echo Starting server via app.py ...
python app.py
pause
