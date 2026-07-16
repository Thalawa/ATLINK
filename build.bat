@echo off
echo Building Attendance System Executable...
if not exist venv (
    echo Virtual environment not found. Please run run.bat first to set up dependencies.
    pause
    exit /b
)
call .\venv\Scripts\activate
echo Installing PyInstaller...
pip install pyinstaller
echo Bundling with PyInstaller...
pyinstaller --noconfirm --onefile --add-data "templates;templates" --add-data "static;static" --name "AttendanceSystem" app.py
echo.
echo Build complete! The executable is in the "dist" folder.
echo You can move "AttendanceSystem.exe" anywhere.
echo Note: It will create an "instance" folder in the same directory for the database.
pause
