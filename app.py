"""Backward-compatible entrypoint: re-exports the app and key symbols from main.py."""
from main import create_app, init_db
from models import db, Student, Settings, Attendance, AuditLog, User
from config import STATUSES_CONFIG

app = create_app()

__all__ = [
    "app", "create_app", "init_db",
    "db", "Student", "Settings", "Attendance", "AuditLog", "User",
    "STATUSES_CONFIG",
]

if __name__ == "__main__":
    init_db(app)
    app.run(debug=True, host="0.0.0.0", port=5000)