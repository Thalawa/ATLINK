"""Entry point for run.bat and the PyInstaller exe (see AttendanceSystem.spec)."""
from main import create_app, init_db, run_server

if __name__ == "__main__":
    app = create_app()
    init_db(app)
    run_server(app)
