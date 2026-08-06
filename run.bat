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

echo Applying database migrations...
python scripts/add_manual_deduction_column.py
python scripts/fix_db_settings.py
python scripts/add_password_changed_column.py

echo.
echo Starting server via run_app.py ...
python run_app.py
pause