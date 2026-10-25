@echo off
echo Building Attendance System Executable...
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo Virtual environment not found. Please run run.bat first to set up dependencies.
    pause
    exit /b
)
rem Call this project's Python by its full path. The venv was copied from other
rem folders, so activate.bat / pip.exe / pyinstaller.exe point to other copies of
rem the project and would bundle their libraries instead (e.g. without waitress).
set "PY=%~dp0venv\Scripts\python.exe"
echo Installing PyInstaller...
"%PY%" -m pip install pyinstaller==6.20.0
echo Bundling with PyInstaller...
rem All build settings (entry point, bundled templates/static, exe name) live in the spec file
"%PY%" -m PyInstaller --noconfirm AttendanceSystem.spec
echo.
echo Build complete! The executable is in the "dist" folder.
echo You can move "AttendanceSystem.exe" anywhere.
echo Note: It will create an "instance" folder in the same directory for the database.
pause
