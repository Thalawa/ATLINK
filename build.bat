@echo off
echo Building Attendance System Executable...
if not exist venv (
    echo Virtual environment not found. Please run run.bat first to set up dependencies.
    pause
    exit /b
)
call .\venv\Scripts\activate
echo Installing PyInstaller...
pip install pyinstaller==6.20.0
echo Bundling with PyInstaller...
rem All build settings (entry point, bundled templates/static, exe name) live in the spec file
pyinstaller --noconfirm AttendanceSystem.spec
echo.
echo Build complete! The executable is in the "dist" folder.
echo You can move "AttendanceSystem.exe" anywhere.
echo Note: It will create an "instance" folder in the same directory for the database.
pause
